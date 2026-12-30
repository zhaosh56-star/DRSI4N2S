"""Cycle-scoped judge comparisons on disposable P90 ledgers and synthetic votes."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from n2s_rsi import model, reading
from n2s_rsi.paper import batch, iteration, prospective, runner, study
from n2s_rsi.tests import test_paper_shared as fixtures


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.c = c = fixtures.lab()
        self.addCleanup(c.doCleanups)
        c.algorithm(194)
        c.algorithm(196)
        self.assertEqual(c.state.schedule(), "targeted-GT")
        self.assertEqual(c.state.completed, 2)

    def test_same_answers_promote_even_without_a_new_signal_and_reset(self):
        c = self.c
        rid = fixtures.enter(c, fixtures.RESCALE, "discover", "z")
        self.assertEqual(prospective.score(c.state)["compared"], 0)
        p = c.proposal(198)
        self.assertEqual(runner.advance(c.db, c.state)["next"], "codex-dispatch")
        panel = reading.panel_for(c.db, c.state.active)
        self.assertTrue(all("parallel" in q["prediction"] for q in panel["questions"].values()))
        self.assertTrue(c.read_synthetic()["can_expand"])
        self.assertEqual(c.state.errors_since, 0)
        pilot = c.state.runs[p]
        self.assertEqual(prospective.score(c.state)["pilot_pairs"], 12)
        study.register(c.db, c.state, axis="algorithm", goal=pilot["goal"], parent=p,
                       code=pilot["candidate"]["code"])
        with patch.object(prospective, "settle", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                c.read_synthetic()
        c.state = study.State(c.db)
        self.assertEqual(c.state.schedule(), "judge-compare")
        d = runner.advance(c.db, c.state)["judge_decision"]
        self.assertEqual((d["pilot_pairs"], d["formal_pairs"], d["compared"]), (12, 30, 42))
        self.assertEqual((d["old_hits"], d["new_hits"]), (27, 27))
        self.assertEqual((d["outcome"], d["reason"]), ("promoted", "equal_agreement"))
        self.assertEqual(c.state.current["judge"]["basis"], rid)
        self.assertIsNone(c.state.match)
        self.assertEqual(c.state.summary(c.db)["ai_receipts"], 3 * 42 * 3)
        self.assertEqual(c.state.schedule(), "targeted-GT")
        another = fixtures.enter(c, fixtures.BENDS)
        self.assertNotEqual(another, rid)
        self.assertEqual(prospective.score(c.state)["ballots"], 0)
        self.assertEqual(runner.replay(c.db, study.State(c.db))["status"], "verified")

    def test_failed_pilot_counts_and_lower_agreement_keeps_old(self):
        c = self.c
        fixtures.enter(c, fixtures.BENDS)
        c.proposal(198)
        self.assertFalse(c.read_synthetic(0)["can_expand"])
        self.assertEqual(prospective.score(c.state)["old_hits"], 12)
        c.proposal(200)
        self.assertFalse(c.read_synthetic(0)["can_expand"])
        c.algorithm(202)
        d = c.state.comparisons[-1]
        self.assertEqual((d["pilot_pairs"], d["formal_pairs"]), (36, 30))
        self.assertEqual((d["outcome"], d["reason"]), ("rejected", "lower_agreement"))
        self.assertEqual(c.state.current["judge"]["basis"], "E0")
        self.assertIsNone(c.state.match)
        self.assertEqual(runner.replay(c.db, study.State(c.db))["status"], "verified")

    def test_no_decisive_formal_ballot_one_pilot_pair_is_enough(self):
        c = self.c
        rid = fixtures.enter(c, fixtures.BENDS)
        p = c.proposal(198)
        t = c.state.runs[p]
        key = t["cases"][0]
        self.assertTrue(c.read_synthetic(lambda k: 1 if k == key else "T")["can_expand"])
        study.register(c.db, c.state, axis="algorithm", goal=t["goal"], parent=p,
                       code=t["candidate"]["code"])
        d = c.read_synthetic(lambda _: "T")["judge_decision"]
        self.assertEqual((d["compared"], d["formal_pairs"], d["unclear"]), (1, 0, 41))
        self.assertEqual((d["old_rate"], d["new_rate"]), (0, 1))
        self.assertEqual(d["reason"], "higher_agreement")
        self.assertEqual(c.state.current["judge"]["basis"], rid)
        self.assertIsNone(c.state.match)
        self.assertEqual(runner.replay(c.db, study.State(c.db))["status"], "verified")

    def test_formal_rejected_before_reading_still_settles_from_pilot(self):
        c = self.c
        rid = fixtures.enter(c, fixtures.BENDS)
        p = c.proposal(198)
        t = c.state.runs[p]
        self.assertTrue(c.read_synthetic()["can_expand"])
        study.register(c.db, c.state, axis="algorithm", goal=t["goal"], parent=p,
                       code=t["candidate"]["code"])
        original = batch.one

        def adverse(source, item, generator):
            job = original(source, item, generator)
            job["proof"]["observation"]["length"] = 200000
            return job

        with patch.object(batch, "one", adverse):
            result = runner.advance(c.db, c.state)
        self.assertEqual(result["outcome"], "rejected")
        self.assertIsNone(result["wins"])
        self.assertEqual(result["judge_decision"]["pilot_pairs"], 12)
        self.assertEqual(result["judge_decision"]["formal_pairs"], 0)
        self.assertEqual(c.state.current["judge"]["basis"], rid)
        self.assertEqual(c.state.current["algorithm"]["basis"], "R0004")
        self.assertIsNone(c.state.match)


class MigrationTests(unittest.TestCase):
    def test_only_the_unsettled_cycle_is_replayed_and_the_original_is_intact(self):
        c = fixtures.lab(legacy=True)
        self.addCleanup(c.doCleanups)
        c.algorithm(194)
        c.algorithm(196)
        rid = fixtures.enter(c, fixtures.RESCALE, "discover", "z")
        p = c.proposal(198)
        t = c.state.runs[p]
        self.assertTrue(c.read_synthetic()["can_expand"])
        study.register(c.db, c.state, axis="algorithm", goal=t["goal"], parent=p,
                       code=t["candidate"]["code"])
        self.assertEqual(c.read_synthetic(lambda _: "T")["judge_decision"]["outcome"], "waiting")
        fixtures.keep(c)
        state = c.state
        previous = model.fingerprint(state.runs)
        current = study.environment()
        state.framework = "27c177b347585cd0d2bf0a4f540e874db755ec48596d0f209e73f771649d4174"
        state.env = dict(current, policy=state.policy, tool=state.framework)
        self.assertEqual(model.fingerprint(state.env), iteration.V3_CONTRACT)
        for delta in (dict(foundation="changed"), dict(prompt="changed"), dict(policy=state.policy)):
            with self.assertRaises(ValueError):
                state.rules_change(c.db.tip, dict(current, **delta))
        with patch.object(state, "paused", True), self.assertRaises(ValueError):
            state.rules_change(c.db.tip, current)
        with patch.object(state, "comparisons", state.comparisons * 2), self.assertRaises(ValueError):
            state.rules_change(c.db.tip, current)
        with patch.object(state, "schedule", return_value="human-calibration"):
            change = state.rules_change(c.db.tip, current)
        result = change["settlement"]
        self.assertTrue(result["retrospective"])
        self.assertEqual((result["compared"], result["pilot_pairs"], result["formal_pairs"]), (12, 12, 0))
        self.assertEqual(result["reason"], "equal_agreement")
        event = dict(op="paper_rules", data=change, prev=c.db.tip, artifacts={})
        with self.assertRaisesRegex(ValueError, "transition"):
            state.apply(dict(event, data=dict(change, settlement=dict(result, new_hits=999))))
        state.apply(event)
        self.assertEqual(model.fingerprint(state.runs), previous)
        self.assertIsNone(state.match)
        self.assertEqual(state.current["judge"]["basis"], rid)
        self.assertEqual(state.completed, 3)
        self.assertEqual(state.review_count, 2)
        self.assertEqual([d["outcome"] for d in state.comparisons], ["waiting", "promoted"])
        with self.assertRaises(ValueError):
            state.apply(event)


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.match = dict(proposal="R0003", mode="challenger", since=3)
        self.state = SimpleNamespace(match=self.match, policy=study.policy(), completed=6,
                                     comparison_due=lambda: True, runs={
            "R0003": dict(axis="judge", id="R0003", before=dict(judge=dict(basis="E0")),
                          screen={}, meta=dict(claim={}))})

    def add(self, rid, rows, scope="pilot", outcome="pilot", reasons=None, match=None):
        self.state.runs[rid] = dict(axis="algorithm", phase="closed", scope=scope, id=rid,
            meta=dict(parallel=match or self.match), outcome=outcome,
            votes=dict(kind="AI", reasons=reasons or [], shared_rows=rows))

    def row(self, images, target="B", old="A", new="B"):
        return dict(family="same", images=images, target=target, old=old, new=new,
                    old_delta=0, new_delta=0, effect=False)

    def test_older_cycle_does_not_score_or_suppress_present_images(self):
        self.add("old", [self.row("one"), self.row("two")], match=dict(self.match, proposal="R0001"))
        self.add("first", [self.row("one", old=None), self.row("two", "T")])
        self.add("second", [self.row("two"), self.row("one"), self.row("three", "A")], "full")
        d = prospective.verdict(self.state)
        self.assertEqual((d["ballots"], d["compared"], d["repeats"], d["unclear"]), (5, 3, 1, 1))
        self.assertEqual((d["pilot_pairs"], d["formal_pairs"]), (1, 2))
        self.assertEqual((d["old_hits"], d["new_hits"], d["abstentions"]), (1, 2, [1, 0]))
        self.assertEqual(d["reason"], "higher_agreement")

    def test_empty_is_not_a_tie_and_releases_slot(self):
        self.add("x", [self.row("one")], outcome="stopped")
        self.add("y", [self.row("two")], reasons=["reader_disagreement"])
        self.add("z", [self.row("tie", "T"), self.row("unknown", "U"), self.row("split", "split")])
        d = prospective.verdict(self.state)
        self.assertEqual((d["old_rate"], d["new_rate"]), (None, None))
        self.assertEqual((d["outcome"], d["reason"]), ("rejected", "no_valid_pairs"))
        self.state.comparisons = []
        study.State._compare(self.state, d)
        self.assertIsNone(self.state.match)
        self.assertEqual(len(self.state.comparisons), 1)

    def test_invalid_shadow_cannot_be_promoted(self):
        self.add("x", [self.row("one"), dict(error="invalid_alternate")])
        d = prospective.verdict(self.state)
        self.assertEqual((d["outcome"], d["reason"]), ("rejected", "invalid_alternate"))
