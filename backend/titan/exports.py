"""Exports of a proposed work order: JSON, CSV (formula-safe) and a printable HTML sheet."""
from __future__ import annotations

import csv
import html
import io
import json


def safe_cell(v) -> str:
    """Neutralises spreadsheet formula injection and strips control characters."""
    s = "" if v is None else str(v)
    s = "".join(ch for ch in s if ch >= " " or ch in "\t").replace("\t", " ")
    return "'" + s if s[:1] in ("=", "+", "-", "@", "|", "%") else s


def _rows(d: dict) -> list[tuple[str, str, str]]:
    b = d["body"]
    w = b.get("window")
    rows: list[tuple[str, str, str]] = [
        ("Document", "Type", d["label"]), ("Document", "Status", d["status"]), ("Document", "Boundary", b.get("boundary", "")),
        ("Document", "Input fingerprint", d["input_hash"]), ("Document", "Prepared by", d.get("created_by_name") or ""),
        ("Request", "Machine", f"{b['machine']['name']} ({b['machine']['key']})"), ("Request", "Shift", b.get("shift", "")),
        ("Request", "Proposed window", f"{w['key']} {w['label']}" if w else "none feasible"),
    ]
    if w:
        rows += [("Request", "Technician", w.get("technician_name") or w.get("technician") or ""),
                 ("Request", "Planned output lost (units)", f"{w['lost_units']:g}"), ("Request", "Planned minutes lost", f"{w['lost_minutes']:g}")]
    for r in b.get("removed_windows", []):
        rows.append(("Removed window", f"{r['key']} {r['label']}", "; ".join(r["reasons"])))
    p = b.get("part")
    if p:
        rows.append(("Spare", p["sku"], f"on hand {p.get('on_hand')}, arrival {p.get('eta') or 'unknown'}"
                     + (f" (was {p['previous_eta']})" if p.get("previous_eta") else "")))
    for g in b.get("missing_telemetry", []):
        rows.append(("Missing telemetry", g["sensor"], f"{g['start']} to {g['end']} ({g['minutes']:g} min, no data)"))
    for a in b.get("anomalies", []):
        rows.append(("Anomaly", a["sensor"], f"from {a['start']}, confirmed {a['confirmed']}, peak score {a['peak']}"))
    for f in b.get("findings", []):
        rows.append(("Finding", f.get("sensor", ""), f.get("statement", "")))
    o = b.get("oee") or {}
    if o.get("status") == "ok":
        rows.append(("OEE", "OEE %", o["oee"]["pct"]))
        for k in ("availability", "performance", "quality"):
            if o.get(k):
                rows.append(("OEE", f"{k} %", o[k]["pct"]))
    elif o:
        rows.append(("OEE", "OEE", f"{o.get('status')}: {'; '.join(o.get('reasons', []))}"))
    for a in d.get("approvals", []):
        state = a["decision"] if a["valid"] else f"{a['decision']} (no longer valid: {a['invalid_reason']})"
        rows.append(("Review", a.get("reviewer_name") or "", f"{state} at {a['created_at']}, fingerprint {a['input_hash']}"))
    for kind, ids in (b.get("evidence") or {}).items():
        rows.append(("Evidence", kind, " ".join(ids)))
    if d.get("notes"):
        rows.append(("Notes", "", d["notes"]))
    return rows


def to_json(d: dict) -> str:
    return json.dumps({"format": "titan.work_order/1", **d}, indent=2, default=str)


def to_csv(d: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["section", "item", "value"])
    for r in _rows(d):
        w.writerow([safe_cell(x) for x in r])
    return buf.getvalue()


def to_html(d: dict) -> str:
    e = html.escape
    body = "".join(f"<tr><th>{e(s)}</th><td>{e(i)}</td><td>{e(v)}</td></tr>" for s, i, v in _rows(d))
    return ("<!doctype html><html lang='en'><meta charset='utf-8'><title>" + e(d["body"]["title"]) + "</title>"
            "<style>body{font:14px/1.5 system-ui,sans-serif;margin:32px;color:#19273a}h1{font-size:22px;margin:0 0 4px}"
            ".tag{display:inline-block;border:2px solid #19273a;padding:2px 10px;font-weight:700;letter-spacing:.08em}"
            "table{border-collapse:collapse;width:100%;margin-top:16px}th,td{border-bottom:1px solid #c9d1dc;padding:6px 8px;text-align:left;"
            "vertical-align:top}th{white-space:nowrap;width:1%}p{max-width:70ch}@media print{body{margin:12mm}}</style>"
            f"<span class='tag'>{e(d['label'])}</span><h1>{e(d['body']['title'])}</h1><p>{e(d['body'].get('boundary', ''))}</p>"
            f"<table><thead><tr><th>Section</th><th>Item</th><th>Value</th></tr></thead><tbody>{body}</tbody></table></html>")
