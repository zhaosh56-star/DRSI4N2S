"""Run a single registered study step, preserving the shared blind and admission protocols."""
from __future__ import annotations

from n2s_judge.evidence import check
from n2s_rsi import calibration, codex_readers, controller, gates, gt_review, reading
from . import batch, comparison, iteration, judge, panel, prospective, reference


def _read(db, state):
    t = state.active
    codex_readers.collect(db, state)
    if codex_readers.pending(t):
        return {"next": "codex-wait" if t.get("codex_wave") else "codex-dispatch",
                "round": t["id"], "size": t["review"]["size"]}
    bundle = reading.panel_for(db, t)
    codex_readers.verify(db, t, bundle)
    for seat in reading.READERS:
        if seat not in t["raters"]:
            reading.submit(db, state, codex_readers.assemble(db, t, bundle, seat),
                           "AI", codex_readers.reader_id(t, seat), automated=True)
    stats, labels = resolve(db, state, t, bundle)
    state.write(db, "votes", summary=stats, evidence={"labels": labels})
    return None


def resolve(db, state, t, bundle):
    stats, labels = reading.resolve_pairs(
        db, t, t["policy"], lambda k, pair: prospective.prediction(state, t, k, pair))
    prospective.attach(t, bundle, stats, labels)
    return stats, labels


def finish(db, state):
    t = state.active
    outcome, reasons = gates.final_decision(t)
    state.write(db, "close", outcome=outcome, reasons=reasons)
    result = dict(round=t["id"], outcome=outcome, reasons=reasons,
                can_expand=gates.can_expand(t), errors=t["screen"].get("errors", {}),
                wins=t.get("votes", {}).get("counts"), formal=state.completed)
    if state.comparison_due():
        result["judge_decision"] = prospective.settle(db, state)
    return dict(result, next=state.schedule())


def _layout(db, state, max_cases):
    t = state.active
    for key in t["cases"][len(t["done"]):]:
        if max_cases is not None and max_cases <= 0:
            return False
        reason = controller.pending(db, state)
        if reason:
            controller.suspend(db, state, reason)
            return False
        state.ready(db)
        entry = state.table[key]
        source = panel.get(state.study, state.table, key)
        try:
            job = comparison.case(db, t, key, entry, source)
        except comparison.CostError as exc:
            if not iteration.shared(t["policy"]) or t["before"]["judge"]["basis"] == "E0":
                raise
            data = prospective.fault(state, t, key, exc.pair)
            state.write(db, "paper_fault", evidence={"fault": exc.pair},
                        **{k:v for k,v in data.items() if k != "round"})
            return False
        state.write(db, "case", key=key, evidence={"cases/" + key: job})
        if max_cases is not None:
            max_cases -= 1
    return True


def advance(db, state, *, reserve=None, max_cases=None):
    check(max_cases is None or max_cases >= 1, "positive case budget required")
    check(not iteration.shared(state.policy) or reserve is None, "P90 uses no reserve batch")
    if state.comparison_due():  # A crash after closing the formal run is recoverable.
        result = prospective.settle(db, state)
        return dict(judge_decision=result, next=state.schedule())
    t = state.active
    if not t or state.paused:
        return state.summary(db)
    reason = controller.pending(db, state)
    if reason:
        controller.suspend(db, state, reason)
        return state.summary(db)
    state.ready(db)
    if t["phase"] == "work":
        if t["axis"] == "algorithm":
            if not _layout(db, state, max_cases):
                if "fault" in t:
                    return dict(next=state.schedule(), round=t["id"], outcome="stopped",
                                reasons=t["reasons"], judge_rollback=t["fault"], formal=state.completed)
                return dict(next=state.schedule(), done=len(t["done"]), total=len(t["cases"]))
            summary = comparison.screen(db, t)
        else:
            summary = judge.screen(db, state, t)
        state.write(db, "screen", summary=summary)
    if t["phase"] == "screened":
        if t["axis"] == "algorithm":
            if t["scope"] == "full" and t["screen"]["reasons"]:
                return finish(db, state)
            pairs = comparison.questions(db, t)
        elif iteration.shared(t["policy"]):
            state.write(db, "paper_stage")
            return dict(round=t["id"], outcome=t["outcome"], reasons=t["reasons"],
                        next=state.schedule(), judge_cycle=prospective.summary(state))
        else:
            if t["scope"] != "full" or t["screen"]["reasons"]:
                return finish(db, state)
            if reserve is None:
                return dict(next="independent-validation", round=t["id"])
            if not judge.independent(db, state, reserve, max_cases):
                return dict(next="paused" if state.paused else "independent-validation", round=t["id"])
            pairs = judge.questions(db, state, t)
        if not reading.prepare_pairs(db, state, pairs,
                                     lambda k, p: prospective.prediction(state, t, k, p)):
            return finish(db, state)
    if t["phase"] == "reading":
        action = _read(db, state)
        if action:
            return action
    return finish(db, state)


