"""No corpus, API, real reviews, or live study folder needed."""
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from n2s_judge.evidence import digest, packed
from n2s_rsi import codex_packets, model, solver
from n2s_rsi.paper import comparison, engine, panel, program, reference, study

SOURCE = b"""
.subckt dut VDD VSS Vin Vout
.model NMOS nmos level=54
M1 Vout Vin VSS VSS NMOS
R1 VDD Vout 10k
C1 Vout VSS 1p
.ends dut
"""


class Seeds(unittest.TestCase):
    def setUp(self):
        self.g = panel.seed()["generator"]
        self.e = panel.seed()["judge"]

    def test_position_depends_only_on_count_and_input_order(self):
        self.assertEqual(program.evaluate(self.g, "place", [{}, {}, {}, {}, {}]),
                         [[0, 0, 0], [192, 0, 0], [384, 0, 0], [0, 192, 0], [192, 192, 0]])
        self.assertEqual(program.evaluate(self.g, "place", [{"name": 0}, {"foo": "bar"}]),
                         [[0, 0, 0], [192, 0, 0]])

    def test_cost_is_plain_and_has_no_minimum_margin(self):
        observed = dict(length=600, crossings=3, bends=1, connections=2)
        self.assertEqual(program.evaluate(self.e, "cost", observed), 4)
        self.assertEqual(program.evaluate(self.e, "cost", dict(observed, connections=0)), 8)
        b = dict(observed, length=599.99)
        self.assertEqual(comparison.compare(self.e, observed, b)["decision"], "B")
        self.assertEqual(comparison.compare(self.e, b, observed)["decision"], "A")
        self.assertIsNone(comparison.compare(self.e, b, b)["decision"])

    def test_restricted_source(self):
        for expr in ('open("label")', 'drawing.get("keys")', '1/0', 'sum(range(50000))',
                     'drawing["family"]', 'sum([sum(range(4090)) for i in range(4000)])'):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                program.evaluate("def cost(drawing):\n    return " + expr, "cost", {})

    def test_new_expression_can_use_unnamed_pins(self):
        rule = """def cost(drawing):
    parts = drawing["parts"]
    y = [p["pins"][0]["y"] for p in parts]
    return max(y) - min(y)"""
        self.assertEqual(program.evaluate(rule, "cost", dict(parts=[
            {"pins": [{"y": 6}]}, {"pins": [{"y": -4}]}
        ])), 10)

    def test_original_wiring_evidence_and_no_production_flags(self):
        key = engine.FLAGS + "DEFAULTS"
        with patch.dict(os.environ, {key: "kept"}):
            job = engine.solve(SOURCE, "dut", self.g)
            self.assertEqual(os.environ[key], "kept")
        self.assertTrue(job["proof"]["valid"])
        self.assertEqual(len(job["poses"]), 3)
        self.assertEqual(job["sha"], digest(solver.decoded(job["image"])))
        self.assertNotIn("id", job["observation"])
        self.assertEqual(job, engine.solve(SOURCE, "dut", self.g, replay=job))
        for prop, bad in (("routes", []), ("image", ""), ("poses", []), ("source", "other")):
            with self.subTest(prop=prop), self.assertRaises((ValueError, RuntimeError)):
                engine.solve(SOURCE, "dut", self.g, replay=dict(job, **{prop: bad}))

    def test_unsafe_positions(self):
        for expr in ("[]", "[[0,0,0] for i in parts]", "[[1,2,0] for i in parts]",
                     "[[0, 192*i, 100] for i in range(len(parts))]"):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                engine.solve(SOURCE, "dut", "def place(parts):\n    return " + expr)

    def test_no_reference_from_regression_or_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for key in ("R006", "T012", "U0001"):
                with self.assertRaises(ValueError):
                    panel.get(home, {key: {}}, key, image=True)
            with self.assertRaises(ValueError):
                panel.get(home, {"T020": {}}, "T020")
            (home / "register.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                panel.load(home)

    def test_register_enforces_inclusive_twenty_device_limit(self):
        table = {key: dict(family=key, devices=20) for group, n in panel.SET.items()
                 for key in (f"{group}{i+1:03}" for i in range(n))}
        with tempfile.TemporaryDirectory() as tmp:
            for group, count in (("X", 20), ("X", 21), ("R", 21)):
                with self.subTest(group=group, count=count):
                    key = group + "001"
                    table[key]["devices"] = count
                    raw = packed(dict(schema="paper90.v3", max_devices=20, public=table))
                    (Path(tmp) / "register.json").write_bytes(raw)
                    with patch.object(panel, "REGISTER", digest(raw)):
                        if count == 20:
                            self.assertEqual(panel.load(Path(tmp)), table)
                        else:
                            with self.assertRaisesRegex(ValueError, key):
                                panel.load(Path(tmp))
                    table[key]["devices"] = 20

    def test_owner_recounts_even_the_sealed_netlists(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "owner" / "sealed" / "T001.cir"
            path.parent.mkdir(parents=True)
            entry = dict(cell="dut", devices=20)
            rows = {"T001": entry}
            devices = "".join(f"R{i} n{i} GND 1k\n" for i in range(20))
            path.write_text(".subckt dut GND\n" + devices + ".ends dut\n", "utf8")
            panel._verify_sizes(folder, rows)
            path.write_text(".subckt dut GND\n" + devices + "I1 n0 GND 1m\n.ends dut\n", "utf8")
            with self.assertRaisesRegex(ValueError, "parsed device count differs"):
                panel._verify_sizes(folder, rows)
            entry["devices"] = 21
            with self.assertRaisesRegex(ValueError, "5 to 20 devices"):
                panel._verify_sizes(folder, rows)

    def test_neutral_prompt_is_confined_to_cold_study(self):
        regular = codex_packets.request_id()
        with study.neutral():
            self.assertNotEqual(regular, codex_packets.request_id())
            self.assertIn("Compare two drawings", codex_packets.instructions(5))
            self.assertEqual(codex_packets.profile()["reasoning_effort"], "xhigh")
            self.assertEqual(codex_packets.profile()["fork_turns"], "none")
            for term in ("symmetry", "left-to-right", "alignment", "reference answer"):
                self.assertNotIn(term, codex_packets.instructions(5))
        self.assertEqual(regular, codex_packets.request_id())

    def test_only_paper_reach_threshold_changes(self):
        before, after = model.source_policy(), study.previous_policy()
        for k in ("judge", "visual", "limits", "version"):
            self.assertEqual(before[k], after[k])
        self.assertEqual(after["algorithm"], dict(before["algorithm"],
                                                 min_families=1, min_changed_fraction=0.10))
        self.assertEqual(before["algorithm"]["min_families"], 12)
        self.assertEqual(after["paper_rules"], "p90-rules-v2")
        self.assertNotEqual(before["observer"], after["observer"])
        self.assertEqual(after["judge"]["protocol"], "paired-4.0")
        current = study.policy()
        self.assertEqual(current["paper_rules"], "p90-rules-v4")
        self.assertEqual(current["judge"]["protocol"], "p90-shared-v2")
        self.assertEqual(current["judge"]["minimum_pairs"], 1)
        self.assertNotIn("minimum_families", current["judge"])
        self.assertEqual(current["judge"]["due_after_errors"], 5)
        self.assertEqual(current["judge"]["due_after_rounds"], 3)
        for k in ("algorithm", "visual", "version", "limits", "observer", "baseline"):
            self.assertEqual(after[k], current[k])

    def test_pilot_selection_cannot_open_formal_or_independent_data(self):
        table = {"X%03d" % k: dict(devices=k, family=str(k)) for k in range(1, 41)}
        table.update(R001=dict(devices=5, family="R"))
        policy = study.policy()
        default = comparison.pilot_sample(table, policy)
        self.assertEqual(len(default), 12)
        self.assertEqual(default, comparison.pilot_sample(dict(reversed(table.items())), policy))
        self.assertEqual(comparison.pilot_sample(table, policy, ["X039", "X003"]), ["X003", "X039"])
        for cases in (["R001"], ["X002", "X002"], ["U0001"], ["T002"]):
            with self.assertRaises(ValueError):
                comparison.pilot_sample(table, policy, cases)

    def test_retrieval_by_topology_without_direct_leak(self):
        example = [{"nmos": 1}, {}, {"nmos.D-nmos.S": 1}, {}]
        rows = {k: dict(topology=deepcopy(example), family=k, gt=digest(k.encode()))
                for k in ("X001", "X002", "X003", "X004", "X005", "R001", "R002")}
        for ids in (["R001"], ["X001"], ["R001", "R002"], ["R001", "X003"]):
            found = reference.retrieve(rows, ids)
            self.assertEqual(len(found), 4)
            self.assertTrue(all(f["name"].startswith("X") for f in found))
            self.assertEqual([f["name"] for f in found if f["kind"] == "original"],
                             [k for k in ids if k.startswith("X")])

    def test_fixed_gt_quotas_unseen_first_then_oldest_and_no_holdout(self):
        rows = {k: dict(family=k, gt=digest(k.encode()),
                        topology=[{"R": 1}, {}, {"R-C": 1}, {}])
                for k in [*(f"X{i:03}" for i in range(1, 41)), "R001", "R002", "T001", "U001"]}
        for k in ("R001", "R002", "T001", "U001"):
            del rows[k]["gt"]
        for k in ("T001", "U001"):
            with self.assertRaises(ValueError):
                reference.select(rows, [k])
        history, seen = [], set()
        for i in range(6):
            refs = reference.select(rows, ["R001", "R002"], history)
            alternate = reference.select(dict(reversed(rows.items())), ["R001", "R002"], history)
            self.assertEqual(alternate, refs)
            self.assertEqual([r["kind"] for r in refs], ["similar"]*4 + ["explore"]*4)
            self.assertEqual({r["case"] for r in refs[:4]}, {"R001", "R002"})
            names = {r["name"] for r in refs}
            self.assertEqual(len(names), 8)
            self.assertTrue(all(k.startswith("X") for k in names))
            if i < 5:
                self.assertTrue(names.isdisjoint(seen))
            else:
                self.assertEqual(len(seen), 40)
                self.assertEqual(refs, history[0]["references"])
            history.append(dict(references=refs))
            seen.update(names)
        refs = reference.select(rows, ["X002", "R001"], history)
        self.assertEqual(refs[0]["name"], "X002")
        self.assertEqual(refs[0]["kind"], "original")
        self.assertEqual(len(refs), 8)

    def test_shared_type_is_not_a_reference_and_does_not_consume_discovery(self):
        table = {k: dict(family=k, gt=digest(k.encode()), topology=[{"R": 2}, {}, {"R-R": 1}, {}])
                 for k in ("R001", "X001", "X002", "X003", "X004", "X005")}
        table["R001"]["topology"][2] = {"R-C": 1, "R=R": 1}
        table["X003"]["topology"][2] = {"R=R": 1}
        with self.assertRaises(ValueError):
            reference.select(table, ["R001"])
        table["X004"]["topology"][2] = {"R-C": 2}
        refs = reference.select(table, ["R001"])
        self.assertEqual([r["name"] for r in refs if r["kind"] == "similar"], ["X004"])
        self.assertEqual(len(refs), 5)
