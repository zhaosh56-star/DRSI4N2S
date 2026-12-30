"""Read-only projection of paper90-v3. All factual identifiers come from the journal."""
from __future__ import annotations

import base64
import difflib
import hashlib
import json
import re

from n2s_rsi import controller, gates, storage
from n2s_rsi.paper import comparison, iteration, panel, study
from metrics import Formula, aggregate, definitions

RAW = ("length", "crossings", "bends", "seconds")
ID = re.compile(r"[XR]\d{3}\Z")


def pick(source, keys):
    return {k: source[k] for k in keys.split() if k in source}


def reference(state, key):
    if not ID.fullmatch(key) or key not in state.table:
        raise ValueError("invalid public case")
    if key.startswith("X"):
        return panel.get(state.study, state.table, key, image=True)
    folder = state.study.parent
    raw = (folder / "lock.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != panel.LOCK:
        raise ValueError("reference lock changed")
    rel = "owner/references/" + key + ".svg"
    path = folder / rel
    if path.is_symlink() or not path.resolve().is_relative_to(folder):
        raise ValueError("invalid reference path")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != json.loads(raw)[rel]:
        raise ValueError("reference changed")
    return data


def image_set(db, state, rid, key):
    """Never expose a private screen, in-flight drawing, packet or arbitrary file."""
    if not ID.fullmatch(key) or key not in state.table:
        raise ValueError("not a display case")
    if rid == "G0" and key.startswith("R"):
        jobs = {"b": db.read("G0/" + key)}
    else:
        t = state.runs.get(rid)
        if not (t and t["axis"] == "algorithm" and t["phase"] == "closed" and key in t["done"]):
            raise ValueError("image unavailable")
        receipt = db.read(f"{rid}/cases/{key}")
        jobs = {"a": receipt.get("pilot_base") or comparison.incumbent(db, t["before"]["algorithm"], key),
                "b": receipt["proposed"]}
    out = {"gt": base64.b64encode(reference(state, key)).decode("ascii")}
    for side, job in jobs.items():
        if job["status"] == "ok":
            p = job["proof"]
            if hashlib.sha256(base64.b64decode(p["image"])).hexdigest() != p["sha"]:
                raise ValueError("image digest changed")
            out[side] = p["image"]
    return out


def offline_pictures(db, state, runs):
    refs, pool = {}, {}
    for r in runs:
        for case in r.get("rows", []):
            key = case["key"]
            item = refs[r["id"] + "/" + key] = {}
            for name, data in image_set(db, state, r["id"], key).items():
                h = hashlib.sha256(data.encode("ascii")).hexdigest()
                pool[h] = data
                item[name] = h
    return dict(refs=refs, pool=pool)


def compact(job):
    info = pick(job, "seconds status message")
    if job["status"] == "ok":
        info.update(pick(job["proof"]["observation"], "bends crossings length connections"))
    return info


def totals(rows, side):
    values = [row[side] for row in rows if row.get(side)]
    success = [v for v in values if v["status"] == "ok"]
    result = dict(n=len(values), ok=len(success))
    for k in RAW:
        measured = [v[k] for v in (values if k == "seconds" else success) if v.get(k) is not None]
        result[k] = sum(measured) if measured else None
    return result


def ballot(t):
    if t["phase"] != "closed" or not t.get("votes"):
        return None
    v = t["votes"]
    return dict(**pick(v, "counts clear pairs required_share win_rate miss"),
                comparison=pick(v.get("comparison", {}), "corrected broken common net_gain current proposed"))


def case_rows(db, state, t):
    rid = t["id"]
    votes = {}
    if t.get("votes"):
        for vote in db.read(rid + "/labels"):
            votes[vote["id"]] = dict(target=vote["target"], seats=[
                dict(seat=seat, **pick(r, "vote reason")) for seat, r in sorted(vote["readers"].items())])
    parallel = {r["key"]: pick(r, "old new old_delta new_delta effect error")
                for r in t.get("votes", {}).get("shared_rows", []) if "old" in r or "error" in r}
    rows, draws = [], {}
    for key in sorted(t["done"]):
        if not ID.fullmatch(key):
            raise ValueError("unexpected case")
        entry = dict(key=key, devices=state.table[key]["devices"])
        if key in parallel:
            entry["parallel"] = parallel[key]
        if rid == "G0":
            job = db.read("G0/" + key)
        else:
            pair = db.read(f"{rid}/cases/{key}")
            job = pair["proposed"]
            row = pair["row"]
            old = pair.get("pilot_base") or comparison.incumbent(db, t["before"]["algorithm"], key)
            entry.update(a=compact(old), same=row.get("same"), vote=votes.get(key),
                         decision=row.get("comparison", {}).get("decision"),
                         delta=row.get("comparison", {}).get("delta"))
        entry["b"] = compact(job)
        if job["status"] == "ok":
            draws[key] = job["proof"]["observation"]
        rows.append(entry)
    return rows, draws


def curve(rows, points, fields):
    both = aggregate([rows[p[side]] for side in ("attempt", "kept") for p in points], fields)
    n = len(points)
    return {"attempt": {k:v[:n] for k,v in both.items()}, "kept": {k:v[n:] for k,v in both.items()}}


def history(db, state, cache):
    """Only frozen receipts enter the curves. Calculate each program once per historical round."""
    base = state.init["initial"]
    keys = sorted(k for k in state.table if k.startswith("R"))
    g0 = dict(id="G0", done=keys, axis="algorithm", scope="baseline", phase="closed",
              outcome="baseline", before=base, after=base, goal="冻结起点", candidate=base["algorithm"],
              started=db.events[0]["at"], finished=db.events[0]["at"], cases=keys)
    runs, drawn, raw = [], {}, {}
    points = []
    versions = [dict(id="E0", code=base["judge"]["code"], status="baseline", at=0, previous=None)]
    rolled = {e["data"]["round"]:e["data"].get("reason", "") for e in db.events if e["op"] == "rollback"}
    for fault in state.judge_faults:
        rolled[fault["failed"]] = "judge_runtime_error"
        if fault["match"] and fault["match"]["mode"] == "challenger":
            rolled[fault["match"]["proposal"]] = "basis_changed"
    matches = {}
    for record in state.comparisons:
        matches.setdefault(record["proposal"], []).append(record)
    completed = 0
    explored = set()
    for t in [g0, *state.runs.values()]:
        rid, axis = t["id"], t["axis"]
        closed = t["phase"] == "closed"
        prev = t["before"][axis]
        code = t["candidate"]["code"]
        r = dict(**pick(t,"id axis goal scope phase started finished outcome reasons last_pause"),
                 sha=t["candidate"]["id"], before=prev["basis"], code=code,
                 diff="\n".join(difflib.unified_diff(prev["code"].splitlines(), code.splitlines(),
                                  fromfile=prev["basis"], tofile=rid, lineterm="")),
                 rollback=rolled.get(rid), pilot=t.get("meta",{}).get("from_pilot"),
                 judge=t["before"]["judge"]["basis"], count=len(t["cases"]), done=len(t["done"]),
                 vote=ballot(t), seats=len(t.get("raters", ())), at=completed)
        if rid != "G0":
            r["rules"] = iteration.version(t["policy"])
            if axis == "algorithm" and t["scope"] == "pilot":
                r["firstVisits"] = len(set(t["done"]) - explored)
                explored.update(t["done"])
            if axis == "algorithm" and t["scope"] == "full":
                r["requiredFamilies"] = iteration.minimum(t["policy"], len(t["cases"]))
                if closed:
                    r["changedFamilies"] = t.get("screen", {}).get("affected")
        if t.get("review"):
            review = t["review"]
            r.update(receipts=len(t.get("codex",{})), expected=3*(review["size"]+review["controls"]))
        if closed:
            r["canExpand"] = gates.can_expand(t)
            r["kept"] = t["after"][axis]["basis"]
            if axis == "algorithm":
                if t.get("fault"):
                    r["fault"] = t["fault"]
                if t.get("meta", {}).get("parallel"):
                    window = t["meta"]["parallel"]
                    previous = state.runs[window["proposal"]]["before"]["judge"]["basis"]
                    r["parallel"] = dict(window, old=previous)
                unit = cache.setdefault("cases", {})
                if rid not in unit:
                    unit[rid] = case_rows(db, state, t)
                rows, observations = unit[rid]
                r.update(rows=rows, a=totals(rows, "a"), b=totals(rows, "b"))
                formal = t["scope"] == "full" and t["outcome"] != "stopped"
                if formal or rid == "G0":
                    completed += int(formal)
                    r["at"] = completed
                    drawn[rid] = observations
                    raw[rid] = {row["key"]:pick(row["b"], "length crossings bends seconds")
                                for row in rows if row["b"]["status"] == "ok"}
                    points.append(dict(n=completed, attempt=rid, kept=r["kept"], judge=r["judge"]))
            else:
                decisions = matches.get(rid, [])
                adopted = next((m["at"] for m in decisions if m["outcome"] in ("promoted","trial")), None)
                if iteration.shared(t["policy"]):
                    r.update(decisions=decisions, adopted=adopted, registered=r["outcome"])
                    if decisions:
                        last = decisions[-1]
                        r["outcome"] = ("trial" if last["mode"] == "trial" and last["outcome"] == "waiting"
                                        else last["outcome"])
                        if last["outcome"] == "rollback":
                            r["rollback"] = last["reason"]
                versions.append(dict(id=rid, code=code, at=completed, status=r["outcome"],
                                     previous=prev["basis"], rollback=r["rollback"], adopted=adopted))
                if t.get("gt_review"):
                    notes = db.read(rid + "/gt-notes")
                    r["notes"] = pick(notes, "pattern gap change observations choice support metric counterexample options")
                r["screen"] = pick(t.get("screen", {}), "net_gain status primary_families recent human history size")
        runs.append(r)
    if completed != state.completed:
        raise ValueError("formal counter mismatch")
    return runs, raw, drawn, points, versions


def backfill(versions, points, drawn, cache):
    seen, enabled, prior, scores = {}, {}, {}, {}
    for v in versions:
        f = Formula(v["code"])
        v.update(sha=f.sha, warnings=f.warnings)
        matrix, errors = {}, {}
        for rid, pictures in drawn.items():
            unit = cache.setdefault("scores", {})
            if (f.sha, rid) not in unit:
                unit[(f.sha, rid)] = {key:f.extract(obs) for key, obs in pictures.items()}
            matrix[rid] = {}
            for key, (vals, err) in unit[(f.sha, rid)].items():
                matrix[rid][key] = vals
                if err is not None:
                    errors[f"{rid}/{key}"] = err
        fields = definitions(f, (s for data in matrix.values() for s in data.values()))
        prev = prior.get(v["previous"], {})
        current = prior[v["id"]] = {m["key"]:m for m in fields}
        for k, m in current.items():
            seen.setdefault(k, v["id"])
            if v["status"] in ("promoted", "baseline") or v.get("adopted") is not None:
                enabled.setdefault(k, v["id"])
            m.update(introduced=seen[k], change="added" if k not in prev else
                     "same" if all(m.get(a) == prev[k].get(a) for a in ("expr","direction","mask","unit"))
                     else "changed")
        v.update(fields=fields, removed=[k for k in prev if k not in current],
                 curves=curve(matrix, points, current.keys()), errors=errors)
        scores[v["id"]] = matrix
    for v in versions:
        for f in v["fields"]:
            f["firstKept"] = enabled.get(f["key"])
    return scores


def project(db, state, name, cache=None):
    if cache is None:
        cache = {}
    n = cache.get("events", 0)
    if n and (n > len(db.events) or (db.tip if n == len(db.events) else
                                      db.events[n]["prev"]) != cache["tip"]):
        cache.clear()
    cache.update(events=len(db.events), tip=db.tip)
    summary = state.summary(db)
    runs, raw, drawn, points, versions = history(db, state, cache)
    scores = backfill(versions, points, drawn, cache)
    for r in runs:
        if r["axis"] == "judge":
            reserved = [x for x in state.reservations.values() if x["round"] == r["id"]]
            r.update(reserved=len(reserved), valid=sum(bool(x["valid"]) for x in reserved))
    # Never include GT documents in the learner or identify any sealed / validation family.
    seen = {i["name"] for plan in state.gt_history for i in plan["references"]}
    recent = [pick(e, "n at op") for e in db.events[-8:]]
    notes = [dict(after=r["after"], **pick(db.read(r["path"]), "pattern gap change counterexample options"))
             for r in state.kept_reviews]
    return dict(name=name, meta=summary, updated=db.events[-1]["at"], events=len(db.events),
                pauseRequested=controller.pending(db,state) if state.active and not state.paused else None,
                human=len(state.human), recent=recent, read=len(seen), studies=len(state.gt_history),
                versions=versions, runs=runs, scores=scores, points=points, raw=curve(raw,points,RAW),
                comparisons=state.comparisons, observationOnly=notes)


class Lab:
    """One instance per local dashboard. Cache only calculations; never hold a DB transaction."""
    def __init__(self, root):
        self.root = root.resolve()
        self.home = self.root / "experiment/study"
        self.cache = {}
        self.last = None

    def state(self, db):
        state = study.State(db)
        if state.study != self.home.parent / "panel/public":
            raise ValueError("unexpected lab")
        state.compatible()
        return state

    def load(self, offline=False):
        with study.neutral(), storage.Ledger(self.home, readonly=True) as db:
            if not offline and self.last and not self.last["meta"]["active"] and db.tip == self.last["meta"]["journal"]:
                return self.last
            state = self.state(db)
            data = project(db, state, self.root.name, self.cache)
            if offline:
                data["images"] = offline_pictures(db, state, data["runs"])
            else:
                self.last = data
            return data

    def images(self, rid, key):
        with study.neutral(), storage.Ledger(self.home, readonly=True) as db:
            return image_set(db, self.state(db), rid, key)
