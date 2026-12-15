#!/usr/bin/env python3
"""Generate the 20-order synthetic test set and its standard answers.

The generator intentionally exercises unit/synonym normalization, unresolved
conflicts, email precedence, needs_review sources and omissions.  It uses the
same requirement names as pcb_merge.py.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
ORDERS = ROOT / "testdata" / "orders"
ANSWERS = ROOT / "testdata" / "answers"
ORDERS.mkdir(parents=True, exist_ok=True)
ANSWERS.mkdir(parents=True, exist_ok=True)

# key: canonical value, source variants, conflicting alternate (or None)
DATA: dict[str, dict[str, Any]] = {
    "layers": {
        "value": "6 层",
        "variants": ["层数：6 层", "Layers: 6", "Layer count: 6"],
        "alt": "层数：8 层",
    },
    "board_thickness": {
        "value": "1.6 mm",
        "variants": ["板厚：1.6 mm", "Board thickness: 63 mil", "Thickness: 1.6mm"],
        "alt": "板厚：2.0 mm",
    },
    "copper": {
        "value": "1 oz",
        "variants": ["铜厚：35 µm", "Copper thickness: 1 oz", "Copper: 1 oz"],
        "alt": "铜厚：2 oz",
    },
    "material": {
        "value": "FR4",
        "variants": ["板材：FR-4", "Material: FR4", "Base material: FR-4"],
        "alt": "板材：铝基",
    },
    "surface_finish": {
        "value": "ENIG",
        "variants": ["表面处理：沉金", "Surface finish: ENIG", "Finish: ENIG"],
        "alt": "表面处理：喷锡",
    },
    "solder_mask": {
        "value": "绿色",
        "variants": ["阻焊：绿油", "Solder mask: green", "Solder mask color: green"],
        "alt": "阻焊：黑油",
    },
    "silkscreen": {
        "value": "白色",
        "variants": ["字符：白字", "Silkscreen: white", "Legend: white"],
        "alt": "字符：黑字",
    },
    "impedance": {
        "value": "50 Ω",
        "variants": ["阻抗：50Ω", "Impedance: 50 ohm", "Impedance: 50Ω"],
        "alt": "阻抗：75Ω",
    },
    "tolerance": {
        "value": "±0.1 mm",
        "variants": ["公差：±0.1 mm", "Tolerance: ±0.1mm", "Tolerance: ±0.1 mm"],
        "alt": "公差：±0.2 mm",
    },
    "acceptance": {
        "value": "IPC-A-600",
        "variants": ["验收：IPC-A-600G", "Acceptance: IPC-A-600", "Acceptance: IPC-A-600"],
        "alt": "验收：IPC-6012",
    },
    "special_process": {
        "value": "盲孔",
        "variants": ["特殊工艺：盲孔", "Special process: blind vias", "Special process: blind vias"],
        "alt": "特殊工艺：盲孔、背钻",
    },
    "panelization": {
        "value": "V-CUT",
        "variants": ["拼板：V-CUT", "Panelization: V-CUT", "Panel: V-CUT"],
        "alt": "拼板：邮票孔",
    },
    "delivery": {
        "value": "7 天",
        "variants": ["交期：7天", "Delivery: 7 days", "Lead time: 7 days"],
        "alt": "交期：14天",
    },
    "board_size": {
        "value": "100 × 80 mm",
        "variants": ["外形尺寸：100×80 mm", "Board size: 100 x 80 mm", "Dimensions: 100mm x 80mm"],
        "alt": "外形尺寸：120×100 mm",
    },
    "solder_paste": {
        "value": "SAC305",
        "variants": ["锡膏：SAC305", "Solder paste: SAC305", "Solder paste: SAC305"],
        "alt": "锡膏：有铅",
    },
    "surface_plating": {
        "value": "电镀硬金",
        "variants": ["表面镀层：电镀硬金", "Surface plating: hard gold", "Plating: hard gold"],
        "alt": "表面镀层：镀铜",
    },
    "test": {
        "value": "飞针测试",
        "variants": ["电测：飞针", "Electrical test: flying probe", "Flying probe test"],
        "alt": "电测：测试",
    },
}

KEYS = list(DATA.keys())
SOURCES = [
    {"file": "drawing.pdf", "page": 1, "location": "technical notes"},
    {"file": "spec.pdf", "page": 2, "location": "title block"},
    {"file": "email.eml", "paragraph": 3, "location": "email body"},
    {"file": "notes.txt", "line": 4, "location": "engineering notes"},
]


def entries_for(order_id: str, base: list[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for i, key in enumerate(base):
        d = DATA[key]
        # Use two different phrasings from two different sources for every item.
        for j in range(2):
            src = SOURCES[(i + j) % len(SOURCES)]
            content = d["variants"][j % len(d["variants"])]
            entries.append({
                "quote": content,
                "source": src,
                "status": "confirmed",
                "type": "text",
                "content": content,
            })
    # Ensure every source appears at least once even for orders with few items.
    if base:
        for src in SOURCES:
            if not any(e["source"] == src for e in entries):
                key = base[len(entries) % len(base)]
                content = DATA[key]["variants"][0]
                entries.append({
                    "quote": content,
                    "source": src,
                    "status": "confirmed",
                    "type": "text",
                    "content": content,
                })
    return entries


def main() -> None:
    orders: list[dict[str, Any]] = []
    for idx in range(20):
        order_id = f"PCB-2026-{idx+1:03d}"
        start = (idx * 2) % len(KEYS)
        base = [KEYS[(start + j) % len(KEYS)] for j in range(8)]
        entries = entries_for(order_id, base)
        expected: dict[str, Any] = {
            "order_id": order_id,
            "requirements": {
                DATA[k]["value"]: {"key": k, "status": "confirmed", "conflict": False}
                for k in base
            },
            "conflicts": [],
            "resolved": [],
            "missing": [DATA[k]["value"] if False else k for k in KEYS if k not in base],
        }
        # The JSON above uses values as keys only for a compact internal check;
        # write a clean standard answer keyed by requirement key.
        expected = {
            "order_id": order_id,
            "requirements": {
                k: {"value": DATA[k]["value"], "status": "confirmed", "conflict": False}
                for k in base
            },
            "conflicts": [],
            "resolved": [],
            "missing": [k for k in KEYS if k not in base],
        }

        # Orders 0-9: one unresolved conflict, no precedence.
        if idx < 10:
            key = base[(idx + 3) % len(base)]
            src = {"file": "email.eml", "paragraph": 5, "location": "customer mail"}
            content = DATA[key]["alt"]
            entries.append({"quote": content, "source": src, "status": "confirmed", "type": "text", "content": content})
            expected["requirements"][key] = {"value": None, "status": "needs_review", "conflict": True}
            expected["conflicts"].append(key)
        # Orders 10-12: a conflict explicitly resolved by email precedence.
        elif idx < 13:
            key = base[(idx + 1) % len(base)]
            # Remove the conflicting email alternate from expected comparison:
            # the email instruction itself is the authoritative value.
            content = f"以本邮件为准，{DATA[key]['alt']}"
            src = {"file": "email.eml", "paragraph": 6, "location": "customer mail"}
            entries.append({"quote": content, "source": src, "status": "confirmed", "type": "text", "content": content})
            expected["requirements"][key] = {
                "value": DATA[key]["alt"].split("：", 1)[-1] if key not in ("scale",) else None,
                "status": "confirmed", "conflict": True, "resolved": True,
            }
            # The alt value is canonical after normalization.  For the three
            # chosen keys use a direct per-key mapping below.
            alt_canon = {
                "layers": "8 层", "board_thickness": "2 mm", "copper": "2 oz",
                "material": "Aluminum", "surface_finish": "HASL", "solder_mask": "黑色",
                "silkscreen": "黑色", "impedance": "75 Ω", "tolerance": "±0.2 mm",
                "acceptance": "IPC-6012", "special_process": "盲孔、背钻",
                "panelization": "邮票孔", "delivery": "14 天", "board_size": "120 × 100 mm",
                "solder_paste": "有铅", "surface_plating": "镀铜", "test": "电测",
            }
            expected["requirements"][key]["value"] = alt_canon[key]
            expected["resolved"].append(key)
            expected["conflicts"].append(key)
        # Orders 13-15: a source marked needs_review (no conflict).
        elif idx < 16:
            key = base[(idx + 2) % len(base)]
            target = next(e for e in entries if e["content"] in DATA[key]["variants"])
            target["status"] = "needs_review"
            expected["requirements"][key]["status"] = "needs_review"
        # Orders 16-19: plain merge cases.

        orders.append({"order_id": order_id, "entries": entries})
        (ORDERS / f"{order_id}.json").write_text(json.dumps({"order_id": order_id, "entries": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
        (ANSWERS / f"{order_id}.json").write_text(json.dumps(expected, ensure_ascii=False, indent=2), encoding="utf-8")

    (ROOT / "testdata" / "manifest.json").write_text(
        json.dumps({"orders": 20, "items": len(KEYS), "conflict_orders": 10, "precedence_orders": 3, "review_orders": 3}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"wrote {len(orders)} orders to {ORDERS}")


if __name__ == "__main__":
    main()
