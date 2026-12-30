"""P90 shared judgments.

An entry fixes two programs before seeing any future comparisons. Only the
official one enters algorithm gates. The same sealed panel also carries the
other prediction, never shown to readers. V4 scores distinct decisive pairs
within the current cycle. Keep the original v3 computation for journal replay.
"""
from __future__ import annotations

import ast
from math import isclose
import re

from n2s_judge.evidence import check, digest
from n2s_rsi import gates, gt_review, model, reading, solver
from . import comparison, iteration, program


def hypothesis(notes, code):
    """Bind the claim and the variable, never a preferred aesthetic answer."""
    check(notes["choice"] != "keep", "use keep-judge to file observations without a challenger")
    name = notes["metric"]
    if name:
        marker = re.search(r"(?m)^\s*#\s*@metric\s+" + re.escape(name)
                           + r"\s+(lower|higher)\s+(-|[a-zA-Z_]\w*)\s*(?:\|.*)?$", code)
        check(marker, "declare the measurement with @metric NAME lower|higher MASK")
        fn = program.parse(code, "cost")
        check(sum(isinstance(s, ast.Assign) and s.targets[0].id == name for s in fn.body) == 1,
              "give the measured value a single top-level assignment")
        mask = marker[2]
    else:
        mask = "-"
    return dict(choice=notes["choice"], metric=name, mask=mask, support=notes["support"])


def complexity(source):
    """Count syntax nodes rather than characters, cosmetic whitespace or comments."""
    return sum(1 for _ in ast.walk(program.parse(source, "cost")))


def history(groups, trial):
    """Descriptive only for wins. Do not count observations used to propose the formula."""
    primary = groups.get("field", []) + groups.get("C", [])
    past = [r for name, rows in groups.items() if name.startswith("seen-") for r in rows]
    human = [r for name, rows in groups.items() if name.startswith("engineer-") for r in rows]
    def describe(rows):
        clear = [r for r in rows if r["target"] in ("A", "B")]
        hits = [sum(r[k] == r["target"] for r in clear)
                for k in ("current_judge_decision", "proposed_decision")]
        lost = sum(r["current_judge_decision"] == r["target"] != r["proposed_decision"] for r in clear)
        return dict(n=len(clear), old=hits[0], new=hits[1], lost=lost)
    before, after = trial["before"]["judge"]["code"], trial["candidate"]["code"]
    return dict(status="diagnostic", reasons=[], primary_families=len(primary), independent=False,
                recent=describe(primary), history=describe(past), human=describe(human),
                size=[complexity(before), complexity(after)])


def _measure(code, name, mask, a, b):
    """Does a declared signal actually affect the result on a real, applicable pair?

    Replace only this intermediate value by its counterpart, within the same
    bounded interpreter. Zero-weight, unused and masked fields prove nothing.
    """
    body = program.parse(code, "cost").body
    i = next(i for i, s in enumerate(body) if isinstance(s, ast.Assign) and s.targets[0].id == name)
    def prefix(obs):
        env = dict(drawing=obs)
        machine = program.Machine()
        machine.statements(body[:i+1], env)
        val = program.number(env[name])
        saved = env.copy()
        machine.statements(body[i+1:-1], env)
        valid = env.get(mask, False)
        if mask != "-" and not (valid is True or type(valid) in (int, float) and valid > 0):
            return None
        if env.get(name) != val:
            return None
        return saved, val, program.number(machine.value(body[-1].value, env))
    try:
        x, y = prefix(a), prefix(b)
        if x is None or y is None or x[1] == y[1]:
            return False
        for own, other in ((x, y), (y, x)):
            vm = program.Machine()
            env = dict(own[0], **{name: other[1]})
            vm.statements(body[i+1:-1], env)
            if program.number(vm.value(body[-1].value, env)) != own[2]:
                return True
    except (ValueError, ArithmeticError, TypeError, IndexError, KeyError):
        # A counterfactual can be undefined even when both real predictions are valid.
        pass
    return False


def pair_id(pair):
    """Do not give credit twice for reversed sides or changes in a non-painted title."""
    return model.fingerprint(sorted(digest(reading.delivery.displayed(solver.decoded(s)))
                                    for s in pair["pictures"]))


