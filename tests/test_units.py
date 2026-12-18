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
