"""Small regression tests for the PCB merge prototype (unittest, no deps)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pcb_merge import extract_entries, merge_order, norm_copper, norm_layers, norm_thickness  # noqa: E402


class NormalizerTests(unittest.TestCase):
    def test_units_and_language(self):
        self.assertEqual(norm_layers("Layers: 6"), "6 层")
        self.assertEqual(norm_layers("层数：6 层"), "6 层")
        self.assertEqual(norm_thickness("63 mil"), "1.6 mm")
        self.assertEqual(norm_copper("35 µm"), "1 oz")


class MergeTests(unittest.TestCase):
    def _merge(self, entries):
        order_id, extracted, unresolved = extract_entries({"order_id": "T", "entries": entries})
        return merge_order(order_id, extracted, unresolved)

    def test_conflict_is_not_auto_picked(self):
        result = self._merge([
            {"quote": "表面处理：沉金", "source": {"file": "drawing.pdf"}, "status": "confirmed", "content": "表面处理：沉金"},
            {"quote": "Surface finish: HASL", "source": {"file": "email.eml"}, "status": "confirmed", "content": "Surface finish: HASL"},
        ])
        row = next(r for r in result["requirements"] if r["key"] == "surface_finish")
        self.assertTrue(row["conflict"])
        self.assertEqual(row["status"], "needs_review")
        self.assertIsNone(row["value"])
        self.assertEqual(len(row["sources"]), 2)

    def test_explicit_email_precedence(self):
        result = self._merge([
            {"quote": "表面处理：沉金", "source": {"file": "drawing.pdf"}, "status": "confirmed", "content": "表面处理：沉金"},
            {"quote": "以本邮件为准，表面处理：喷锡", "source": {"file": "email.eml"}, "status": "confirmed", "content": "以本邮件为准，表面处理：喷锡"},
        ])
        row = next(r for r in result["requirements"] if r["key"] == "surface_finish")
        self.assertTrue(row["conflict"])
        self.assertTrue(row["resolved_by_precedence"])
        self.assertEqual(row["value"], "HASL")
        self.assertEqual(row["status"], "confirmed")

    def test_missing_and_same_value_merge(self):
        result = self._merge([
            {"quote": "Layers: 6", "source": {"file": "spec.pdf"}, "status": "confirmed", "content": "Layers: 6"},
            {"quote": "层数：6 层", "source": {"file": "email.eml"}, "status": "confirmed", "content": "层数：6 层"},
        ])
        row = next(r for r in result["requirements"] if r["key"] == "layers")
        self.assertFalse(row["conflict"])
        self.assertEqual(row["value"], "6 层")
        self.assertIn("板厚", result["missing"])
        self.assertIn("阻抗", result["missing"])


if __name__ == "__main__":
    unittest.main()
