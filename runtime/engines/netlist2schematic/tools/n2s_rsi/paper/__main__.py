"""P90 protocol runner. Always address an explicit, isolated research directory."""
from __future__ import annotations

import argparse
from contextlib import nullcontext, redirect_stdout
import json
from pathlib import Path
import sys

from n2s_judge.evidence import check
from n2s_judge.release import parse
from n2s_rsi import calibration, codex_readers, controller, gt_review, storage
from . import panel, prospective, reference, runner, study, workspace


def parser():
    ap = argparse.ArgumentParser(prog="python -m n2s_rsi.paper", description=__doc__)
    ap.add_argument("--home", required=True, type=Path)
    sub = ap.add_subparsers(dest="cmd", required=True)
    initial = sub.add_parser("init")
    initial.add_argument("--public", required=True, type=Path)
    initial.add_argument("--baseline", required=True, type=Path)
    for name in ("status", "audit", "resume", "calibration", "gt-memory"):
        sub.add_parser(name)
    for name in ("export", "inspect"):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True, type=Path)
        if name == "inspect":
            p.add_argument("--round")
            p.add_argument("--cases", nargs="+", required=True)
    s = sub.add_parser("propose")
    s.add_argument("axis", choices=("algorithm", "judge"))
    s.add_argument("--program", type=Path, required=True)
    s.add_argument("--hypothesis", required=True)
    s.add_argument("--notes", type=Path)
    s.add_argument("--cases", nargs="+", help="optional X-only pilot subset")
    s.add_argument("--pilot-judge", action="store_true")
    sub.add_parser("expand").add_argument("pilot")
    ref = sub.add_parser("gt-review")
    ref.add_argument("--cases", nargs="+")
    ref.add_argument("--issue")
    sub.add_parser("keep-judge").add_argument("--notes", required=True, type=Path)
    step = sub.add_parser("run")
    step.add_argument("--max-cases", type=int)
    step.add_argument("--reserve", type=Path)
    native = sub.add_parser("codex-dispatch")
    native.add_argument("--round", required=True)
    native.add_argument("--replace-unfinished", action="store_true")
    sub.add_parser("calibrate").add_argument("reply", type=Path)
    for k in ("pause", "rollback"):
        sub.add_parser(k).add_argument("--reason", required=True)
    return ap


def action(o, db, state):
    cmd = o.cmd
    if cmd in ("init", "status"):
        return state.summary(db)
    if cmd == "audit":
        return runner.replay(db, state)
    if cmd == "gt-memory":
        return reference.memory(db, state)
    if cmd == "export":
        return workspace.export(state, o.out.resolve())
    if cmd == "inspect":
        return workspace.cases(db, state, o.cases, o.out.resolve(), o.round)
    if cmd == "keep-judge":
        return prospective.keep(db, state, parse(o.notes.read_bytes()))
    if cmd == "gt-review":
        if state.comparison_due():
            return dict(next="run", reason="finish the shared comparison first")
        if state.gt_plan:
            check(not o.cases and not o.issue, "resume the original reference plan")
        elif not o.cases or not o.issue:
            source, cases = gt_review.conflicts(state)
            return dict(conflicts=source, examples=cases, next="supply --cases and --issue",
                        guide="有分歧就从中选择。没有分歧时，从本轮已观察的电路中自主提出一个可检验的问题。")
        else:
            check(state.schedule() == "targeted-GT", "not at a judge checkpoint")
        return reference.present(db, state, o.cases, o.issue)
    if cmd == "propose":
        check((o.axis == "judge") == bool(o.notes), "only judge proposals require reference notes")
        check(o.axis == "judge" or not o.pilot_judge, "use --pilot-judge for a judge only")
        check(o.program.stat().st_size <= 50000, "proposal is too large")
        rid = study.register(db, state, axis=o.axis, code=o.program.read_text("utf-8-sig"),
                             goal=o.hypothesis, pilot_judge=o.pilot_judge, requested=o.cases,
                             notes=parse(o.notes.read_bytes()) if o.notes else None)
        return dict(round=rid, cases=len(state.active["cases"]), next="run")
    if cmd == "expand":
        check(o.pilot in state.runs, "unknown pilot")
        t = state.runs[o.pilot]
        notes = db.read(o.pilot + "/gt-notes") if t["axis"] == "judge" else None
        rid = study.register(db, state, axis=t["axis"], goal=t["goal"],
                             code=t["candidate"]["code"], parent=t["id"], notes=notes)
        return dict(round=rid, cases=len(state.active["cases"]), next="run")
    if cmd == "run":
        return runner.advance(db, state, reserve=o.reserve, max_cases=o.max_cases)
    if cmd == "codex-dispatch":
        return codex_readers.dispatch(db, state, o.round, replace=o.replace_unfinished)
    if cmd == "pause":
        return dict(status=controller.request_pause(db.home, state, o.reason))
    elif cmd == "resume":
        controller.resume(db, state)
    elif cmd == "calibration":
        deck = calibration.expose(db, state)
        return dict(number=deck["number"], path=str(db.home / calibration.PAGE))
    elif cmd == "calibrate":
        calibration.submit(db, state, parse(o.reply.read_bytes()))
    elif cmd == "rollback":
        state.rollback(db, o.reason)
    else:
        raise ValueError("invalid command")
    return state.summary(db)


def main(argv=None):
    o = parser().parse_args(argv)
    home = o.home.resolve()
    create = o.cmd == "init"
    read_only = o.cmd in ("status", "audit", "export", "inspect", "pause", "gt-memory")
    if create:
        check(not home.exists() or not any(home.iterdir()), "initialize in a new empty directory")
        panel.load(o.public.resolve())
    else:
        check((home / "journal.sqlite3").is_file(), "no paper ledger here")
    with study.neutral(), nullcontext() if read_only else storage.writer(home):
        with storage.Ledger(home, new=create, readonly=read_only) as db:
            if create:
                with redirect_stdout(sys.stderr):
                    study.initialize(db, o.public.resolve(), o.baseline.resolve())
            state = study.State(db)
            state.compatible()
            return action(o, db, state)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, TimeoutError) as exc:
        sys.exit(f"paper90: {exc}")
