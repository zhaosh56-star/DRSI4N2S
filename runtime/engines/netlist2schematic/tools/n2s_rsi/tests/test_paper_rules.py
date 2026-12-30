"""Synthetic P90 protocol tests. No study path, real tickets, model or network."""
from collections import Counter
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from n2s_rsi import admission, gates, model
from n2s_rsi.paper import batch, comparison, iteration, judge, runner, study
from n2s_rsi.tests import test_paper_cycle as fixtures


def legacy():
    p = study.previous_policy()
    del p["paper_rules"]
    p["algorithm"] = model.source_policy()["algorithm"]
    return p


class PilotRotation(unittest.TestCase):
    def setUp(self):
        self.table = {"X%03d" % i: dict(devices=n) for i, n in
                      enumerate([8]*19 + [14]*12 + [17]*9, 1)}
        self.table.update({g + "010": dict(devices=8) for g in "RTU"})
        self.policy = study.policy()

    def test_first_panel_repeated_cycles_and_restart(self):
        history, visits = [], Counter()
        first = comparison.pilot_sample(self.table, legacy())
        for turn in range(10):
            cases = comparison.pilot_sample(self.table, self.policy, history=history)
            if turn == 0:
                self.assertEqual(cases, first)
            self.assertEqual(cases, comparison.pilot_sample(
                dict(reversed(self.table.items())), self.policy, history=deepcopy(history)))
            self.assertEqual(len(set(cases)), 12)
            self.assertTrue(all(k.startswith("X") for k in cases))
            self.assertEqual({self.table[k]["devices"] for k in cases}, {8, 14, 17})
            for key in cases:
                self.assertEqual(visits[key], min(visits[k] for k in self.table if k.startswith("X")))
                visits[key] += 1
            history.append(dict(axis="algorithm", scope="pilot", done=cases))
            self.assertEqual(len(visits), min(40, 12 * (turn + 1)))
            # Legacy pilot may have uneven bands. The rotation should catch up.
            if turn:
                for n, total in ((8, 19), (14, 12), (17, 9)):
                    used = sum(v for k, v in visits.items() if self.table[k]["devices"] == n)
                    self.assertLessEqual(abs(used - sum(visits.values()) * total / 40), 1)
        self.assertEqual(set(visits.values()), {3})
        self.assertEqual(first, comparison.pilot_sample(self.table, legacy(), history=history))

    def test_only_attempted_pilot_cases_affect_rotation(self):
        first = comparison.pilot_sample(self.table, self.policy)
        skipped = first[:6]
        partial = dict(axis="algorithm", scope="pilot", cases=first, done=skipped)
        result = comparison.pilot_sample(self.table, self.policy, history=[partial])
        self.assertTrue(set(skipped).isdisjoint(result))
        self.assertEqual(result, comparison.pilot_sample(self.table, self.policy, history=[
            partial, dict(axis="algorithm", scope="full", done=["R010"]),
            dict(axis="judge", scope="pilot", done=["X008"])]))
        with self.assertRaises(ValueError):
            comparison.pilot_sample(self.table, self.policy, [])


class JudgePanel(unittest.TestCase):
    def test_ambiguous_or_future_pairs_never_displace_last_decisive_pair(self):
        runs = {}
        for i, target in enumerate(["B", "A", "T", "split", "U", "B", "A"], 1):
            k = "R%04d" % i
            runs[k] = dict(axis="algorithm", id=k, votes=dict(kind="AI", reasons=[]),
                           phase="closed", target=target)
        trial = runs["R0006"]
        trial.update(axis="judge", policy=study.policy())
        state = SimpleNamespace(runs=runs, human={})
        def read(path):
            rid = path.split("/")[0]
            return [dict(id="R001", target=runs[rid]["target"])]
        with patch.object(judge.reading, "panel_for", return_value={"questions": {"R001": {}}}), \
                patch.object(comparison, "predict", side_effect=lambda *_: dict(family="one")):
            p = judge.panels(SimpleNamespace(read=read), state, trial)
        self.assertEqual(p["field"], [dict(family="one", target="A")])
        self.assertEqual(len([k for k in p if k.startswith("seen-")]), 5)
        self.assertNotIn("seen-R0007", p)

    def test_first_perfect_later_missed_preferences_can_reach_independent_check(self):
        c = fixtures.ColdProtocol()
        c.setUp()
        self.addCleanup(c.doCleanups)

        def improve(source, item, generator, *, replay=None):
            job = fixtures._job(source, item, generator)
            k = int(generator.split("return [(")[1].split(" ")[0])
            hard = source.startswith(b"U") or source in (b"R001", b"R002", b"R003")
            if k > 192:
                length = 180 + (k-194 if hard else 194-k)
                job["proof"]["observation"]["length"] = length * 300
            if replay is not None:
                self.assertEqual(replay, job["proof"])
            return job

        with patch.object(batch, "one", improve):
            c.algorithm(194)
            self.assertEqual([t["votes"]["miss"] for t in c.state.runs.values()], [0, 0])
            c.algorithm(196)
            c.algorithm(198)
            self.assertEqual(c.state.schedule(), "targeted-GT")
            rid = c.review("def cost(drawing):\n    return drawing['bends']\n")
            proposal = c.state.runs[rid]
            old = judge.screen(c.db, c.state, dict(proposal, policy=legacy()))
            self.assertEqual(old["net_gain"], 0)
            self.assertIn("development_gain_too_small", old["reasons"])
            self.assertEqual(runner.advance(c.db, c.state)["next"], "independent-validation")
            screen = proposal["screen"]
            self.assertEqual(screen["primary_families"], 30 + 36)
            self.assertEqual(screen["net_gain"], 6)
            self.assertEqual(screen["panels"]["seen-R0002"]["net_gain"], 0)
            self.assertFalse(c.state.consumed)
            self.assertEqual(c.state.current["judge"]["basis"], "E0")
            self.assertEqual(c.read_synthetic()["outcome"], "promoted")
            self.assertEqual(len(c.state.spent), 48)
            self.assertEqual(runner.replay(c.db, study.State(c.db))["experiments"], 7)