def prediction(state, trial, key, pair):
    result = comparison.predict(trial, key, pair)
    active = trial["meta"].get("parallel")
    if not active:
        return result
    original = state.runs[active["proposal"]]
    old, new = original["before"]["judge"], original["candidate"]
    is_trial = active["mode"] == "trial"
    check(trial["before"]["judge"] == (new if is_trial else old), "changed official judge")
    official = dict(decision=result["current_judge_decision"], delta=result["current_judge_delta"])
    left, right = (p["drawing"] for p in pair["inputs"])
    try:
        alternate = comparison.compare((old if is_trial else new)["code"], left, right)
    except comparison.CostError:
        # An invalid shadow formula cannot block a valid algorithm ballot.
        result["parallel"] = dict(error="invalid_alternate")
        return result
    x, y = (alternate, official) if is_trial else (official, alternate)
    h = original["meta"]["claim"]
    effect = bool(h["metric"]) and _measure(new["code"], h["metric"], h["mask"], left, right)
    result["parallel"] = dict(old=x["decision"], new=y["decision"], old_delta=x["delta"],
                              new_delta=y["delta"], effect=effect)
    return result


def attach(trial, bundle, stats, labels):
    """Store only compact score rows. No extra images, ballots or algorithm runs."""
    policy = trial["policy"]
    if (trial["axis"] != "algorithm" or not iteration.shared(policy)
            or not iteration.parallel_scope(policy, trial["scope"])):
        return
    if iteration.periodic(policy) and not trial["meta"].get("parallel"):
        return  # No open contest. The original ballots remain available for research.
    rows = []
    for v in labels:
        pair = bundle["questions"][v["id"]]
        p = pair["prediction"]
        rows.append(dict(key=v["id"], family=p["family"], images=pair_id(pair),
                         target=v["target"], **p.get("parallel", {})))
    stats["shared_rows"] = rows


def previous_images(db):
    """Reconstruct exposure before v3 without changing the old registrations."""
    seen = set()
    for e in db.events:
        if e["op"] == "paper_rules" and iteration.shared(e["data"]["policy"]):
            break
        if e["op"] == "review" and e["data"]["round"] + "/panel" in db.objects:
            panel = db.read(e["data"]["round"] + "/panel")
            for key, pair in panel["questions"].items():
                if key.startswith("R"):
                    seen.add(pair_id(pair))
    return seen


def _formal_rows(state):
    """V3 replay only: one latest, globally fresh answer per formal family."""
    seen = state.earlier_images.copy()
    latest = {}
    counts = dict(repeats=0, unclear=0, invalid=0, superseded=0, ballots=0)
    for t in state.runs.values():
        if t["axis"] != "algorithm" or t["scope"] != "full" or t["phase"] != "closed":
            continue
        voting = gates.fresh_feedback(state, t) and t["outcome"] != "stopped"
        within = voting and t["meta"].get("parallel") == state.match
        for r in t.get("votes", {}).get("shared_rows", []):
            duplicate = r["images"] in seen
            seen.add(r["images"])
            if not within:
                continue
            counts["ballots"] += 1
            if r.get("error"):
                counts["invalid"] += 1
            elif duplicate:
                counts["repeats"] += 1
            elif r["target"] not in ("A", "B"):
                counts["unclear"] += 1
            else:
                counts["superseded"] += r["family"] in latest
                latest[r["family"]] = dict(r, trial=t["id"])
    return list(latest.values()), counts


def _pilot_replay(db, state, t):
    """At v3 cutover only, compute the missing side from the already frozen formula."""
    bundle = reading.panel_for(db, t)
    shadow = dict(t, meta=dict(t["meta"], parallel=state.match))
    rows = []
    for label in db.read(t["id"] + "/labels"):
        key = label["id"]
        pair = bundle["questions"][key]
        pred = prediction(state, shadow, key, pair)
        other = pred.pop("parallel")
        check(pred == pair["prediction"], "different original pilot prediction")
        rows.append(dict(key=key, family=pred["family"], images=pair_id(pair),
                         target=label["target"], **other))
    return rows


