"""Forward judge integration. Only synthetic images, receipts, circuits and temporary ledgers."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from n2s_rsi import calibration, gt_review, model
from n2s_rsi.paper import batch, iteration, judge, prospective, reference, runner, study
from n2s_rsi.tests import test_paper_cycle as fixtures


BENDS = """def cost(drawing):
    return drawing['bends']
"""
FEATURE = """def cost(drawing):
    # @metric z lower - | Squared | test
    z = drawing['bends'] * drawing['bends']
    base = (drawing['length'] / 150 + drawing['crossings'] + drawing['bends']) / max(1,drawing['connections'])
    return base + z / 1000
"""
RESCALE = FEATURE.replace("return base + z / 1000", "return base * 2 + z * 0")


def lab(*, legacy=False):
    c = fixtures.ColdProtocol()
    c.shared = True
    if legacy:
        with patch.object(study, "policy", return_value=iteration.forward(study.previous_policy())):
            c.setUp()
    else:
        c.setUp()
    return c


def observations(c, choice="keep", metric=""):
    _, mistakes = gt_review.conflicts(c.state)
    case = next(iter(mistakes), "R005")
    info = reference.present(c.db, c.state, [case], "synthetic question for next research")
    assert info["exploration"] == info["targeted"] == 4
    t = gt_review.template(c.state.gt_plan)
    for k in t["observations"]:
        t["observations"][k] = "example " + k
    for k in t["options"]:
        t["options"][k] = "evidence on " + k
    return dict(t, pattern="test pattern", gap="fixture gap", change="try this source",
                counterexample="possible exception", support=list(t["observations"])[:2],
                metric=metric, choice=choice)


def enter(c, code, choice="correct", metric=""):
    note = observations(c, choice, metric)
    rid = study.register(c.db, c.state, axis="judge", code=code, notes=note, goal="test the predictions")
    n = c.state.summary(c.db)["ai_receipts"]
    outcome = runner.advance(c.db, c.state)
    assert outcome["outcome"] == "observing"
    assert c.state.summary(c.db)["ai_receipts"] == n
    c.state = study.State(c.db)
    return rid


def keep(c):
    notes = observations(c)
    result = prospective.keep(c.db, c.state, notes)
    c.state = study.State(c.db)
    assert c.state.schedule() == result["next"]


class SharedCycle(unittest.TestCase):
    """Reproduce v3 events, including waiting and provisional adoption."""

    def setUp(self):
        self.c = c = lab(legacy=True)
        self.addCleanup(c.doCleanups)
        self.assertEqual(c.state.summary(c.db)["judge_cycle"]["minimum"], 3)
        c.algorithm(194)
        c.algorithm(196)
        self.assertEqual(c.state.schedule(), "targeted-GT")
        self.assertEqual(c.state.completed, 2)  # early, 6 mistakes

    def test_early_review_challenger_wins_then_regular_review_and_manual_rollback(self):
        c = self.c
        with patch.object(judge, "pool", side_effect=AssertionError("no extra batch")):
            rid = enter(c, BENDS)
            self.assertEqual(c.state.current["judge"]["basis"], "E0")
            self.assertEqual(c.state.review_clock()["next_round"], 3)
            self.assertEqual(prospective.score(c.state)["compared"], 0)
            self.assertEqual(c.state.runs[rid]["screen"]["recent"]["n"], 54)
            with self.assertRaises(ValueError):
                runner.advance(c.db, c.state, reserve=c.tmp)
            with self.assertRaises(ValueError):
                study.register(c.db, c.state, axis="judge", goal="no second challenger",
                               code=BENDS, notes={})
            c.algorithm(198)
        self.assertEqual(c.state.current["judge"]["basis"], rid)
        self.assertEqual(c.state.schedule(), "targeted-GT")
        result = c.state.comparisons[0]
        self.assertEqual((result["old_hits"], result["new_hits"], result["compared"]), (27, 30, 30))
        self.assertEqual(result["outcome"], "promoted")
        self.assertEqual(c.state.consumed, set())
        self.assertEqual(c.state.summary(c.db)["ai_receipts"], 3 * 42 * 3)
        self.assertFalse(c.state.match)
        self.assertEqual(c.state.runs["R0007"]["before"]["judge"]["basis"], "E0")
        self.assertEqual(c.state.runs["R0007"]["votes"]["miss"], 3)
        keep(c)
        self.assertEqual(c.state.review_count, 2)
        self.assertEqual(c.state.current["algorithm"]["basis"], "R0007")
        self.assertTrue(reference.memory(c.db, c.state)["reviews"][-1]["kept"])
        self.assertEqual(runner.replay(c.db, c.state)["status"], "verified")
        c.state.rollback(c.db, "undo just the judge")
        replayed = study.State(c.db)
        self.assertEqual(replayed.current["algorithm"]["basis"], "R0007")
        self.assertEqual(replayed.current["judge"]["basis"], "E0")

    def test_trial_loss_restores_only_judge_with_newer_generators_in_place(self):
        c = self.c
        rid = enter(c, FEATURE, "discover", "z")
        def change(source, item, generator, *, replay=None):
            job = fixtures._job(source, item, generator)
            k = int(generator.split("return [(")[1].split(" ")[0])
            if k > 198 and source == b"R001":
                q = (k-198)//2
                job["proof"]["observation"].update(length=59400-15600*q, bends=52+100*q)
            if replay is not None:
                self.assertEqual(replay, job["proof"])
            return job
        with patch.object(batch, "one", change):
            c.algorithm(198)
            self.assertEqual(c.state.current["judge"]["basis"], rid)
            keep(c)
            c.algorithm(200)
            c.algorithm(202)
            self.assertEqual(c.state.comparisons[-1]["outcome"], "rollback")
            self.assertEqual(c.state.comparisons[-1]["reason"], "lower_agreement")
            self.assertEqual(c.state.current["judge"]["basis"], "E0")
            self.assertEqual(c.state.current["algorithm"]["basis"], "R0011")
            self.assertNotIn(rid, c.state.stack)
            self.assertEqual(runner.replay(c.db, study.State(c.db))["status"], "verified")
            keep(c)
            c.state.rollback(c.db, "undo last layout")
            self.assertEqual(c.state.current["judge"]["basis"], "E0")
            self.assertEqual(c.state.current["algorithm"]["basis"], "R0009")

    def test_insufficient_pairs_require_observation_only_and_wait_for_fresh_evidence(self):
        c = self.c
        rid = enter(c, BENDS)
        p = c.proposal(198)
        self.assertTrue(c.read_synthetic()["can_expand"])
        t = c.state.runs[p]
        study.register(c.db, c.state, axis="algorithm", goal=t["goal"],
                       parent=p, code=t["candidate"]["code"])
        result = c.read_synthetic(lambda k: 1 if k == "R030" else "T")
        self.assertEqual(result["judge_decision"]["outcome"], "waiting")
        self.assertEqual(result["judge_decision"]["compared"], 1)
        self.assertEqual(c.state.match["proposal"], rid)
        keep(c)
        self.assertEqual(c.state.review_clock()["next_round"], 6)
        c.algorithm(200)
        c.algorithm(202)
        self.assertEqual(c.state.comparisons[-1]["outcome"], "promoted")
        self.assertEqual(c.state.comparisons[-1]["compared"], 30)
        self.assertEqual(c.state.current["judge"]["basis"], rid)
        self.assertEqual(len([t for t in c.state.runs.values() if t["axis"]=="judge"]), 1)

    def test_broken_candidate_cannot_block_or_change_algorithm_review(self):
        c = self.c
        enter(c, "def cost(drawing):\n    return 1 / (drawing['bends'] - 52)\n")
        c.algorithm(198)
        self.assertEqual(c.state.comparisons[-1]["reason"], "invalid_alternate")
        self.assertEqual(c.state.comparisons[-1]["outcome"], "rejected")
        self.assertEqual(c.state.current["judge"]["basis"], "E0")
        self.assertEqual(c.state.current["algorithm"]["basis"], "R0007")
        self.assertEqual(runner.replay(c.db, study.State(c.db))["status"], "verified")

    def test_measured_tie_trial_then_retain_without_claiming_win(self):
        c = self.c
        rid = enter(c, FEATURE, "discover", "z")
        c.algorithm(198)
        self.assertEqual(c.state.comparisons[-1]["outcome"], "trial")
        self.assertEqual(c.state.current["judge"]["basis"], rid)
        self.assertEqual(c.state.match["mode"], "trial")
        self.assertEqual(prospective.score(c.state)["compared"], 0)
        notes = observations(c)
        self.assertEqual(c.state.schedule(), "judge-notes")
        with self.assertRaises(ValueError):
            study.register(c.db, c.state, axis="judge", code=BENDS, notes=notes, goal="must not open")
        prospective.keep(c.db, c.state, notes)
        c.algorithm(200)
        self.assertEqual(prospective.score(c.state)["compared"], 30)
        c.algorithm(202)
        result = c.state.comparisons[-1]
        self.assertEqual((result["outcome"], result["at"], result["mode"]), ("retained", 5, "trial"))
        self.assertEqual((result["compared"], result["superseded"]), (30, 30))
        self.assertIsNone(c.state.match)
        keep(c)
        c.algorithm(204)
        self.assertEqual(c.state.schedule(), "targeted-GT")
        keep(c)
        self.assertEqual(c.state.schedule(), "human-calibration")
        self.assertEqual(c.state.completed, 6)
        self.assertEqual(c.state.review_count, 4)
        self.assertEqual(c.state.current["judge"]["basis"], rid)
        self.assertEqual(c.state.summary(c.db)["ai_receipts"], 6 * 42 * 3)
        self.assertEqual(len(calibration.build(c.db, c.state, 1)["entries"]), 8)
        self.assertEqual(runner.replay(c.db, c.state)["status"], "verified")

    def test_invalid_trial_stops_before_voting_and_rolls_back_without_counting(self):
        c = self.c
        rid = enter(c, FEATURE.rstrip() + " + 0 / (drawing['bends'] - 50)\n", "discover", "z")
        c.algorithm(198)
        self.assertEqual(c.state.current["judge"]["basis"], rid)
        keep(c)
        before = c.state.summary(c.db)
        c.proposal(200)
        answer = runner.advance(c.db, c.state)
        self.assertEqual(answer["outcome"], "stopped")
        self.assertEqual(answer["judge_rollback"]["failed"], rid)
        c.state = study.State(c.db)
        self.assertEqual(c.state.completed, 3)
        self.assertFalse(c.state.match)
        self.assertEqual(c.state.current["judge"]["basis"], "E0")
        self.assertEqual(c.state.current["algorithm"]["basis"], "R0007")
        self.assertEqual(c.state.summary(c.db)["ai_receipts"], before["ai_receipts"])
        self.assertEqual(runner.replay(c.db, c.state)["status"], "verified")
        c.algorithm(200)
        self.assertEqual(c.state.completed, 4)

    def test_none_and_novelty_constraints_and_invalid_choice(self):
        c = self.c
        note = observations(c, "discover", "z")
        for delta in ({"choice": "unknown"}, {"counterexample": ""}, {"options": {}},
                      {"support": ["R001"]}, {"support": ["X001","X001"]},
                      {"metric": "wrong name"}, {"support": []}):
            with self.assertRaises(ValueError):
                gt_review.validate(c.state.gt_plan, dict(note, **delta))
        with self.assertRaises(ValueError):
            prospective.hypothesis(note, BENDS)
        with self.assertRaises(ValueError):
            study.register(c.db, c.state, axis="judge", notes=note, code=FEATURE, goal="no judge pilot",
                           pilot_judge=True)
        with self.assertRaises(ValueError):
            prospective.keep(c.db, c.state, note)
        prospective.keep(c.db, c.state, dict(note, metric="", choice="keep"))
        self.assertEqual(c.state.current["judge"]["basis"], "E0")
        self.assertEqual(c.state.schedule(), "algorithm-pilot")
        self.assertEqual(c.state.review_clock()["next_round"], 3)
        self.assertFalse(c.state.comparisons)

    def test_idempotent_after_crash_before_compare_and_no_free_pass_for_rescale(self):
        c = self.c
        enter(c, RESCALE, "discover", "z")
        with patch.object(prospective, "settle", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                c.algorithm(198)
        c.state = study.State(c.db)
        self.assertEqual(c.state.schedule(), "judge-compare")
        with self.assertRaises(ValueError):
            reference.present(c.db, c.state, ["R001"], "too early before scoring")
        count = len(c.db.events)
        verdict = runner.advance(c.db, c.state)["judge_decision"]
        self.assertEqual((verdict["outcome"], verdict["reason"]), ("rejected", "no_new_evidence"))
        self.assertEqual(verdict["effects"], 0)
        self.assertEqual(c.state.current["judge"]["basis"], "E0")
        runner.advance(c.db, c.state)
        self.assertEqual(len(c.db.events), count + 1)
        self.assertEqual(c.state.schedule(), "targeted-GT")
        c.db.events[-1]["data"]["new_hits"] += 1
        with self.assertRaisesRegex(ValueError, "does not match"):
            study.State(c.db)


class NoConflicts(unittest.TestCase):
    def test_regular_gt_review_even_after_perfect_agreement(self):
        c = lab()
        self.addCleanup(c.doCleanups)
        def good(source,item,generator,*,replay=None):
            job = fixtures._job(source,item,generator)
            k = int(generator.split("return [(")[1].split(" ")[0])
            job["proof"]["observation"]["length"] = (350-k)*300
            return job
        with patch.object(batch, "one", good):
            c.algorithm(194)
            c.algorithm(196)
            c.algorithm(198)
            self.assertEqual(c.state.errors_since, 0)
            self.assertEqual(c.state.schedule(), "targeted-GT")
            self.assertEqual(gt_review.conflicts(c.state), ("coverage", {}))
            rid = enter(c, BENDS, "simplify")
            self.assertEqual(c.state.match["proposal"], rid)
            self.assertEqual(c.state.review_clock()["next_round"], 6)


class Rules(unittest.TestCase):
    def test_gc_deduplication_and_ties(self):
        match = dict(proposal="R0030", mode="challenger", since=2)
        trial = dict(id="R0030", before=dict(judge=dict(basis="E0")), axis="judge")
        state = SimpleNamespace(match=match, earlier_images={"very old"},
                                runs={trial["id"]: trial}, policy=iteration.forward(study.previous_policy()))
        def row(fam, target, images, new=None, old="B"):
            return dict(family=fam, images=images, target=target, old=old, new=new,
                        old_delta=1, new_delta=0, effect=False)
        def append(key, data, tag=match):
            state.runs[key] = dict(id=key, scope="full", axis="algorithm", phase="closed",
                                   meta=dict(parallel=tag), outcome="inconclusive",
                                   votes=dict(kind="AI", reasons=[], shared_rows=data))
        append("a", [row("1","A","old")], None)
        append("b", [row("1","B","old"),row("2","B","b"),row("3","A","c"),row("4","B","very old")])
        append("c", [row("2","T","d"),row("3","B","e"),row("1","split","f"),row("4","U","g")])
        r = prospective.score(state)
        self.assertEqual((r["compared"],r["repeats"],r["unclear"],r["superseded"]), (2,2,3,1))
        self.assertEqual((r["old_hits"], r["new_hits"], r["new_rate"]), (2,0,0))
        self.assertEqual(prospective.decide(r, {}, {})[0], "waiting")
        append("d", [row("4","B","h","B")])
        self.assertEqual(prospective.decide(prospective.score(state), {}, {})[0], "rejected")
        self.assertEqual(prospective.decide(dict(prospective.score(state), mode="trial"), {}, {})[0], "rollback")

    def test_reversed_drawings_are_one_exposure(self):
        p = {"pictures": [fixtures.solver.encoded(q) for q in (b"hello", b"world")]}
        r = {"pictures": [fixtures.solver.encoded(q) for q in (b'world<title id="schematic-title">Ti</title>', b"hello")]}
        self.assertEqual(prospective.pair_id(p), prospective.pair_id(r))

    def test_tie_limits(self):
        history = dict(history=dict(old=10,new=10,lost=0), human=dict(lost=0), size=[100,98])
        row = dict(mode="challenger", minimum=3, compared=15, old_hits=10, new_hits=10, broken=0,
                   effects=0, changed_scale=False, invalid=0)
        simple = dict(choice="simplify", metric="")
        self.assertEqual(prospective.decide(row, history, simple), ("trial", "simpler_formula"))
        for hist in [dict(history, size=[41,41]), dict(history, human=dict(lost=1)),
                     dict(history, history=dict(old=10,new=9,lost=1))]:
            self.assertEqual(prospective.decide(row, hist, simple)[0], "rejected")
        metrics = dict(choice="discover", metric="z", support=["X001","X006"])
        natural = dict(row, effects=1, changed_scale=True)
        for r in [row, dict(natural, broken=1), dict(natural, effects=0), dict(natural, changed_scale=False)]:
            self.assertEqual(prospective.decide(r, history, metrics)[0], "rejected")
        self.assertEqual(prospective.decide(natural, history, dict(metrics,support=["X001"]))[0], "rejected")
        self.assertEqual(prospective.decide(natural, history, metrics)[0], "trial")
        self.assertEqual(prospective.decide(dict(natural, new_hits=11),history,metrics)[0], "promoted")
        self.assertEqual(prospective.decide(dict(natural, invalid=1),history,metrics)[0], "rejected")
        a,b = dict(length=330,bends=3,connections=1,crossings=1),dict(length=900,bends=5,connections=1,crossings=1)
        self.assertTrue(prospective._measure(FEATURE, "z", "-", a,b))
        self.assertFalse(prospective._measure(FEATURE, "z", "unknown", a,b))
        self.assertFalse(prospective._measure(RESCALE, "z", "-", a,b))

    def test_upgrade_only_on_v2(self):
        with study.neutral():
            current = dict(study.environment(), policy=iteration.forward(study.previous_policy()))
        old = dict(current, policy=study.previous_policy(), tool="9a34e36b64b76573233287682b9554cbad85ba1d77b43470501ae4e9091bb5d6")
        self.assertEqual(model.fingerprint(old), iteration.V2_CONTRACT)
        s = SimpleNamespace(env=old, framework=old["tool"], policy=old["policy"], rules_after=1,
                            current=study.initial(), completed=1, active=None, paused=False,
                            gt_plan=None, schedule=lambda:"algorithm-pilot", runs={"R0002": dict(scope="full")})
        change = iteration.upgrade(s, "prev", current)
        self.assertEqual(change["after"], 1)
        for key in ("prompt","register","foundation"):
            with self.assertRaises(ValueError):
                iteration.upgrade(s, "prev",dict(current,**{key:"changed"}))
        event = dict(op="paper_rules", data=change, prev="prev", artifacts={})
        study.State.apply(s,event)
        self.assertEqual(s.env, current)
        with self.assertRaises(ValueError):
            study.State.apply(s,event)
