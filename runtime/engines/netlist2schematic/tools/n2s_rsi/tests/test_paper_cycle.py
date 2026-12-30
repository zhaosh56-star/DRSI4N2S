"""Disposable synthetic integration. No research files, actual agents or credentials."""
from contextlib import ExitStack
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from n2s_judge.evidence import digest
from n2s_rsi import calibration, codex_ballot, codex_packets, codex_readers, gt_review
from n2s_rsi import model, readers, reading, solver, storage, vision
from n2s_rsi.paper import batch, iteration, judge, panel, reference, runner, study
from n2s_rsi.tests.test_api_panels import render


def _entry(key):
    return dict(devices=6, family="synthetic." + key, gt=digest(vision.drawing(True) + key.encode()),
                topology=[{"R": 1}, {}, {"R-C": 1}, {}], text=key, source=digest(key.encode()))


def _source(public, table, key, *, image=False):
    return vision.drawing(True) + key.encode() if image else key.encode()


def _job(source, item, generator, *, replay=None):
    # Exactly three adverse regression families. All other developments improve.
    k = int(generator.split("return [(")[1].split(" ")[0])
    svg = vision.drawing(False).replace(b"R1", str(k).encode() + source)
    adverse = source.startswith((b"U", b"X")) or int(source[1:]) <= 3
    obs = dict(length=(k if adverse else 400-k) * 300, crossings=1, bends=250-k, connections=3)
    proof = dict(poses=[[0, 0, 0]] * 6, image=solver.encoded(svg), sha=digest(svg),
                 observation=obs, source=digest(source))
    if replay is not None:
        assert proof == replay
    return dict(status="ok", proof=proof, seconds=1.0)