def replay(db, state):
    """Revalidate accepted and rejected developments; do not optimize or open T."""
    panel.verify(state.study)
    db.audit()
    checked = 0
    for k, entry in state.table.items():
        if not k.startswith("R"):
            continue
        row = db.read("G0/" + k)
        source = panel.get(state.study, state.table, k)
        batch.one(source, entry, state.init["initial"]["algorithm"]["code"], replay=row["proof"])
        checked += 1
    for t in state.runs.values():
        if t["axis"] == "algorithm":
            if "fault" in t:
                prospective.audit_fault(db, state, t)
                checked += 2
            for k in t["done"]:
                key = t["id"] + "/cases/" + k
                job = db.read(key)
                entry = state.table[k]
                source = panel.get(state.study, state.table, k)
                b = job["proposed"]
                a = (comparison.incumbent(db, t["before"]["algorithm"], k) if t["scope"] == "full"
                     else job["pilot_base"])
                for arm, version in ((a, t["before"]["algorithm"]), (b, t["candidate"])):
                    if arm["status"] == "ok":
                        batch.one(source, entry, version["code"], replay=arm["proof"])
                        checked += 1
                claim = comparison.evaluate(k, entry, a, b, t["before"]["judge"])
                check(job == (dict(claim, pilot_base=a) if t["scope"] == "pilot" else claim),
                      "case audit changed")
            if "screen" in t:
                check(comparison.screen(db, t) == t["screen"], "algorithm audit changed")
        elif "screen" in t:
            check(judge.screen(db, state, t) == t["screen"], "judge audit changed")
        if "review" in t:
            bundle = reading.panel_for(db, t)
            codex_readers.verify(db, t, bundle)
            expected = (comparison.questions(db, t) if t["axis"] == "algorithm"
                        else judge.questions(db, state, t))
            pairs = reading.select(expected, t["policy"]["sample_salt"],
                                   t["policy"]["limits"]["review_size"])
            frozen = {k: dict(p, prediction=prospective.prediction(state, t, k, p)) for k, p in pairs.items()}
            check(frozen == bundle["questions"], "sampling audit changed")
        if "votes" in t:
            stats, labels = resolve(db, state, t, bundle)
            check((stats, labels) == (t["votes"], db.read(t["id"] + "/labels")), "blind audit changed")
    calibration.verify(db, state)
    history = []
    for event in db.events:
        if event["op"] == "gt_reference":
            plan = event["data"]
            reference.check_selection(state.table, plan, history)
            history.append(plan)
        if event["op"] == "start" and event["data"]["axis"] == "judge":
            key = event["data"]["id"]
            notes = db.read(key + "/gt-notes")
            receipt = gt_review.validate(plan, notes)
            check(state.runs[key]["gt_review"] == receipt, "GT review record changed")
            if iteration.shared(state.runs[key]["policy"]):
                check(prospective.hypothesis(notes, state.runs[key]["candidate"]["code"])
                      == state.runs[key]["meta"]["claim"], "GT claim changed")
        if event["op"] == "paper_keep":
            record = event["data"]
            notes = db.read(record["path"])
            check(gt_review.validate(plan, notes) == record["receipt"] and notes["choice"] == "keep"
                  and not notes["metric"], "GT-only review changed")
    return dict(status="verified", deliveries=checked, experiments=len(state.runs), journal=db.tip)
