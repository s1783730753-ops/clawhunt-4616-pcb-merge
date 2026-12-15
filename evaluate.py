#!/usr/bin/env python3
"""Run pcb_merge on the 20-order test set and measure acceptance metrics."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from pcb_merge import _SPEC_BY_KEY  # noqa: E402

ORDERS = ROOT / "testdata" / "orders"
ANSWERS = ROOT / "testdata" / "answers"
REPORTS = ROOT / "testdata" / "reports"
REPORTS.mkdir(parents=True, exist_ok=True)


def main() -> int:
    totals = {
        "orders": 0, "missed": 0, "confirmed_wrong": 0, "conflict_missed": 0,
        "resolved_wrong": 0, "missing_missed": 0, "needs_review": 0, "requirements": 0,
    }
    detail: list[dict[str, Any]] = []
    for order_path in sorted(ORDERS.glob("*.json")):
        order_id = order_path.stem
        out_json = REPORTS / f"{order_id}.out.json"
        out_html = REPORTS / f"{order_id}.html"
        out_csv = REPORTS / f"{order_id}.csv"
        subprocess.run(
            [sys.executable, str(ROOT / "pcb_merge.py"), str(order_path),
             "-o", str(out_json), "--html", str(out_html), "--csv", str(out_csv)],
            check=True, stdout=subprocess.DEVNULL,
        )
        expected = json.loads((ANSWERS / f"{order_id}.json").read_text(encoding="utf-8"))
        actual = json.loads(out_json.read_text(encoding="utf-8"))
        by_key = {r["key"]: r for r in actual["requirements"]}
        exp_req = expected["requirements"]
        missed = [k for k in exp_req if k not in by_key]
        confirmed_wrong = []
        for key, exp in exp_req.items():
            if exp.get("status") != "confirmed":
                continue
            row = by_key.get(key)
            if row and row["status"] == "confirmed" and row["value"] != exp.get("value"):
                confirmed_wrong.append(key)
        expected_conflicts = set(expected.get("conflicts", []))
        actual_conflicts = {r["key"] for r in actual["requirements"] if r["conflict"]}
        conflict_missed = expected_conflicts - actual_conflicts
        resolved_wrong = []
        for key in expected.get("resolved", []):
            row = by_key.get(key)
            exp_val = exp_req[key].get("value")
            if not row or not row.get("resolved_by_precedence") or row.get("value") != exp_val:
                resolved_wrong.append(key)
        missing_expected = set(expected.get("missing", []))
        # actual missing is by display name; convert expected keys to names.
        actual_missing_keys = {k for k, spec in _SPEC_BY_KEY.items() if spec["name"] in set(actual.get("missing", []))}
        missing_missed = missing_expected - actual_missing_keys
        needs_review = sum(1 for r in actual["requirements"] if r["status"] == "needs_review")
        totals["orders"] += 1
        totals["requirements"] += len(actual["requirements"])
        totals["missed"] += len(missed)
        totals["confirmed_wrong"] += len(confirmed_wrong)
        totals["conflict_missed"] += len(conflict_missed)
        totals["resolved_wrong"] += len(resolved_wrong)
        totals["missing_missed"] += len(missing_missed)
        totals["needs_review"] += needs_review
        detail.append({
            "order_id": order_id, "missed": missed, "confirmed_wrong": confirmed_wrong,
            "conflict_missed": sorted(conflict_missed), "resolved_wrong": resolved_wrong,
            "missing_missed": sorted(missing_missed), "requirements": len(actual["requirements"]),
            "needs_review": needs_review,
            "review_ratio": round(needs_review / len(actual["requirements"]), 3) if actual["requirements"] else 0,
        })

    totals["review_ratio"] = round(totals["needs_review"] / totals["requirements"], 3) if totals["requirements"] else 0
    result = {"metrics": totals, "detail": detail}
    (ROOT / "eval").mkdir(exist_ok=True)
    (ROOT / "eval" / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(totals, ensure_ascii=False, indent=2))
    failed = any(totals[k] for k in ("missed", "confirmed_wrong", "conflict_missed", "resolved_wrong", "missing_missed"))
    if failed:
        for d in detail:
            if any(d[k] for k in ("missed", "confirmed_wrong", "conflict_missed", "resolved_wrong", "missing_missed")):
                print(json.dumps(d, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