class ReachAndUpgrade(unittest.TestCase):
    def test_exact_fraction_and_existing_regression_limits(self):
        c = fixtures.ColdProtocol()
        c.setUp()
        self.addCleanup(c.doCleanups)
        rows, times = [], []
        policy = study.policy()
        self.assertEqual(iteration.minimum(policy, 30), 3)
        self.assertEqual(iteration.minimum(policy, 31), 4)
        self.assertEqual(iteration.minimum(legacy(), 30), 12)
        for k in sorted(x for x in c.table if x.startswith("R")):
            base = c.db.read("G0/" + k)
            code = c.state.current["algorithm"]["code"].replace("192", "194")
            job = comparison.evaluate(k, c.table[k], base, fixtures._job(k.encode(), c.table[k], code),
                                      c.state.current["judge"])
            rows.append(job["row"])
            times.append(job["time"])
        def check(p, n, slowdown=1):
            records = deepcopy(rows)
            for item in records[n:]:
                item.update(same=True)
                item["comparison"]["decision"] = None
            timing = [dict(t, B=dict(t["B"], seconds=slowdown)) for t in times]
            result = gates.algorithm_screen(records, timing, p, {r["id"]: "R" for r in records})
            admission.screen(result, records, dict(scope="full", meta={}), p)
            return result["reasons"]

        self.assertIn("too_few_changed_families", check(policy, 2))
        self.assertEqual(check(policy, 3), [])
        self.assertIn("too_few_changed_families", check(legacy(), 11))
        self.assertIn("runtime_regression", check(policy, 3, 1.21))
        rows[3]["comparison"]["decision"] = "A"
        self.assertIn("too_many_adverse_families", check(policy, 4))

    def test_migration_requires_a_known_idle_predecessor(self):
        with study.neutral():
            current = dict(study.environment(), policy=study.previous_policy(),
                           tool="9a34e36b64b76573233287682b9554cbad85ba1d77b43470501ae4e9091bb5d6")
        old = dict(current, policy=legacy(), tool="f7a2e7e23e87c3a47aa87e5708fc6a8abca581a1dfb53e1e5b1a774db6d6af0e")
        state = SimpleNamespace(env=old, framework=old["tool"], policy=old["policy"], rules_after=None,
                                current=study.initial(), completed=1, active=None, paused=False, gt_plan=None,
                                schedule=lambda:"algorithm-pilot", runs={"R0002": dict(scope="full")})
        transition = iteration.transition(state, "tip", current)
        self.assertEqual(transition["after"], 1)
        for diff in [dict(prompt="changed"), dict(policy=legacy()), dict(foundation="changed")]:
            with self.assertRaises(ValueError):
                iteration.transition(state, "tip", dict(current, **diff))
        with patch.object(state, "active", {"id": "R0003"}), self.assertRaises(ValueError):
            iteration.transition(state, "tip", current)
        with self.assertRaises(ValueError):
            study.State.apply(state, dict(op="paper_rules", prev="different", data=transition, artifacts={}))
        event = dict(op="paper_rules", prev="tip", data=transition, artifacts={})
        study.State.apply(state, event)
        self.assertEqual(state.env, current)
        self.assertEqual(old["policy"], legacy())
        with self.assertRaises(ValueError):
            study.State.apply(state, event)
