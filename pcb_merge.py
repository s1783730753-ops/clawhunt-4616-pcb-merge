#!/usr/bin/env python3
"""PCB order requirement merge / conflict checker (task 4616 prototype).

Input: JSON with a list of extracted entries. Each entry should carry
quote, source, status, and content/text; optional item/field/value are honored.
Output: JSON order requirements, CSV and a browser-viewable HTML report.

No third-party dependencies. Python 3.10+.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable


# ---------------------------------------------------------------------------
# Requirement taxonomy.  The aliases are used only when the input has no
# explicit item/field; an explicit item always wins.
# ---------------------------------------------------------------------------
SPECS: list[dict[str, Any]] = [
    {"key": "layers", "name": "层数", "parser": "layers",
     "aliases": ["层数", "层别", "layer count", "layers", "layer"]},
    {"key": "board_thickness", "name": "板厚", "parser": "thickness",
     "aliases": ["板厚", "总厚", "board thickness", "thickness"]},
    {"key": "copper", "name": "铜厚", "parser": "copper",
     "aliases": ["铜厚", "铜箔厚度", "copper thickness", "copper weight", "cu thickness", "copper"]},
    {"key": "material", "name": "板材", "parser": "material",
     "aliases": ["板材", "基材", "材料", "base material", "material", "substrate"]},
    {"key": "surface_finish", "name": "表面处理", "parser": "surface_finish",
     "aliases": ["表面处理", "surface finish", "finish", "沉金", "enig", "沉银", "喷锡", "hasl", "osp", "化金", "沉锡", "沉镍钯金"]},
    {"key": "solder_mask", "name": "阻焊颜色", "parser": "color",
     "aliases": ["阻焊颜色", "阻焊", "solder mask", "绿油", "黑油", "蓝油", "红油", "白油", "黄油"]},
    {"key": "silkscreen", "name": "字符颜色", "parser": "color",
     "aliases": ["字符颜色", "字符", "丝印", "silkscreen", "legend", "白字", "黑字", "黄字"]},
    {"key": "impedance", "name": "阻抗", "parser": "impedance",
     "aliases": ["阻抗", "impedance", "特性阻抗", "差分阻抗"]},
    {"key": "tolerance", "name": "公差", "parser": "tolerance",
     "aliases": ["公差", "tolerance"]},
    {"key": "acceptance", "name": "验收标准", "parser": "acceptance",
     "aliases": ["验收标准", "验收", "acceptance", "ipc-a-600", "ipc-6012", "ipc-a-610"]},
    {"key": "special_process", "name": "特殊工艺", "parser": "special_process",
     "aliases": ["特殊工艺", "special process", "盲孔", "埋孔", "背钻", "hdi", "金手指", "沉孔", "countersink", "半孔"]},
    {"key": "panelization", "name": "拼板方式", "parser": "panelization",
     "aliases": ["拼板方式", "拼板", "panelization", "v-cut", "vcut", "邮票孔", "mouse bites"]},
    {"key": "delivery", "name": "交期", "parser": "delivery",
     "aliases": ["交期", "交货期", "lead time", "delivery"]},
    {"key": "board_size", "name": "外形尺寸", "parser": "board_size",
     "aliases": ["外形尺寸", "尺寸", "board size", "dimensions", "dimension", "outline"]},
    {"key": "solder_paste", "name": "锡膏类型", "parser": "solder_paste",
     "aliases": ["锡膏类型", "锡膏", "solder paste"]},
    {"key": "surface_plating", "name": "表面镀层", "parser": "surface_plating",
     "aliases": ["表面镀层", "镀层", "surface plating", "plating", "电镀"]},
    {"key": "test", "name": "电测方式", "parser": "test",
     "aliases": ["电测方式", "电测", "测试方式", "electrical test", "flying probe", "飞针"]},
]

_ALIAS_INDEX: list[tuple[str, dict[str, Any]]] = []
for _spec in SPECS:
    for _alias in _spec["aliases"]:
        _ALIAS_INDEX.append((_alias.lower(), _spec))
_ALIAS_INDEX.sort(key=lambda x: len(x[0]), reverse=True)

_SPEC_BY_NAME = {s["name"]: s for s in SPECS}
_SPEC_BY_KEY = {s["key"]: s for s in SPECS}


def _f(text: str) -> str:
    return text.strip()


def _num(value: str) -> float:
    return float(value)


def _fmt(value: float, decimals: int = 3) -> str:
    s = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
    return s or "0"


# ---------------------------------------------------------------------------
# Normalizers: return a canonical display value, or None if not recognized.
# ---------------------------------------------------------------------------
def norm_layers(text: str) -> str | None:
    m = re.search(r"(\d+)\s*(?:层|layers?|layer\b)", text, re.I)
    if not m:
        m = re.search(r"(?:layers?|layer\s*count|层数)\s*[:：]?\s*(\d+)", text, re.I)
    if not m:
        m = re.search(r"(\d+)", text)
    if not m:
        return None
    return f"{int(m.group(1))} 层"


def norm_thickness(text: str) -> str | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(mm|mil|inch|in)\b", text, re.I)
    if not m:
        return None
    v = _num(m.group(1))
    unit = m.group(2).lower()
    mm = v * {"mm": 1.0, "mil": 0.0254, "inch": 25.4, "in": 25.4}[unit]
    return f"{_fmt(mm)} mm"


def norm_copper(text: str) -> str | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(oz|um|µm|micron|mil)\b", text, re.I)
    if not m:
        return None
    v = _num(m.group(1))
    unit = m.group(2).lower()
    if unit == "oz":
        oz = v
    else:
        um = v if unit in ("um", "µm", "micron") else v * 25.4
        oz = um / 35.0
    return f"{_fmt(oz, 2)} oz"


def norm_material(text: str) -> str | None:
    patterns = [
        (r"high[- ]?tg\s*fr[- ]?4", "High Tg FR4"),
        (r"fr[- ]?4", "FR4"),
        (r"cem[- ]?3", "CEM3"),
        (r"rogers", "Rogers"),
        (r"ro4350b", "Rogers RO4350B"),
        (r"aluminum|铝基", "Aluminum"),
        (r"ptfe|聚四氟乙烯", "PTFE"),
        (r"聚酰亚胺|\bpi\b", "PI"),
    ]
    for pat, val in patterns:
        if re.search(pat, text, re.I):
            return val
    return None


_SURFACE_FINISH = [
    (r"enig|沉金|化学镍金|化金", "ENIG"),
    (r"enepig|沉镍钯金", "ENEPIG"),
    (r"hasl|喷锡|热风整平", "HASL"),
    (r"osp|有机保焊", "OSP"),
    (r"immersion\s*silver|沉银", "Immersion Silver"),
    (r"immersion\s*tin|沉锡", "Immersion Tin"),
    (r"hard\s*gold|镀硬金|硬金", "Hard Gold"),
    (r"\bgold\b|镀金", "Gold"),
]


def norm_surface_finish(text: str) -> str | None:
    for pat, val in _SURFACE_FINISH:
        if re.search(pat, text, re.I):
            return val
    return None


_COLOR_MAP = [
    (r"matte\s*black|哑黑", "黑色"),
    (r"green|绿色|绿油|绿", "绿色"),
    (r"black|黑色|黑油|黑", "黑色"),
    (r"blue|蓝色|蓝油|蓝", "蓝色"),
    (r"red|红色|红油|红", "红色"),
    (r"white|白色|白油|白", "白色"),
    (r"yellow|黄色|黄油|黄", "黄色"),
    (r"purple|紫色|紫", "紫色"),
]


def norm_color(text: str) -> str | None:
    for pat, val in _COLOR_MAP:
        if re.search(pat, text, re.I):
            return val
    return None


def norm_impedance(text: str) -> str | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:Ω|ohm|欧)", text, re.I)
    if not m:
        return None
    v = _fmt(_num(m.group(1)), 2)
    if re.search(r"差分|differential", text, re.I):
        return f"{v} Ω differential"
    return f"{v} Ω"


def norm_tolerance(text: str) -> str | None:
    m = re.search(r"(?:±|\+/-)\s*(\d+(?:\.\d+)?)\s*(mm|mil|%)\b", text, re.I)
    if not m:
        return None
    v = _num(m.group(1))
    unit = m.group(2).lower()
    if unit == "%":
        return f"±{_fmt(v, 2)} %"
    mm = v * (0.0254 if unit == "mil" else 1.0)
    return f"±{_fmt(mm)} mm"


def norm_acceptance(text: str) -> str | None:
    patterns = [
        (r"ipc[- ]?a[- ]?600", "IPC-A-600"),
        (r"ipc[- ]?a[- ]?610", "IPC-A-610"),
        (r"ipc[- ]?6012", "IPC-6012"),
        (r"ipc[- ]?a[- ]?600g", "IPC-A-600"),
    ]
    for pat, val in patterns:
        if re.search(pat, text, re.I):
            return val
    m = re.search(r"gb/t\s*\d+(?:\.\d+)?", text, re.I)
    if m:
        return m.group(0).upper().replace(" ", "")
    return None


_SPECIAL_PROCESS = [
    (r"盲孔|blind\s*via", "盲孔"),
    (r"埋孔|buried\s*via", "埋孔"),
    (r"背钻|back\s*drill", "背钻"),
    (r"hdi", "HDI"),
    (r"金手指|gold\s*finger", "金手指"),
    (r"沉孔|countersink", "沉孔"),
    (r"半孔|castellated", "半孔"),
    (r"碳膜|carbon", "碳膜"),
]


def norm_special_process(text: str) -> str | None:
    found = [val for pat, val in _SPECIAL_PROCESS if re.search(pat, text, re.I)]
    if found:
        return "、".join(dict.fromkeys(found))
    if re.search(r"\bnone\b|无特殊|无", text, re.I):
        return "无"
    return None


def norm_panelization(text: str) -> str | None:
    if re.search(r"v[- ]?cut", text, re.I):
        return "V-CUT"
    if re.search(r"邮票孔|mouse\s*bite", text, re.I):
        return "邮票孔"
    if re.search(r"拼板|\bpanel", text, re.I):
        return "拼板"
    return None


def norm_delivery(text: str) -> str | None:
    m = re.search(r"(\d+)\s*(?:天|日|days?|working\s*days?)", text, re.I)
    if not m:
        return None
    return f"{int(m.group(1))} 天"


def norm_board_size(text: str) -> str | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*[x×*]\s*(\d+(?:\.\d+)?)\s*(mm|mil)\b", text, re.I)
    if not m:
        return None
    w, h, unit = _num(m.group(1)), _num(m.group(2)), m.group(3).lower()
    if unit == "mil":
        w, h = w * 0.0254, h * 0.0254
    return f"{_fmt(w)} × {_fmt(h)} mm"


def norm_solder_paste(text: str) -> str | None:
    for pat, val in [
        (r"sac\s*305|sac305", "SAC305"),
        (r"sac\s*0307|sac0307", "SAC0307"),
        (r"有铅", "有铅"),
        (r"无铅", "无铅"),
    ]:
        if re.search(pat, text, re.I):
            return val
    return None


def norm_surface_plating(text: str) -> str | None:
    for pat, val in [
        (r"电镀硬金|硬金|hard\s*gold", "电镀硬金"),
        (r"镀铜|copper\s*plating|沉铜", "镀铜"),
        (r"镀镍|nickel", "镀镍"),
    ]:
        if re.search(pat, text, re.I):
            return val
    return None


def norm_test(text: str) -> str | None:
    if re.search(r"飞针|flying\s*probe", text, re.I):
        return "飞针测试"
    if re.search(r"电测|electrical\s*test", text, re.I):
        return "电测"
    if re.search(r"测试", text, re.I):
        return "测试"
    return None


PARSERS = {
    "layers": norm_layers, "thickness": norm_thickness, "copper": norm_copper,
    "material": norm_material, "surface_finish": norm_surface_finish,
    "color": norm_color, "impedance": norm_impedance, "tolerance": norm_tolerance,
    "acceptance": norm_acceptance, "special_process": norm_special_process,
    "panelization": norm_panelization, "delivery": norm_delivery,
    "board_size": norm_board_size, "solder_paste": norm_solder_paste,
    "surface_plating": norm_surface_plating, "test": norm_test,
}


# ---------------------------------------------------------------------------
# Detection and extraction
# ---------------------------------------------------------------------------
def spec_for_explicit(name: str | None) -> dict[str, Any] | None:
    if not name:
        return None
    n = str(name).strip().lower()
    if n in _SPEC_BY_KEY:
        return _SPEC_BY_KEY[n]
    for spec in SPECS:
        if n == spec["name"].lower() or n == spec["key"].lower():
            return spec
    for alias, spec in _ALIAS_INDEX:
        if n == alias:
            return spec
    return None


def detect_spec(text: str) -> dict[str, Any] | None:
    low = text.lower()
    for alias, spec in _ALIAS_INDEX:
        if alias and alias in low:
            return spec
    return None


def _source_kind(source: Any) -> str:
    if isinstance(source, dict):
        raw = " ".join(str(source.get(k, "")) for k in ("file", "filename", "path", "type", "kind", "name"))
    else:
        raw = str(source)
    low = raw.lower()
    if "email" in low or "mail" in low or low.endswith(".eml"):
        return "email"
    if "drawing" in low or low.endswith((".dwg", ".dxf")):
        return "drawing"
    if low.endswith(".pdf") or "pdf" in low:
        return "pdf"
    if "note" in low or low.endswith(".txt"):
        return "notes"
    return "other"


def _segments(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"[\n；;|]+", text) if p.strip()]
    return parts or [text.strip()]


def _normalize_value(spec: dict[str, Any], text: str) -> tuple[str | None, bool]:
    parser = PARSERS.get(spec["parser"])
    if parser:
        val = parser(text)
        if val is not None:
            return val, True
    # Keep the reader's raw text as a reviewable value rather than silently
    # dropping it.  The status is lowered to needs_review by the caller.
    return None, False


def _entry_text(entry: dict[str, Any]) -> str:
    for key in ("content", "text", "quote", "value", "raw"):
        v = entry.get(key)
        if v is None:
            continue
        if isinstance(v, (dict, list)):
            return json.dumps(v, ensure_ascii=False)
        if str(v).strip():
            return str(v).strip()
    return ""


def extract_entries(data: Any) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Return order_id, extracted requirements, unresolved entries."""
    order_id = "UNKNOWN"
    raw_entries: list[dict[str, Any]] = []
    if isinstance(data, list):
        raw_entries = [e for e in data if isinstance(e, dict)]
    elif isinstance(data, dict):
        order_id = str(data.get("order_id") or data.get("id") or "UNKNOWN")
        for key in ("entries", "items", "extracted_entries", "records", "blocks"):
            if isinstance(data.get(key), list):
                raw_entries = [e for e in data[key] if isinstance(e, dict)]
                break
        if not raw_entries and isinstance(data.get("sources"), list):
            for src in data["sources"]:
                if isinstance(src, dict) and isinstance(src.get("items"), list):
                    for item in src["items"]:
                        if isinstance(item, dict):
                            merged = dict(item)
                            merged.setdefault("source", {k: v for k, v in src.items() if k != "items"})
                            raw_entries.append(merged)
        if not raw_entries and "quote" in data:
            raw_entries = [data]
    else:
        raise ValueError("Input JSON must be an object or list of entry objects")

    extracted: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for raw in raw_entries:
        quote = str(raw.get("quote") or raw.get("content") or raw.get("text") or "").strip()
        source = raw.get("source")
        if source is None:
            source = raw.get("sources")
        status = str(raw.get("status") or "confirmed").strip()
        if status not in ("confirmed", "needs_review"):
            status = "needs_review"
        explicit = raw.get("item") or raw.get("field") or raw.get("requirement") or raw.get("key")
        text = _entry_text(raw)
        # An entry may contain several semicolon/newline-separated requirements.
        pieces = _segments(text) if text else [""]
        for piece in pieces:
            spec = spec_for_explicit(explicit) if explicit else None
            if spec is None:
                spec = detect_spec(piece) or detect_spec(quote)
            if spec is None:
                if piece or quote:
                    unresolved.append({
                        "quote": piece or quote,
                        "source": source,
                        "status": status,
                        "reason": "no known requirement item",
                    })
                continue
            val_raw = raw.get("value")
            parse_text = str(val_raw) if val_raw is not None else piece
            val, ok = _normalize_value(spec, parse_text)
            if not ok:
                val = str(val_raw).strip() if val_raw is not None else (piece or quote)
                status = "needs_review"
            item_status = status
            extracted.append({
                "key": spec["key"],
                "item": spec["name"],
                "value": val,
                "value_raw": val_raw if val_raw is not None else piece,
                "quote": piece or quote,
                "source": source,
                "status": item_status,
            })
    return order_id, extracted, unresolved


