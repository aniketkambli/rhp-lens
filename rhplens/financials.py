"""Read the restated financial summary tables from an RHP. No model calls.

Every RHP has a "Summary of Restated Financial Information" section (SEBI ICDR) with a summarised
balance sheet and profit-and-loss statement for the last three fiscal years, and often a stub
period. This finds those pages, reads their tables with PyMuPDF, and picks out revenue, total
income, profit after tax, total equity and borrowings, with the page each number came from.

A number is only kept when it passes checks: one value per period, revenue not above total
income, profit smaller than total income. Anything that fails is reported as not found rather
than guessed, and the page is still linked so a reader can look.

    uv run python -m rhplens.financials           # every PDF in data/raw -> data/financials/
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pymupdf as fitz

HEADING = re.compile(
    r"summary (of )?(the )?(restated )?(consolidated |standalone )?(financial (information|statements)|statements? of)"
    r"|summary of (the )?restated",
    re.I,
)
MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
PERIOD = re.compile(
    rf"(?:({MONTHS})\s+(\d{{1,2}}),?\s+(20\d\d))|(?:(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTHS}),?\s+(20\d\d))|(?:(?:fiscal|fy)\s*'?((?:20)?\d\d)\b)",
    re.I,
)
PREFIX = re.compile(r"^\s*(?:[ivxlc]+[.)]|[a-z][.)]|\d+[.)]|[A-Z][.)])\s+", re.I)
METRICS: dict[str, tuple[str, re.Pattern[str]]] = {
    "revenue": ("Revenue from operations", re.compile(r"^revenue from operations\b", re.I)),
    "total_income": ("Total income", re.compile(r"^total income\b(?!\s*tax)", re.I)),
    "profit": (
        "Profit after tax",
        re.compile(r"^(restated )?(net )?(profit|\(?loss\)?)\s*(/\s*\(?loss\)?\s*)?(after tax|for the (year|period))", re.I),
    ),
    "equity": ("Total equity", re.compile(r"^(total equity|net worth|total shareholders'? (equity|funds))\b", re.I)),
    "borrowings": ("Total borrowings", re.compile(r"^total borrowings\b", re.I)),
}
SHARE_CAPITAL = re.compile(r"^equity share capital\b", re.I)
OTHER_EQUITY = re.compile(r"^other equity\b", re.I)
TO_CRORE = {"lakh": 0.01, "million": 0.1, "crore": 1.0}


def number(cell: str) -> float | None:
    c = cell.strip().replace(",", "").replace("₹", "").strip()
    if c in ("", "-", "–", "—", "Nil", "nil"):
        return None
    neg = c.startswith("(") and c.endswith(")")
    try:
        v = float(c.strip("()"))
    except ValueError:
        return None
    return -v if neg else v


def row_values(cells: list[str]) -> list[float | None]:
    """Numbers in a table row. A cell can hold two numbers when columns merged, and a dash
    stands for zero (kept as None so it can't pass for a real value)."""
    out: list[float | None] = []
    for cell in cells:
        for part in cell.split():
            if re.fullmatch(r"\(?[\d,]+(\.\d+)?\)?|[-–—]", part):
                out.append(number(part) if part not in "-–—" else None)
    return out


def periods(text: str) -> list[dict[str, Any]]:
    """Reporting periods named at the top of a page, in order, without repeats."""
    seen: list[dict[str, Any]] = []
    for m in PERIOD.finditer(re.sub(r"\s+", " ", text[:2500])):
        if m.group(1):
            month, day, year = m.group(1), m.group(2), m.group(3)
        elif m.group(5):
            month, day, year = m.group(5), m.group(4), m.group(6)
        else:
            y = m.group(7)
            month, day, year = "march", "31", y if len(y) == 4 else f"20{y}"
        month = month.lower()
        key = f"{year}-{month}-{int(day)}"
        if key not in [p["key"] for p in seen]:
            full = month == "march" and int(day) == 31
            seen.append({"key": key, "label": f"FY{year[2:]}" if full else f"{month[:3].title()} {year}", "fiscal_year": full})
    return seen


def unit(text: str) -> str | None:
    t = text[:2500].lower()
    for name in ("lakh", "million", "crore"):
        if re.search(rf"in\s*(₹|rs\.?|inr)?\s*{name}|(₹|rs\.?|inr)\s*(in\s*)?{name}|{name}s?\s*\)", t):
            return name
    return None


def find_pages(doc: fitz.Document, limit: int = 160) -> list[int]:
    """0-based pages headed as a summary of restated financial information (not the contents)."""
    out = []
    for i in range(min(limit, doc.page_count)):
        text = doc[i].get_text()
        if len(re.findall(r"\.{5,}", text)) > 5:
            continue
        if HEADING.search(text[:500]):
            out.append(i)
    return out[:10]


def extract(path: Path) -> dict[str, Any]:
    doc = fitz.open(path)
    pages = find_pages(doc)
    found: dict[str, dict[str, Any]] = {}
    parts: dict[str, dict[str, Any]] = {}
    for i in pages:
        page = doc[i]
        text = page.get_text()
        ps = periods(text)
        u = unit(text)
        if not ps or not u:
            continue
        for table in page.find_tables().tables:
            for row in table.extract():
                cells = [c.replace("\n", " ") for c in row if c]
                if not cells:
                    continue
                label = PREFIX.sub("", re.sub(r"\s+", " ", cells[0])).strip(" *:")
                values = row_values(cells[1:])
                # the column headers are the first periods on the page; later dates are in notes
                if not 3 <= len(values) <= len(ps):
                    continue
                cols = ps[: len(values)]
                for key, (_, rx) in METRICS.items():
                    if key not in found and rx.search(label):
                        found[key] = {"label": label, "values": values, "page": i + 1, "periods": cols, "unit": u}
                for key, rx in (("share_capital", SHARE_CAPITAL), ("other_equity", OTHER_EQUITY)):
                    if key not in parts and rx.search(label):
                        parts[key] = {"values": values, "page": i + 1, "periods": cols, "unit": u}

    # no total equity row: share capital + other equity, when both come from the same table layout
    if "equity" not in found and len(parts) == 2 and parts["share_capital"]["periods"] == parts["other_equity"]["periods"]:
        sc, oe = parts["share_capital"], parts["other_equity"]
        found["equity"] = {
            "label": "Equity share capital + other equity",
            "values": [None if a is None and b is None else (a or 0) + (b or 0) for a, b in zip(sc["values"], oe["values"])],
            "page": sc["page"], "periods": sc["periods"], "unit": sc["unit"],
        }

    checks = _check(found)
    metrics = {}
    for key, (name, _) in METRICS.items():
        if key in found and key not in checks["rejected"]:
            f = found[key]
            factor = TO_CRORE[f["unit"]]
            metrics[key] = {
                "name": name,
                "label_in_rhp": f["label"],
                "page": f["page"],
                "unit_in_rhp": f["unit"],
                "points": [
                    {"period": p["label"], "fiscal_year": p["fiscal_year"], "crore": None if v is None else round(v * factor, 2)}
                    for p, v in zip(f["periods"], f["values"])
                ],
            }
    return {
        "doc_id": path.stem,
        "section_pages": [p + 1 for p in pages],
        "metrics": metrics,
        "rejected": checks["rejected"],
        "method": "PyMuPDF table extraction from the Summary of Restated Financial Information; no model calls",
    }


def _check(found: dict[str, dict[str, Any]]) -> dict[str, dict[str, str]]:
    """Reject numbers that contradict each other. Returns {"rejected": {metric: reason}}."""
    rejected: dict[str, str] = {}

    def series(k: str) -> dict[str, float | None]:
        f = found[k]
        return {p["key"]: (None if v is None else v * TO_CRORE[f["unit"]]) for p, v in zip(f["periods"], f["values"])}

    if "total_income" in found:
        ti = series("total_income")
        if "revenue" in found:
            for k, v in series("revenue").items():
                if v is not None and ti.get(k) is not None and v > ti[k] * 1.001:
                    rejected["revenue"] = f"revenue above total income for {k}"
        if "profit" in found:
            for k, v in series("profit").items():
                if v is not None and ti.get(k) and abs(v) > abs(ti[k]):
                    rejected["profit"] = f"profit larger than total income for {k}"
    for k, f in found.items():
        if all(v is None for v in f["values"]):
            rejected[k] = "no values"
    return {"rejected": rejected}


def load(doc_id: str) -> dict[str, Any] | None:
    path = Path(__file__).resolve().parent.parent / "data" / "financials" / f"{doc_id}.json"
    return json.loads(path.read_text()) if path.is_file() else None


def compare_row(doc: dict[str, Any], fin: dict[str, Any] | None) -> dict[str, Any]:
    """One row of the IPO comparison: the latest two full fiscal years from the tables, plus the
    document facts and red-flag counts. Missing numbers stay None."""
    m = (fin or {}).get("metrics", {})

    def fy(key: str, back: int = 0) -> dict[str, Any] | None:
        pts = [p for p in m.get(key, {}).get("points", []) if p["fiscal_year"] and p["crore"] is not None]
        pts.sort(key=lambda p: p["period"], reverse=True)
        return pts[back] if len(pts) > back else None

    rev, rev_prev = fy("revenue"), fy("revenue", 1)
    income = fy("total_income")
    profit = fy("profit")
    top = rev or income
    margin_base = top if top and profit and top["period"] == profit["period"] else None
    equity = next((p for p in m.get("equity", {}).get("points", []) if p["crore"] is not None), None)
    return {
        "id": doc["id"],
        "company": doc["company"],
        "sector": doc.get("sector"),
        "total_offer_size": doc.get("total_offer_size"),
        "counts": doc.get("counts"),
        "fiscal_year": top["period"] if top else None,
        "revenue_label": "Revenue" if rev else ("Total income" if income else None),
        "revenue": top["crore"] if top else None,
        "growth": round((rev["crore"] / rev_prev["crore"] - 1) * 100, 1) if rev and rev_prev and rev_prev["crore"] > 0 else None,
        "profit": profit["crore"] if profit else None,
        "margin": round(profit["crore"] / margin_base["crore"] * 100, 1) if margin_base and margin_base["crore"] else None,
        "equity": equity["crore"] if equity else None,
        "equity_period": equity["period"] if equity else None,
        "pages": sorted({v["page"] for v in m.values()}),
    }


def main() -> None:
    root = Path(__file__).resolve().parent.parent / "data"
    out = root / "financials"
    out.mkdir(exist_ok=True)
    for pdf in sorted((root / "raw").glob("*.pdf")):
        result = extract(pdf)
        (out / f"{pdf.stem}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
        got = ", ".join(f"{k} (p.{m['page']})" for k, m in result["metrics"].items()) or "nothing"
        print(f"{pdf.stem}: {got}" + (f"; rejected {result['rejected']}" if result["rejected"] else ""))


if __name__ == "__main__":
    main()
