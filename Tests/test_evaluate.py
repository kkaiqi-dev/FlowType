"""Offline metrics and disclosure checks. Only synthetic in-memory or temporary inputs."""

import io
import json
import os
import random
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts"))
import evaluate
import policy


def fake_policy(replacements):
    return SimpleNamespace(
        local_clean=lambda raw, *_: replacements.get(raw, raw),
        simple=lambda *_: False,
        safe=lambda *_: True,
    )


class Metrics(unittest.TestCase):
    def test_distance_matches_dynamic_program(self):
        def standard(a, b):
            costs = list(range(len(b) + 1))
            for i, x in enumerate(a, 1):
                row = [i]
                for j, y in enumerate(b, 1):
                    row.append(min(costs[j - 1] + (x != y), costs[j] + 1, row[-1] + 1))
                costs = row
            return costs[-1]

        rng = random.Random(7)
        for _ in range(60):
            a, b = ("".join(rng.choices("四点，先开会。A1 🧩", k=rng.randrange(100))) for _ in range(2))
            self.assertEqual(evaluate.distance(a, b), standard(a, b))
            self.assertEqual(evaluate.distance(a, b), evaluate.distance(b, a))
        self.assertEqual(evaluate.distance("", "中英"), 2)

    def test_weighted_cer_correction_regression_and_lost_content(self):
        rows = [{"raw": "a", "reference": "a"},
                {"raw": "呃，明天见", "reference": "明天见"},
                {"raw": "naïve", "reference": "nai\u0308ve"}]
        report = evaluate.evaluate(rows, fake_policy({"a": "", "呃，明天见": "明天见"}))
        self.assertEqual(report["replay"]["average_edits_from_raw"], 1)
        self.assertEqual(report["replay"]["large_reductions"], 1)
        result = report["labeled"]
        self.assertEqual(result["reference_chars"], 9)
        self.assertEqual(result["raw"]["cer"], round(2 / 9, 5))
        self.assertEqual(result["local"]["cer"], round(1 / 9, 5))
        self.assertEqual(result["local"]["average_edits"], round(1 / 3, 5))
        self.assertEqual(result["local"]["correction_rate"], 1)
        self.assertEqual(result["local"]["regression_rate"], .5)
        self.assertEqual(result["local"]["improved"], 1)
        self.assertEqual(result["local"]["worsened"], 1)
        self.assertEqual(result["local"]["lost_content_chars"], 1)
        self.assertEqual(result["local"]["overdeletion_proxy"], round(1 / 3, 5))

    def test_missing_labels_translations_and_recorded_subsets(self):
        raw = {"raw": "abc", "output": "abcd", "status": "ok", "final": "abc",
               "ax_confirmed": 1, "asr_ms": 100, "polish_ms": 120, "total_ms": 300}
        rows = [raw, raw | {"mode": "translate", "total_ms": 9999},
                raw | {"final": "abcd"}, raw | {"final": None, "total_ms": 345},
                raw | {"status": "offline", "ax_confirmed": 0, "total_ms": 4000, "polish_ms": 0},
                raw | {"output": ""}]
        result = evaluate.evaluate(rows, fake_policy({}), history=True)
        coverage = result["coverage"]
        self.assertEqual(coverage["dictations"], 4)
        self.assertEqual(coverage["translations_skipped"], 1)
        self.assertEqual(coverage["unusable"], 1)
        self.assertEqual(coverage["unlabeled"], 1)
        self.assertEqual(coverage["same_as_output"], 1)
        self.assertEqual(coverage["observed_edit_rate"], .5)
        self.assertEqual(coverage["ax_observed_edit_rate"], round(1 / 3, 5))
        self.assertEqual(result["edited_only"]["n"], 2)
        self.assertEqual(result["edited_ok_only"]["n"], 1)
        self.assertEqual(result["edited_only"]["recorded"]["edit_distance"], 2)
        self.assertEqual(result["timing_ms"]["recorded_ax_delivery"]["p95"], 345)
        self.assertEqual(result["timing_ms"]["recorded_polish_ok"]["n"], 3)

    def test_empty_is_not_perfect_quality(self):
        data = evaluate.evaluate([], fake_policy({}), history=True)
        self.assertIsNone(data["edited_only"]["raw"]["cer"])
        self.assertIsNone(data["edited_only"]["recorded"]["exact_rate"])
        self.assertIsNone(data["edited_only"]["local"]["correction_rate"])
        self.assertIsNone(data["timing_ms"]["recorded_ax_delivery"]["p50"])

    def test_guard_replay_uses_cleaned_source_and_skips_unusable_outputs(self):
        stub = fake_policy({"um, 123": "123"})
        seen = []

        def guard(source, candidate, *_):
            seen.append((source, candidate))
            return False

        stub.safe = guard
        row = {"raw": "um, 123", "output": "23", "final": "123", "status": "ok"}
        metrics = evaluate.evaluate([row, row | {"status": "offline"}], stub, history=True)
        self.assertEqual(seen, [("123", "23")])
        self.assertEqual(metrics["coverage"]["flagged_ok"], 1)
        self.assertEqual(metrics["edited_ok_only"]["recorded"]["edit_distance"], 1)
        self.assertEqual(metrics["edited_ok_only"]["simulated_gate"]["edit_distance"], 0)

    def test_public_fixture_and_raw_baseline(self):
        rows = json.loads(evaluate.FIXTURES.read_text(encoding="utf-8"))
        raw = evaluate.evaluate(rows, policy, level="raw")
        self.assertEqual(raw["replay"]["change_rate"], 0)
        self.assertEqual(raw["labeled"]["raw"]["cer"], raw["labeled"]["local"]["cer"])
        natural = evaluate.evaluate(rows, policy)
        self.assertEqual(set(natural["by_category"]), set(evaluate.GROUPS))
        self.assertGreater(natural["replay"]["simple_rate"], 0)
        self.assertEqual(natural["by_category"]["preserve"]["regressions"], 0)
        self.assertGreater(natural["labeled"]["local"]["improved"], 0)


