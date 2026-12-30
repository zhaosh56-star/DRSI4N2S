"""Prospective P90 rules, independent of the product RSI policy and frozen dataset."""
from __future__ import annotations

from collections import Counter
from math import ceil

from n2s_judge.evidence import check
from n2s_rsi import evidence, model

PREVIOUS = "p90-rules-v1"
VERSION = "p90-rules-v2"
SHARED = "p90-rules-v3"
CURRENT = "p90-rules-v4"
V3_CONTRACT = "092935cbde888c9c0b508543e131335819333082851dcd0efb8546064cc81664"
V2_CONTRACT = "b8a3e3e61e348c643d4efd57e05bab1349a2b052928ab75a3fabf49f8b08435e"
# Exact predecessor, including the baseline, the reader prompt, the corpus and the reserve.
PREVIOUS_CONTRACT = "3c5f338f788f07140c6c5a3f37be6973e6881038e726f26ceb394de94402b48b"


def policy(original):
    """Only the P90 reach criterion differs from the upstream admission thresholds."""
    return dict(original, paper_rules=VERSION, algorithm=dict(
        original["algorithm"], min_families=1, min_changed_fraction=0.10))


def version(policy):
    value = policy.get("paper_rules", PREVIOUS)
    check(value in (PREVIOUS, VERSION, SHARED, CURRENT), "unknown P90 rules")
    return value


def shared(policy):
    return version(policy) in (SHARED, CURRENT)


def periodic(policy):
    return version(policy) == CURRENT


def forward(original):
    """Keep the generator and its ballot unchanged. Replace only the judge protocol."""
    check(version(original) == VERSION, "upgrade from the registered P90 v2 policy")
    clock = {k: original["judge"][k] for k in
             ("due_after_rounds", "due_after_errors", "fixed_checkpoints")}
    return dict(original, paper_rules=SHARED, judge=dict(
        **clock, protocol="p90-shared-v1", population="new-formal-pairs",
        minimum_families=minimum(original, 30), max_challengers=1))


def cycle_policy(original):
    """Keep review triggers and algorithm gates intact. Compare one pair once per cycle."""
    check(version(original) == SHARED, "expected the P90 v3 policy")
    judge = dict(original["judge"])
    del judge["minimum_families"]
    judge.update(protocol="p90-shared-v2", population="cycle-pilot-and-formal-pairs",
                 minimum_pairs=1, tie="promote", empty="keep")
    return dict(original, paper_rules=CURRENT, judge=judge)


def parallel_scope(policy, scope):
    return scope == "full" or (scope == "pilot" and periodic(policy))


def minimum(policy, families):
    gate = policy["algorithm"]
    return max(gate["min_families"], ceil(gate["min_changed_fraction"] * families))


def exposures(runs):
    """Count only actually executed X attempts, including failures. Never use votes."""
    visits, last = Counter(), {}
    for i, trial in enumerate(runs, 1):
        if trial["axis"] == "algorithm" and trial["scope"] == "pilot":
            for key in trial["done"]:
                visits[key] += 1
                last[key] = i
    return visits, last


def rotate(population, count, salt, runs):
    """Minimise repeat visits first, then balance the pilot against the X size distribution."""
    visits, last = exposures(runs)
    if not visits:
        # Keep the first pilot identical across clean replicas and the v1 study.
        return evidence.balanced(population, count, salt)
    # Bands in the P90 study design. A prefix of a new pass may share a pilot
    # with the end of the previous pass, but no case can occur twice in it.
    band = {key: 0 if item["n"] <= 10 else 1 if item["n"] <= 15 else 2
            for key, item in population.items()}
    sizes = Counter(band.values())
    # Carry fractional targets across pilot boundaries. Rounding each pilot
    # independently would gradually exhaust one size band ahead of the others.
    taken = Counter()
    for key, n in visits.items():
        taken[band[key]] += n
    prior = sum(taken.values())
    remaining = set(population)
    rank = {key: model.fingerprint([salt, key]) for key in population}
    result = []
    for step in range(1, min(count, len(population)) + 1):
        # Integer deficit prevents precision-dependent sampling on different hosts.
        def priority(key):
            b = band[key]
            deficit = (prior + step) * sizes[b] - taken[b] * len(population)
            return visits[key], -deficit, last.get(key, 0), rank[key], key

        chosen = min(remaining, key=priority)
        remaining.remove(chosen)
        result.append(chosen)
        taken[band[chosen]] += 1
    return result