def _cycle_rows(state, *, upgrade_db=None):
    """Only an exact registration can contribute. Deduplication resets with it."""
    seen, rows = set(), []
    counts = dict(repeats=0, unclear=0, invalid=0, superseded=0, ballots=0,
                  pilot_pairs=0, formal_pairs=0, source="X+R")
    ids = list(state.runs)
    for rid in ids[ids.index(state.match["proposal"]) + 1:]:
        t = state.runs[rid]
        if (t["axis"] != "algorithm" or t["phase"] != "closed" or t["outcome"] == "stopped"
                or not gates.fresh_feedback(state, t)):
            continue
        if upgrade_db is not None and t["scope"] == "pilot":
            answers = _pilot_replay(upgrade_db, state, t)
        elif t["meta"].get("parallel") == state.match:
            answers = t["votes"]["shared_rows"]
        else:
            continue
        for r in answers:
            counts["ballots"] += 1
            if r.get("error"):
                counts["invalid"] += 1
            elif r["target"] not in ("A", "B"):
                counts["unclear"] += 1
            elif r["images"] in seen:
                counts["repeats"] += 1
            else:
                seen.add(r["images"])
                counts["pilot_pairs" if t["scope"] == "pilot" else "formal_pairs"] += 1
                rows.append(dict(r, trial=t["id"]))
    return rows, counts


def _minimum(policy):
    return policy["judge"]["minimum_pairs" if iteration.periodic(policy) else "minimum_families"]


def _different_scale(rows):
    """Reject trivial rescaling as evidence for a new measuring capability."""
    base = next((r for r in rows if r["old_delta"]), None)
    if base is None:
        return any(r["new_delta"] for r in rows)
    return any(not isclose(r["old_delta"] * base["new_delta"],
                           r["new_delta"] * base["old_delta"], rel_tol=1e-10)
               for r in rows)


def score(state):
    if not state.match:
        return None
    rows, counts = _cycle_rows(state) if iteration.periodic(state.policy) else _formal_rows(state)
    return _tally(state, state.policy, rows, counts)


def _tally(state, policy, rows, counts):
    n = len(rows)
    hits = [sum(r[k] == r["target"] for r in rows) for k in ("old", "new")]
    old, new = hits
    broken = sum(r["old"] == r["target"] != r["new"] for r in rows)
    corrected = sum(r["new"] == r["target"] != r["old"] for r in rows)
    t = state.runs[state.match["proposal"]]
    return dict(**state.match, **counts, compared=n, old_hits=old, new_hits=new,
                old_rate=old/n if n else None, new_rate=new/n if n else None,
                minimum=_minimum(policy),
                old=t["before"]["judge"]["basis"], new=t["id"],
                corrected=corrected, broken=broken, effects=sum(r["effect"] for r in rows),
                changed_scale=_different_scale(rows),
                abstentions=[sum(r[k] is None for r in rows) for k in ("old", "new")],
                pairs=model.fingerprint(rows))


def decide(stats, screen, claim):
    """V4 settles once, comparing hit counts on a common, nonempty denominator."""
    if stats.get("source") == "X+R":
        if stats["invalid"]:
            return "rejected", "invalid_alternate"
        if not stats["compared"]:
            return "rejected", "no_valid_pairs"
        if stats["new_hits"] < stats["old_hits"]:
            return "rejected", "lower_agreement"
        if stats["new_hits"] == stats["old_hits"]:
            return "promoted", "equal_agreement"
        return "promoted", "higher_agreement"

    # V3 historical events must still reproduce their exact decision and reason.
    trial = stats["mode"] == "trial"
    if stats["invalid"]:
        # During a trial the alternate is the OLD judge. Never roll back to a
        # formula that cannot score the observed pair, or credit a win for that.
        return ("retained" if trial else "rejected"), "invalid_alternate"
    if stats["compared"] < stats["minimum"]:
        return "waiting", "insufficient_pairs"
    if stats["new_hits"] > stats["old_hits"]:
        return "promoted", "higher_agreement"
    if stats["new_hits"] < stats["old_hits"]:
        return ("rollback" if trial else "rejected"), "lower_agreement"
    if trial:
        return "retained", "equal_after_trial"
    if stats["broken"] or screen["history"]["new"] < screen["history"]["old"] or screen["human"]["lost"]:
        return "rejected", "tie_with_losses"
    if claim["choice"] == "simplify" and screen["size"][1] < screen["size"][0] and not screen["history"]["lost"]:
        return "trial", "simpler_formula"
    if (claim["metric"] and len(claim["support"]) >= 2
            and stats["effects"] and stats["changed_scale"]):
        return "trial", "measured_effect"
    return "rejected", "no_new_evidence"


