"""Map plain evidence to the versioned dual protocol without the mature rubric."""
from __future__ import annotations

from n2s_judge.aggregate import AXES
from n2s_judge.evidence import check, digest
from n2s_rsi import admission, evidence, gates, reading, solver
from . import batch, iteration, program

ROLES = {"algorithm": "place", "judge": "cost"}


class CostError(ValueError):
    """A failed score on otherwise valid observations. Never mask evidence errors."""


def revision(axis, code, basis):
    program.parse(code, ROLES[axis])
    return {"id": digest(code.encode("utf-8")), "code": code, "basis": basis}


def compare(code, before, after):
    try:
        a, b = (program.evaluate(code, "cost", q) for q in (before, after))
    except (ValueError, ArithmeticError, IndexError, TypeError, KeyError) as exc:
        raise CostError(str(exc)[:160]) from exc
    delta = a - b
    return {"decision": "B" if delta > 0 else "A" if delta < 0 else None,
            "delta": delta, "strong": None, "contributions": {}, "reasons": []}


def predict(trial, key, pair):
    a, b = pair["inputs"]
    check(a["family"] == b["family"], "not one family")
    old = trial["before"]["judge"]
    new = trial["candidate"] if trial["axis"] == "judge" else old
    values = dict(id=key, family=a["family"], r21=None, geometry=None, order=None)
    for method, judge in (("current_judge", old), ("proposed", new)):
        # Only anonymous drawings reach the interpreter. No family, side or GT label.
        q = compare(judge["code"], a["drawing"], b["drawing"])
        for k in ("delta", "decision", "strong"):
            values[method + "_" + k] = q[k]
        values[method + "_direction"] = q["decision"]
    return values


def _run(source, entry, version):
    try:
        return batch.one(source, entry, version["code"])
    except (ArithmeticError, IndexError, KeyError, RuntimeError, TypeError) as exc:
        return dict(status="invalid", message=str(exc)[:250], seconds=0)


def _metrics(proof):
    q = proof["observation"]
    return dict(metrics=dict(wirelength=q["length"], crossings=q["crossings"], bends=q["bends"]),
                axes=dict.fromkeys(AXES), svg=proof["sha"])


def brief(job):
    return {k: job[k] for k in ("seconds", "status")}


def evaluate(key, entry, a, b, judge):
    """Return a native case receipt, including first-class failed deliveries."""
    row = dict(id=key, n=entry["devices"], family=entry["family"])
    job = dict(row=row, time={"A": brief(a), "B": brief(b)}, proposed=b)
    if a["status"] != "ok" or b["status"] != "ok":
        row.update(status=a["status"] + "/" + b["status"])
        return job
    x, y = a["proof"], b["proof"]
    check(x["source"] == y["source"] == entry["source"], "netlist changed")
    sa, sb = [solver.decoded(p["image"]) for p in (x, y)]
    check(x["sha"] == digest(sa) and y["sha"] == digest(sb), "image drift")
    same = reading.delivery.displayed(sa) == reading.delivery.displayed(sb)
    judge_vote = compare(judge["code"], x["observation"], y["observation"])
    row.update(status="paired", comparison=judge_vote, same=same, A=_metrics(x), B=_metrics(y))
    job.update(left=x["image"], native=[None, y["image"]], inputs=[
        dict(family=entry["family"], stage="final", drawing=p["observation"]) for p in (x, y)
    ])
    return job


def incumbent(db, version, key):
    basis = version["basis"]
    return (db.read("G0/" + key) if basis == "G0"
            else db.read(basis + "/cases/" + key)["proposed"])


def case(db, trial, key, entry, source):
    check(trial["axis"] == "algorithm", "layout lane only")
    base = trial["before"]["algorithm"]
    a = (incumbent(db, base, key) if trial["scope"] == "full" else _run(source, entry, base))
    b = _run(source, entry, trial["candidate"])
    try:
        job = evaluate(key, entry, a, b, trial["before"]["judge"])
    except CostError as exc:
        exc.pair = [a,b]
        raise
    if trial["scope"] == "pilot":
        job["pilot_base"] = a
    return job


def screen(db, trial):
    rows, times = [], []
    for key in trial["cases"]:
        receipt = db.read(trial["id"] + "/cases/" + key)
        rows.append(receipt["row"])
        times.append(receipt["time"])
    summary = gates.algorithm_screen(rows, times, trial["policy"],
                                     {r["id"]: r["id"][0] for r in rows},
                                     pilot=trial["scope"] == "pilot")
    admission.screen(summary, rows, trial, trial["policy"])
    return summary


def questions(db, trial):
    for key in trial["cases"]:
        job = db.read(trial["id"] + "/cases/" + key)
        if job["row"]["status"] == "paired" and not job["row"]["same"]:
            yield key, solver.case_evidence(job)


def available_versions(state):
    """Compare complete registered hypotheses, not cherry-picked successes on the reserve."""
    used = set()
    for trial in reversed(state.runs.values()):
        if (trial["axis"] == "algorithm" and trial["scope"] == "full"
                and gates.fresh_feedback(state, trial) and not trial["screen"]["errors"]):
            pair = (trial["before"]["algorithm"], trial["candidate"])
            tag = tuple(sorted(v["id"] for v in pair))
            if tag not in used:
                used.add(tag)
                yield pair


def pilot_sample(table, policy, requested=None, *, history=()):
    population = {k: dict(n=v["devices"], pool="X") for k, v in table.items() if k.startswith("X")}
    if requested is not None:
        check(requested and set(requested) <= population.keys() and len(set(requested)) == len(requested),
              "only distinct exploratory netlists may be requested")
        return sorted(requested)
    if iteration.version(policy) != iteration.PREVIOUS:
        return iteration.rotate(population, policy["limits"]["pilot_size"], policy["sample_salt"], history)
    return evidence.balanced(population, policy["limits"]["pilot_size"], policy["sample_salt"])