class PrivateReplay(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="replay #")))
        self.enterContext(patch.dict(os.environ, FLOWTYPE_HOME=str(self.home)))
        self.file = self.home / "history.sqlite3"

    def run_private(self):
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = evaluate.main(["--history"])
        self.assertNotIn("DO_NOT_PRINT", output.getvalue() + errors.getvalue())
        self.assertNotIn(str(self.home), output.getvalue() + errors.getvalue())
        return code, output.getvalue(), errors.getvalue()

    def test_read_only_unmigrated_database_and_redacted_failures(self):
        with closing(sqlite3.connect(self.file)) as db:
            db.execute("CREATE TABLE history (id, raw, output, final, mode, status, asr_ms, polish_ms, total_ms)")
            db.execute("INSERT INTO history VALUES(?,?,?,?,?,?,?,?,?)", (
                "DO_NOT_PRINT_id", "DO_NOT_PRINT_raw", "DO_NOT_PRINT_out", "DO_NOT_PRINT_final",
                "dictate", "DO_NOT_PRINT_status", 100, 200, 300))
            db.commit()
        before = self.file.read_bytes()
        code, stdout, stderr = self.run_private()
        self.assertEqual((code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["edited_only"]["n"], 1)
        self.assertEqual(json.loads(stdout)["timing_ms"]["recorded_ax_delivery"]["n"], 0)
        with patch.object(policy, "local_clean", side_effect=ValueError("DO_NOT_PRINT_error")):
            code, stdout, stderr = self.run_private()
            self.assertEqual((code, stdout), (1, ""))
            self.assertIn("Evaluation failed", stderr)
        self.assertEqual(before, self.file.read_bytes())

    def test_never_creates_a_history_database(self):
        code, stdout, _ = self.run_private()
        self.assertEqual((code, stdout), (1, ""))
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