def verdict(state):
    check(state.comparison_due(), "no judge comparison due")
    return _verdict(state, score(state))


def _verdict(state, data):
    t = state.runs[data["proposal"]]
    outcome, reason = decide(data, t["screen"], t["meta"]["claim"])
    return dict(**data, at=state.completed, outcome=outcome, reason=reason)


def upgrade_verdict(db, state, policy):
    """Settle only a single still-open v3 cycle at its first review. Do not merge windows."""
    match = state.match
    prior = [d for d in state.comparisons if d["proposal"] == match["proposal"]]
    check(iteration.periodic(policy) and match["mode"] == "challenger"
          and len(prior) == 1 and prior[0]["outcome"] == "waiting"
          and prior[0]["at"] == state.reviewed_at == state.completed
          and state.last_gt_cutoff == next(reversed(state.runs)),
          "expected one unresolved challenger at its first completed checkpoint")
    rows, counts = _cycle_rows(state, upgrade_db=db)
    stats = _tally(state, policy, rows, counts)
    return dict(_verdict(state, stats), retrospective=True)


def settle(db, state):
    result = verdict(state)
    db.record("paper_comparison", result)
    state.apply(db.events[-1])
    return result


def summary(state):
    return dict(official=state.current["judge"]["basis"], active=score(state),
                last=state.comparisons[-1] if state.comparisons else None,
                reviewed=state.review_count, due=state.comparison_due(),
                source="X+R" if iteration.periodic(state.policy) else "R",
                minimum=_minimum(state.policy),
                last_fault=state.judge_faults[-1] if state.judge_faults else None)


def keep(db, state, notes):
    check(iteration.shared(state.policy) and state.schedule() in ("judge-proposal", "judge-notes"),
          "study the registered GT before filing observations")
    plan = state.gt_plan
    receipt = gt_review.validate(plan, notes)
    check(notes["choice"] == "keep" and not notes["metric"], "select keep without a proposed metric")
    key = receipt["plan"]
    path = "notes/" + key
    record = dict(plan=key, path=path, after=state.completed, receipt=receipt)
    db.record("paper_keep", record, {path: notes})
    state.apply(db.events[-1])
    return dict(after=state.completed, kept=state.current["judge"]["basis"], next=state.schedule())


def fault(state, trial, key, pair):
    """Find a usable prior judge. A stopped attempt is never scored with mixed formulas."""
    entry = state.table[key]
    failed = trial["before"]["judge"]
    check(failed["basis"] != "E0", "frozen E0 failed; check the input and drawing evidence")
    current = failed
    while True:
        try:
            item = comparison.evaluate(key, entry, *pair, current)
        except comparison.CostError:
            check(current["basis"] != "E0", "frozen E0 failed; check the drawing evidence")
            current = state.runs[current["basis"]]["before"]["judge"]
            continue
        check(item["row"]["status"] == "paired" and current != failed, "unreproducible score fault")
        return dict(round=trial["id"], key=key, failed=failed["basis"], restore=current["basis"])


def audit_fault(db, state, trial):
    from . import batch, panel

    data = trial["fault"]
    pair = db.read(trial["id"] + "/fault")
    key = data["key"]
    source = panel.get(state.study, state.table, key)
    for arm, version in zip(pair, [trial["before"]["algorithm"], trial["candidate"]], strict=True):
        batch.one(source, state.table[key], version["code"], replay=arm["proof"])
    if trial["scope"] == "full":
        check(pair[0] == comparison.incumbent(db, trial["before"]["algorithm"], key), "wrong base")
    check(fault(state, trial, key, pair) == data, "different failed formula")
