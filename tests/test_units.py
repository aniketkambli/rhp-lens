"""Tests that need no database, models or API."""

from rhplens.answer import NOT_FOUND, check_citations
from rhplens.parse import FRONT, find_sections
from rhplens.retrieve import Passage, rrf


def page(*lines):
    return "\n".join(lines) + "\n" + "body text " * 50


def test_sections_found_in_order_and_toc_skipped():
    pages = [
        page("RED HERRING PROSPECTUS", "Carlsberg India Limited"),
        page("TABLE OF CONTENTS", "RISK FACTORS ..... 30", "OBJECTS OF THE OFFER ..... 90"),
        page("SECTION II: RISK FACTORS", "RISK FACTORS"),
        page("more risks"),
        page("OBJECTS OF THE OFFER"),
        page("RISK FACTORS"),  # a later page that repeats an earlier heading is not a new chapter
        page("OUTSTANDING LITIGATION AND MATERIAL DEVELOPMENTS"),
    ]
    sections = find_sections(pages)
    assert [(s.name, s.start_page, s.end_page) for s in sections] == [
        (FRONT, 1, 2),
        ("Risk Factors", 3, 4),
        ("Objects of the Offer", 5, 6),
        ("Outstanding Litigation and Material Developments", 7, 7),
    ]


def test_heading_variants_and_curly_apostrophe():
    pages = [page("MANAGEMENT’S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION AND RESULTS OF OPERATIONS")]
    assert find_sections(pages)[0].name == "Management's Discussion and Analysis"


def test_citation_check():
    text = "The fresh issue is ₹1,200 million [1]. The offer for sale is ₹800 million [2][9]. The company was founded long ago in Bengaluru."
    cited, invalid, uncited = check_citations(text, 3)
    assert cited == [1, 2]
    assert invalid == [9]
    assert uncited == 1


def test_not_found_sentence_is_not_counted_uncited():
    _, _, uncited = check_citations(NOT_FOUND, 3)
    assert uncited == 0


def test_rrf_rewards_agreement():
    def p(i):
        return Passage(i, "d", "s", 1, 1, "t")

    fused = rrf([p(1), p(2), p(3)], [p(3), p(4), p(1)])
    assert [x.id for x in fused][:2] == [1, 3]


def test_financial_table_parsing():
    from rhplens.financials import _check, number, periods, row_values, unit

    assert number("(1,234.50)") == -1234.5 and number("–") is None and number("9,681.22") == 9681.22
    assert row_values(["9,429.76 7,412.10", "(12.00)", "-"]) == [9429.76, 7412.1, -12.0, None]
    ps = periods("SUMMARY (₹ in million) Particulars September 30, 2026 31 March 2026 March 31, 2025 Fiscal 2024 Note: dated July 1, 2026")
    assert [p["label"] for p in ps][:4] == ["Sep 2026", "FY26", "FY25", "FY24"]
    assert [p["fiscal_year"] for p in ps][:4] == [False, True, True, True]
    assert unit("(All amounts are in ₹ in millions, unless otherwise stated)") == "million"
    assert unit("(₹ in Lakhs)") == "lakh"
    per = [{"key": "a"}, {"key": "b"}]
    found = {
        "total_income": {"values": [100.0, 90.0], "periods": per, "unit": "million"},
        "revenue": {"values": [120.0, 80.0], "periods": per, "unit": "million"},  # above total income: wrong row
        "profit": {"values": [10.0, 9.0], "periods": per, "unit": "million"},
    }
    assert set(_check(found)["rejected"]) == {"revenue"}


def test_mcp_tools():
    """Needs the dev database with the RHPs ingested; skipped where there is none (CI)."""
    import anyio
    import pytest

    from rhplens import db

    try:
        db.rows("SELECT 1 FROM documents LIMIT 1")
    except Exception:
        pytest.skip("no RHP Lens database")
    from mcp.client import Client

    from rhplens.mcp_server import server

    async def go():
        async with Client(server) as c:
            ipos = (await c.call_tool("list_ipos", {})).structured_content["result"]
            assert len(ipos) >= 9
            flags = (await c.call_tool("get_red_flags", {"doc_id": ipos[0]["id"], "min_severity": "high"})).structured_content["result"]
            assert flags and all(f["severity"] == "high" for a in flags for f in a["flags"])
            assert (await c.call_tool("get_ipo", {"doc_id": "../x"})).is_error

    anyio.run(go)