def summary(state):
    visits, _ = exposures(state.runs.values())
    families = len({r["family"] for k, r in state.table.items() if k.startswith("R")})
    return dict(version=version(state.policy), effective_after=state.rules_after,
                pilot_covered=len(visits), pilot_total=len(state.reference_ids),
                min_changed=minimum(state.policy, families), families=families)


def transition(state, previous, current):
    """Only permit an idle, exact v1 study to adopt the three new rules prospectively."""
    check(model.fingerprint(state.env) == PREVIOUS_CONTRACT
          and state.framework == state.env["tool"] and state.rules_after is None,
          "expected the original P90 v3 controller, without a prior upgrade")
    check(state.completed > 0 and state.schedule() == "algorithm-pilot" and not state.gt_plan
          and not state.active and not state.paused
          and next(reversed(state.runs.values()))["scope"] == "full",
          "finish the current proposal, review and calibration before upgrading")
    check(current == dict(state.env, tool=current["tool"], policy=policy(state.policy))
          and current["tool"] != state.env["tool"], "unexpected change to the study contract")
    return dict(previous=previous, from_contract=PREVIOUS_CONTRACT, to_contract=model.fingerprint(current),
                tool=current["tool"], policy=current["policy"], after=state.completed,
                last_trial=next(reversed(state.runs)), algorithm=state.current["algorithm"]["id"],
                judge=state.current["judge"]["id"])


def upgrade(state, previous, current):
    """Append one v2 -> v3 transition. Never reclassify an earlier trial."""
    check(model.fingerprint(state.env) == V2_CONTRACT and state.framework == state.env["tool"]
          and version(state.policy) == VERSION, "expected the pinned P90 v2 controller")
    check(state.completed and not state.paused and not state.active and not state.gt_plan
          and state.schedule() == "algorithm-pilot"
          and next(reversed(state.runs.values()))["scope"] == "full",
          "finish the current proposal, review and calibration before upgrading")
    check(current == dict(state.env, tool=current["tool"], policy=forward(state.policy))
          and current["tool"] != state.env["tool"], "unexpected change to the study contract")
    return dict(previous=previous, from_contract=V2_CONTRACT, to_contract=model.fingerprint(current),
                tool=current["tool"], policy=current["policy"], after=state.completed,
                last_trial=next(reversed(state.runs)), algorithm=state.current["algorithm"]["id"],
                judge=state.current["judge"]["id"])


def cycle_upgrade(state, previous, current):
    """Pin v3 and upgrade between completed rounds, without consuming a human checkpoint."""
    check(model.fingerprint(state.env) == V3_CONTRACT and state.framework == state.env["tool"]
          and version(state.policy) == SHARED, "expected the pinned P90 v3 controller")
    check(state.completed and not state.paused and not state.active and not state.gt_plan
          and state.schedule() in ("algorithm-pilot", "human-calibration")
          and next(reversed(state.runs.values()))["scope"] == "full",
          "finish the current proposal and judge review before upgrading")
    check(current == dict(state.env, tool=current["tool"], policy=cycle_policy(state.policy))
          and current["tool"] != state.env["tool"], "unexpected change to the study contract")
    return dict(previous=previous, from_contract=V3_CONTRACT, to_contract=model.fingerprint(current),
                tool=current["tool"], policy=current["policy"], after=state.completed,
                last_trial=next(reversed(state.runs)), algorithm=state.current["algorithm"]["id"],
                judge=state.current["judge"]["id"])