class ColdProtocol(unittest.TestCase):
    # Keep these old independent-validation tests as a v2 replay contract.
    shared = False

    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        ctx.enter_context(study.neutral())
        self.tmp = Path(ctx.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.db = ctx.enter_context(storage.Ledger(self.tmp, new=True))
        env = dict(CODEX_THREAD_ID="synthetic-host", CODEX_SESSION_ID="synthetic-host")
        ctx.enter_context(patch.dict(os.environ, env))
        self.table = {k: _entry(k) for g, n in panel.SET.items()
                      for k in [g + ("%03d" % i) for i in range(1, n+1)]}
        ctx.enter_context(patch.object(panel, "load", return_value=self.table))
        ctx.enter_context(patch.object(panel, "verify", return_value=self.table))
        ctx.enter_context(patch.object(panel, "get", _source))
        ctx.enter_context(patch.object(batch, "one", _job))
        ctx.enter_context(patch.object(readers, "pixels", render))
        ctx.enter_context(patch.object(storage, "resources", return_value={"risks": []}))
        ctx.enter_context(patch.object(judge, "pool", return_value={
            "U%04d" % i: _entry("U%04d" % i) for i in range(96)}))
        ctx.enter_context(patch.object(vision, "connect", side_effect=AssertionError("no network")))
        seed = study.initial()
        base = {"G0/"+k: _job(k.encode(), row, seed["algorithm"]["code"])
                for k, row in self.table.items() if k.startswith("R")}
        policy = study.policy() if self.shared else study.previous_policy()
        self.db.record("init", dict(profile=study.PROFILE, env=dict(policy=policy),
                                   study=str(self.tmp), api_home=str(self.tmp), initial=seed,
                                   transport=model.CODEX_TRANSPORT, gt_review=model.GT_REVIEW), base)
        self.worker_no = 0
        self.state = study.State(self.db)

    def proposal(self, k):
        return study.register(self.db, self.state, goal="check synthetic spacing", axis="algorithm",
                              code=panel.seed()["generator"].replace("192", str(k)))

    def read_synthetic(self, choice=1):
        while True:
            reserve = None if iteration.shared(self.state.policy) else self.tmp/"fake"
            step = runner.advance(self.db, self.state, reserve=reserve)
            if step.get("next") != "codex-dispatch":
                return step
            t = self.state.active
            result = codex_readers.dispatch(self.db, self.state, t["id"])
            self.assertEqual(len(result["tasks"]), 3)
            keys = reading.panel_for(self.db, t)["keys"]
            for seat, pack in t["codex_wave"].items():
                path = codex_packets.location(self.tmp, pack)
                self.assertIn(study.PROMPT, (path / "instructions.txt").read_text("utf-8"))
                replies = [[i+1, "L" if keys[seat][n]["left"] == choice else "R", "模拟回执仅供测试"]
                           for i, n in enumerate(pack["slots"])]
                if callable(choice):
                    for n, row in zip(pack["slots"], replies, strict=True):
                        v = choice(keys[seat][n]["id"])
                        row[1] = v if v in ("U", "T") else "L" if keys[seat][n]["left"] == v else "R"
                self.worker_no += 1
                with patch.dict(os.environ, CODEX_THREAD_ID=f"synthetic-worker-{self.worker_no}"):
                    codex_ballot.submit(path, replies)
            self.state = study.State(self.db)

    def algorithm(self, n):
        rid = self.proposal(n)
        t = self.state.runs[rid]
        self.assertEqual(len(t["cases"]), 12)
        self.assertTrue(self.read_synthetic()["can_expand"])
        rid = study.register(self.db, self.state, axis="algorithm", goal=t["goal"],
                             parent=rid, code=t["candidate"]["code"])
        self.assertEqual(len(self.state.runs[rid]["cases"]), 30)
        self.assertEqual(self.read_synthetic()["outcome"], "promoted")
        self.assertEqual(self.state.current["algorithm"]["basis"], rid)

    def test_no_expansion_or_human_override_on_losing_pilot(self):
        rid = self.proposal(194)
        done = runner.advance(self.db, self.state, max_cases=1)
        self.assertEqual(done["done"], 1)
        self.state = study.State(self.db)
        self.assertFalse(self.read_synthetic(0)["can_expand"])
        self.assertEqual(self.state.completed, 0)
        t = self.state.runs[rid]
        with self.assertRaises(ValueError):
            study.register(self.db, self.state, axis="algorithm", goal=t["goal"], parent=rid,
                           code=t["candidate"]["code"])
        self.assertEqual(self.state.current, study.initial())

    def test_excessive_numerical_regressions_still_fail(self):
        with patch.dict(self.table, {k: _entry(k) for k in self.table}):
            rid = self.proposal(194)
            self.assertTrue(self.read_synthetic()["can_expand"])
            t = self.state.runs[rid]
            study.register(self.db, self.state, axis="algorithm", goal=t["goal"], parent=rid,
                           code=t["candidate"]["code"])
            # Make every final output more expensive, preserving a legitimate registered source.
            def all_adverse(source, item, generator):
                result = _job(source, item, generator)
                result["proof"]["observation"]["length"] = 200000
                return result
            with patch.object(batch, "one", all_adverse):
                result = runner.advance(self.db, self.state)
            self.assertEqual(result["outcome"], "rejected")
            self.assertIn("too_many_adverse_families", result["reasons"])
            self.assertEqual(self.state.current, study.initial())

    def test_pause_resumes_at_same_case(self):
        from n2s_rsi import controller
        self.proposal(194)
        runner.advance(self.db, self.state, max_cases=1)
        controller.request_pause(self.tmp, self.state, "hold this dry run")
        self.assertEqual(runner.advance(self.db, self.state)["status"], "paused")
        controller.resume(self.db, self.state)
        self.assertEqual(runner.advance(self.db, self.state, max_cases=1)["done"], 2)

    def review(self, code):
        source, choices = gt_review.conflicts(self.state)
        anchor = next(iter(choices), "R006")
        reference.present(self.db, self.state, [anchor], "Which alternative is easier to follow?")
        reloaded = study.State(self.db)
        self.assertEqual(reference.present(self.db, reloaded, None, None)["exploration"], 4)
        self.assertEqual(reloaded.gt_history, self.state.gt_history)
        self.assertEqual(len(self.state.gt_plan["references"]), 8)
        altered = dict(self.state.gt_plan, references=list(reversed(self.state.gt_plan["references"])))
        with self.assertRaises(ValueError):
            reference.check_selection(self.table, altered, self.state.gt_history[:-1])
        note = gt_review.template(self.state.gt_plan)
        for k in note["observations"]:
            note["observations"][k] = "fixture observation " + k
        note.update(pattern="fixture commonality", gap="fixture gap", change="fixture proposal")
        return study.register(self.db, self.state, axis="judge", goal="synthetic sign check",
                              code=code, notes=note)

    def test_missed_preferences_require_independent_new_families(self):
        self.algorithm(194)
        self.assertEqual(self.state.errors_since, 3)
        self.algorithm(196)
        self.assertEqual(self.state.schedule(), "targeted-GT")
        with self.assertRaises(ValueError):
            self.proposal(198)
        rid = self.review('def cost(drawing):\n    return drawing["bends"]\n')
        self.assertEqual(runner.advance(self.db, self.state)["next"], "independent-validation")
        self.assertEqual(len(self.state.consumed), 0)
        runner.advance(self.db, self.state, reserve=self.tmp/"fake", max_cases=2)
        self.state = study.State(self.db)
        self.assertEqual(len(self.state.consumed), 2)
        self.assertEqual(self.read_synthetic()["outcome"], "promoted")
        self.assertEqual(self.state.current["judge"]["basis"], rid)
        memory = reference.memory(self.db, study.State(self.db))
        self.assertEqual(memory["unseen"], 32)
        self.assertEqual(memory["reviews"][0]["trials"][-1]["outcome"], "promoted")
        self.assertEqual(memory["reviews"][0]["notes"]["pattern"], "fixture commonality")
        self.assertEqual(len(self.state.spent), 48)
        self.assertTrue(self.state.consumed.isdisjoint(r["family"] for r in self.table.values()))
        self.assertEqual(self.state.completed, 2)
        self.assertEqual(self.state.review_clock()["next_round"], 3)
        self.assertEqual(runner.replay(self.db, self.state)["experiments"], 5)
        self.state.rollback(self.db, "testing independent pointer rollback")
        self.assertEqual(self.state.current["judge"]["basis"], "E0")
        self.assertEqual(len(self.state.spent), 48)

    def test_weak_proposal_uses_no_confirmation_examples(self):
        self.algorithm(194)
        self.algorithm(196)
        self.review("def cost(drawing):\n    return drawing['length']\n")
        verdict = runner.advance(self.db, self.state)
        self.assertEqual(verdict["outcome"], "rejected")
        self.assertEqual(self.state.current["judge"]["basis"], "E0")
        self.assertFalse(self.state.consumed)
        self.assertEqual(self.state.completed, 2)
        self.assertFalse(calibration.due(self.state))

    def test_fixed_checkpoints_and_calibration_pause(self):
        self.algorithm(194)
        self.algorithm(196)
        self.review("def cost(drawing):\n    return drawing['bends']\n")
        self.assertEqual(self.read_synthetic()["outcome"], "promoted")
        for n in range(3, 7):
            self.algorithm(192 + n*2)
            if n in (3, 6):
                self.assertEqual(self.state.schedule(), "targeted-GT")
                self.review("def cost(drawing):\n    return drawing['bends'] * 2\n")
                self.assertEqual(runner.advance(self.db, self.state)["outcome"], "rejected")
        self.assertEqual(self.state.schedule(), "human-calibration")
        with self.assertRaises(ValueError):
            self.proposal(206)
        with patch.object(calibration, "history_pool", side_effect=AssertionError("no archive")):
            pack = calibration.build(self.db, self.state, 1)
        self.assertEqual(len(pack["entries"]), 8)
        self.assertEqual(study.State(self.db).completed, 6)