def _source_prefers(entries: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str | None]:
    """Look for an explicit precedence instruction in any entry."""
    for e in entries:
        txt = (str(e.get("quote") or "") + " " + str(e.get("value_raw") or "")).lower()
        if not re.search(r"以.*为准|prevail|take[s]?\s+precedence|优先", txt, re.I):
            continue
        preferred: str | None = None
        if re.search(r"邮件|email|mail", txt, re.I):
            preferred = "email"
        elif re.search(r"图纸|drawing|dwg|dxf", txt, re.I):
            preferred = "drawing"
        elif re.search(r"\bpdf\b", txt, re.I):
            preferred = "pdf"
        elif re.search(r"备注|notes?", txt, re.I):
            preferred = "notes"
        if preferred:
            candidates = [x for x in entries if _source_kind(x.get("source")) == preferred]
            if candidates:
                # The instruction itself is usually on the preferred source;
                # prefer it over other entries from that source.
                chosen = next((c for c in candidates if c is e), candidates[0])
                return chosen, e.get("quote")
    return None, None


def merge_order(order_id: str, extracted: list[dict[str, Any]], unresolved: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in extracted:
        groups[e["key"]].append(e)

    requirements: list[dict[str, Any]] = []
    missing: list[str] = []
    for spec in SPECS:
        entries = groups.get(spec["key"], [])
        if not entries:
            missing.append(spec["name"])
            continue
        values = []
        for e in entries:
            v = e.get("value")
            if v is not None and v not in values:
                values.append(v)
        conflict = len(values) > 1
        resolved = False
        precedence_basis = None
        status = "confirmed" if all(e["status"] == "confirmed" for e in entries) else "needs_review"
        item_value = values[0] if len(values) == 1 else None

        if conflict:
            chosen, basis = _source_prefers(entries)
            if chosen is not None:
                resolved = True
                precedence_basis = basis
                item_value = chosen.get("value")
                status = "confirmed" if chosen.get("status") == "confirmed" else "needs_review"
                conflict = True
            else:
                status = "needs_review"
                item_value = None
        elif not values:
            status = "needs_review"

        row = {
            "item": spec["name"],
            "key": spec["key"],
            "value": item_value,
            "status": status,
            "conflict": conflict,
            "resolved_by_precedence": resolved,
            "sources": [
                {"quote": e.get("quote"), "source": e.get("source"), "status": e.get("status")}
                for e in entries
            ],
        }
        if precedence_basis:
            row["precedence_basis"] = precedence_basis
        if conflict and len(values) > 1:
            row["conflict_values"] = [
                {"value": v, "sources": [
                    {"quote": e.get("quote"), "source": e.get("source")}
                    for e in entries if e.get("value") == v
                ]}
                for v in values
            ]
        requirements.append(row)

    return {
        "order_id": order_id,
        "requirements": requirements,
        "missing": missing,
        "unresolved": unresolved,
        "summary": {
            "total_requirements": len(requirements),
            "conflicts": sum(1 for r in requirements if r["conflict"]),
            "unresolved_conflicts": sum(1 for r in requirements if r["conflict"] and not r["resolved_by_precedence"]),
            "needs_review": sum(1 for r in requirements if r["status"] == "needs_review"),
            "missing_count": len(missing),
        },
    }


def render_html(result: dict[str, Any]) -> str:
    def esc(v: Any) -> str:
        return html.escape("" if v is None else str(v))

    rows = []
    for r in result["requirements"]:
        cls = "conflict" if r["conflict"] else ("review" if r["status"] == "needs_review" else "ok")
        srcs = "".join(
            f'<div class="src"><div class="q">{esc(s.get("quote"))}</div>'
            f'<div class="s">{esc(json.dumps(s.get("source"), ensure_ascii=False))} · {esc(s.get("status"))}</div></div>'
            for s in r["sources"]
        )
        value = esc(r["value"]) if r["value"] is not None else "—（冲突，待人工判断）"
        conflict = "是" if r["conflict"] else "否"
        if r.get("resolved_by_precedence"):
            conflict += f'（按依据处理：{esc(r.get("precedence_basis"))}）'
        if r.get("conflict_values"):
            conflict += "<div class='cv'>" + "；".join(
                f'{esc(c["value"])}: {len(c["sources"])} 处' for c in r["conflict_values"]
            ) + "</div>"
        rows.append(f'<tr data-status="{esc(r["status"])}" data-conflict="{str(r["conflict"]).lower()}">'
                    f'<td>{esc(r["item"])}</td><td class="value">{value}</td>'
                    f'<td>{esc(r["status"])}</td><td>{conflict}</td><td>{srcs}</td></tr>')
    missing = "".join(f"<li>{esc(x)}</li>" for x in result["missing"]) or "<li>无</li>"
    unresolved = "".join(
        f'<li>{esc(u.get("quote"))} <span class="muted">{esc(json.dumps(u.get("source"), ensure_ascii=False))}</span></li>'
        for u in result["unresolved"]
    ) or "<li>无</li>"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>PCB 订单要求清单 · {esc(result['order_id'])}</title>
<style>
:root {{ --ink:#10233a; --copper:#b4894b; --paper:#f7f4ec; --red:#a63d3d; --green:#2f7d5b; }}
*{{box-sizing:border-box}} body{{margin:0;background:var(--paper);color:var(--ink);font-family:"Noto Sans SC","Microsoft YaHei",sans-serif;line-height:1.6}}
.wrap{{max-width:1200px;margin:0 auto;padding:32px 24px 60px}} h1{{font-size:26px;margin:0 0 6px}} .sub{{color:#6b7782;margin-bottom:22px}}
.summary{{display:flex;gap:12px;flex-wrap:wrap;margin:18px 0 24px}} .pill{{background:#fff;border:1px solid #dcd4c4;padding:9px 13px;border-radius:3px;font-size:13px}}
table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #dcd4c4}} th{{text-align:left;background:#10233a;color:#f7f4ec;padding:9px 10px;font-size:12px;letter-spacing:.04em}}
td{{vertical-align:top;border-top:1px solid #e7e0d2;padding:11px 10px;font-size:13px}} td.value{{font-weight:600}} tr.conflict{{background:#fff4ef}} tr.conflict td:nth-child(3){{color:var(--red);font-weight:600}}
tr.review{{background:#fffdf3}} .src{{margin-bottom:8px;padding-left:8px;border-left:2px solid #d9cfbb}} .q{{white-space:pre-wrap}} .s{{color:#7c8791;font-size:11px;margin-top:2px}}
.cv{{font-size:11px;color:#7c8791;margin-top:4px}} .muted{{color:#7c8791;font-size:11px}} h2{{font-size:18px;margin:28px 0 10px}} ul{{background:#fff;border:1px solid #dcd4c4;padding:14px 34px;margin:0}}
</style></head><body><div class="wrap">
<h1>PCB 订单要求清单 · {esc(result['order_id'])}</h1><div class="sub">每条保留原文摘录、出处与置信状态；冲突不会被自动合并。</div>
<div class="summary"><div class="pill">要求项 {result['summary']['total_requirements']}</div><div class="pill">冲突 {result['summary']['conflicts']}</div><div class="pill">未解决冲突 {result['summary']['unresolved_conflicts']}</div><div class="pill">需人工复核 {result['summary']['needs_review']}</div><div class="pill">未提及 {result['summary']['missing_count']}</div></div>
<table><thead><tr><th>要求项</th><th>最终取值</th><th>状态</th><th>冲突</th><th>出处 / 原文</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<h2>未提及（常见要求项）</h2><ul>{missing}</ul>
<h2>未能归类的条目</h2><ul>{unresolved}</ul>
</div></body></html>"""


def write_csv(result: dict[str, Any], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["order_id", "item", "value", "status", "conflict", "resolved_by_precedence", "sources"])
        for r in result["requirements"]:
            w.writerow([
                result["order_id"], r["item"], r["value"] or "", r["status"],
                str(r["conflict"]).lower(), str(r["resolved_by_precedence"]).lower(),
                " | ".join(f'{s.get("quote")} [{json.dumps(s.get("source"), ensure_ascii=False)}]' for s in r["sources"]),
            ])
        for item in result["missing"]:
            w.writerow([result["order_id"], item, "", "missing", "", "", ""])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Merge PCB order requirement entries and flag conflicts.")
    p.add_argument("input", help="JSON file with extracted entries (object or list)")
    p.add_argument("--output", "-o", help="Output JSON (default: <input>.requirements.json)")
    p.add_argument("--html", help="Write HTML comparison page")
    p.add_argument("--csv", help="Write CSV/Excel-compatible CSV")
    args = p.parse_args(argv)
    src = Path(args.input)
    data = json.loads(src.read_text(encoding="utf-8-sig"))
    order_id, extracted, unresolved = extract_entries(data)
    result = merge_order(order_id, extracted, unresolved)
    out = Path(args.output) if args.output else src.with_name(src.stem + ".requirements.json")
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.html:
        Path(args.html).write_text(render_html(result), encoding="utf-8")
    if args.csv:
        write_csv(result, Path(args.csv))
    print(f"{order_id}: requirements={len(result['requirements'])} conflicts={result['summary']['conflicts']} needs_review={result['summary']['needs_review']} missing={result['summary']['missing_count']} unresolved={len(result['unresolved'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
