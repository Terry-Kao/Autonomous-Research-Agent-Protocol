import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from arap.cli import init_project, main
from arap.core import evaluate_gates, index_artifacts, validate_project


class StrictGateTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "case"
        init_project(self.root)
        self.protocol = {"frozen": True, "frozen_at": "2026-01-01T00:00:00Z"}
        self.gate = {"id": "g", "mandatory": True, "status": "PASS", "evidence": ["evidence/a"]}
        (self.root / "evidence/a").write_bytes(b"synthetic")
        index_artifacts(self.root, [Path("evidence/a")])
        self.write()

    def write(self):
        for name, obj in [("PROTOCOL", self.protocol), ("GATES", {"gates": [self.gate]})]:
            (self.root / "control" / (name + ".json")).write_text(json.dumps(obj), encoding="utf-8")

    def compare(self):
        self.write()
        self.assertEqual(evaluate_gates(self.root, "R")["decision"], "PASS")
        result = evaluate_gates(self.root, "R", strict=True)
        self.assertEqual(result["decision"], "BLOCKED")
        self.assertTrue(result["validation_errors"])

    def test_unfrozen(self):
        self.protocol["frozen"] = False
        self.compare()

    def test_blank_freeze_time(self):
        self.protocol["frozen_at"] = " "
        self.compare()

    def test_no_mandatory(self):
        self.gate["mandatory"] = False
        self.compare()

    def test_empty_evidence(self):
        self.gate["evidence"] = []
        self.compare()

    def test_remote_only(self):
        self.gate["evidence"] = ["https://example.org/record"]
        self.compare()

    def test_changed_evidence(self):
        (self.root / "evidence/a").write_bytes(b"changed")
        self.assertEqual(evaluate_gates(self.root, "R", strict=True)["decision"], "BLOCKED")

    def test_pending_and_failed(self):
        self.gate["evidence"] = []
        for status, decision in [("FAIL", "REVISE"), ("PENDING", "BLOCKED"), ("UNSUPPORTED", "BLOCKED")]:
            self.gate["status"] = status
            self.write()
            self.assertEqual(evaluate_gates(self.root, "R", strict=True)["decision"], decision)

    def test_blank_reviewer_keeps_previous(self):
        args = ["gate", str(self.root), "--reviewer", "  "]
        self.assertEqual(main(args), 0)
        path = self.root / "control/GATE_DECISION.json"
        before = path.read_bytes()
        self.assertNotIn("strict", json.loads(before))
        self.assertEqual(main(args + ["--strict"]), 2)
        self.assertEqual(path.read_bytes(), before)

    def test_cli_success_and_block(self):
        args = ["gate", str(self.root), "--reviewer", "R", "--strict"]
        self.assertEqual(validate_project(self.root, strict=True), [])
        self.assertEqual(main(args), 0)
        path = self.root / "control/GATE_DECISION.json"
        self.assertTrue(json.loads(path.read_bytes())["strict"])
        self.gate["evidence"] = []
        self.write()
        self.assertEqual(main(args), 2)
        self.assertEqual(json.loads(path.read_bytes())["decision"], "BLOCKED")
