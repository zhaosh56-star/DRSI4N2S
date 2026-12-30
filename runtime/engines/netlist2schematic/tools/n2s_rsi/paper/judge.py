"""Historical diagnostics. The independent pool is for replay of v1/v2 studies only."""
from __future__ import annotations

from collections import defaultdict
import gzip

from n2s_judge.evidence import check, digest
from n2s_judge.release import parse
from n2s_rsi import calibration, controller, gates, model, reading, solver
from . import comparison, iteration, study


def panels(db, state, trial):
    # Recompute both judges on identical pairs, in registration order. Never
    # choose an observation on the basis of either judge's prediction.
    groups = defaultdict(list)
    primary = {}
    latest = iteration.version(trial["policy"]) != iteration.PREVIOUS
    for r in state.runs.values():
        if r["id"] == trial["id"]:
            break
        if r["axis"] != "algorithm" or not gates.fresh_feedback(state, r):
            continue
        if latest and (r["phase"] != "closed" or r.get("outcome") == "stopped"):
            continue
        bundle = reading.panel_for(db, r)
        for item in db.read(r["id"] + "/labels"):
            k = item["id"]
            p = comparison.predict(trial, k, bundle["questions"][k])
            p.update(target=item["target"])
            group = ("C" if k.startswith("X") else "field")
            if latest:
                # An unresolved vote must neither create a win nor erase the
                # last decisive observation. It still contributes to tie guards.
                if item["target"] in ("A", "B"):
                    primary[p["family"]] = (group, p)
            else:
                primary.setdefault(p["family"], (group, p))
            groups["seen-" + r["id"]].append(p)
    for group, p in primary.values():
        groups[group].append(p)
    for after in state.human:
        if state.human_at[after] >= trial["id"]:
            continue
        body = db.read("human/" + after)
        for k, label in body["labels"].items():
            if label == "U":
                continue
            pair = calibration.pair(db, state, body["entries"][k])
            p = comparison.predict(trial, k, pair)
            groups["engineer-" + after].append(dict(p, target=label))
    return dict(groups)


def screen(db, state, trial):
    try:
        history = panels(db, state, trial)
        if iteration.shared(trial["policy"]):
            from . import prospective
            return prospective.history(history, trial)
        if not history.get("C") or not history.get("field"):
            return dict(reasons=["not_enough_study_feedback"], independent=False,
                        observed={k: len(v) for k, v in history.items()})
        return gates.judge_screen(history, trial["policy"])
    except (ValueError, OverflowError) as exc:
        # Surface invalid code without counting a missing label or substituting the old score.
        if (not isinstance(exc, comparison.CostError) and "proposal" not in str(exc)
                and "budget" not in str(exc)):
            raise
        return dict(reasons=["invalid_proposal"], invalid=str(exc)[:200], independent=False)


def pool(path, blocked):
    raw = path.read_bytes()
    check(digest(raw) == study.RESERVE, "unknown independent input pool")
    data = parse(gzip.decompress(raw))
    families = {r["family"] for r in data.values()}
    check(len(families) == len(data) == 192 and not families.intersection(blocked),
          "overlapping independent family")
    for k, entry in data.items():
        check(k.startswith("U") and digest(entry["text"].encode()) == entry["source"],
              "unverified independent netlist")
    return data


def prior_pairs(state, trial):
    versions = list(comparison.available_versions(state))
    check(versions, "no eligible generator contrast yet")
    limit = state.policy["limits"]["review_size"]
    return versions, limit


def independent(db, state, path, allowance):
    """Generate in fixed order and register attempts, including failures and identical pictures.

    No scores, votes or human references decide which examples are retained. Do
    not move a family into a new experiment after an interrupted verification.
    """
    check(not iteration.shared(state.policy), "P90 uses the existing algorithm panels only")
    trial = state.active
    check(trial and trial["axis"] == "judge" and trial["scope"] == "full"
          and trial["phase"] == "screened" and not trial["screen"]["reasons"],
          "no eligible judge for independent review")
    versions, limit = prior_pairs(state, trial)
    rid = trial["id"]
    data = pool(path, {r["family"] for r in state.table.values()})
    keys = sorted(data, key=lambda k: model.fingerprint([state.policy["sample_salt"], data[k]["family"]]))
    # A disjoint prospective block per proposal. Never discard unfavourable answers.
    block = [k for k in keys if k not in state.reservations
             or state.reservations[k]["round"] == rid][:limit]
    for i, k in enumerate(block):
        if k in state.reservations:
            continue
        if allowance is not None and allowance <= 0:
            return False
        reason = controller.pending(db, state)
        if reason:
            controller.suspend(db, state, reason)
            return False
        state.ready(db)
        a, b = versions[i % len(versions)]
        entry = data[k]
        source = entry["text"].encode()
        base, alt = (comparison._run(source, entry, version) for version in (a, b))
        valid = base["status"] == alt["status"] == "ok"
        if valid:
            sa, sb = [solver.decoded(x["proof"]["image"]) for x in (base, alt)]
            valid = reading.delivery.displayed(sa) != reading.delivery.displayed(sb)
        report = dict(round=rid, key=k, family=entry["family"], source=entry["source"], valid=valid,
                      versions=[a["id"], b["id"]])
        db.record("reserve_pair", report, {rid + "/independent/" + k: [base, alt]})
        state.apply(db.events[-1])
        if allowance is not None:
            allowance -= 1
    return True


def questions(db, state, trial):
    for key, record in state.reservations.items():
        if record["round"] != trial["id"] or not record["valid"]:
            continue
        a, b = db.read(trial["id"] + "/independent/" + key)
        row = dict(source=record["source"], family=record["family"], devices=len(a["proof"]["poses"]))
        job = comparison.evaluate(key, row, a, b, trial["before"]["judge"])
        yield key, solver.case_evidence(job)
