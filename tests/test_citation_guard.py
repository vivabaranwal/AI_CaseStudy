import pytest

from backend import citation_guard
from backend.citation_checks import check_style
from tests.test_references import SOURCES, case, keys



def test_invented_author_from_a_source_is_pointed_to_that_source():
    k = keys("apa7")
    text = case("apa7", [" (Zomato, 2026)"], [k["S1"]["reference"]]).replace(
        "THEMES\nZomato grew quickly (Zomato, 2026).", "THEMES\nZomato raised funds in 2021 (Singh, n.d.).")
    assert any(i["claim"] == "(Singh, n.d.)" for i in check_style(text, "apa7"))
    fixed, changes = citation_guard.enforce(text, "apa7", SOURCES, k)
    assert "Singh" not in fixed and "raised funds in 2021 (Zomato, 2026)." in fixed
    assert changes == [{"claim": "(Singh, n.d.)", "source": "S1", "replacement": "(Zomato, 2026)"}]
    assert check_style(fixed, "apa7") == []


def test_invented_citation_is_pointed_to_the_source_the_sentence_uses_and_listed():
    k = keys("apa7")
    text = case("apa7", [" (Zomato, 2026)"], [k["S1"]["reference"]]).replace(
        "RESULTS\nZomato grew quickly (Zomato, 2026).",
        "RESULTS\nZomato acquired Blinkit in an all-stock deal (Ghost, 2021; Zomato, 2026).")
    fixed, changes = citation_guard.enforce(text, "apa7", SOURCES, k)
    assert "all-stock deal (Blinkit, 2026; Zomato, 2026)." in fixed
    assert fixed.rstrip().endswith(k["S2"]["reference"])
    assert check_style(fixed, "apa7") == []
    issues = citation_guard.as_issues(changes)
    assert issues[0]["fixed"] and "replaced it with (Blinkit, 2026)" in issues[0]["detail"]


def test_invented_citation_is_removed_when_no_source_fits():
    k = keys("apa7")
    text = case("apa7", [" (Zomato, 2026)"], [k["S1"]["reference"]]).replace(
        "INTERVENTION\nZomato grew quickly (Zomato, 2026).",
        "INTERVENTION\nZomato grew quickly (Zomato, 2026). Penguins migrate across glaciers (Nobody, 2020).")
    fixed, changes = citation_guard.enforce(text, "apa7", SOURCES, k)
    assert "Penguins migrate across glaciers." in fixed and "Nobody" not in fixed
    [issue] = citation_guard.as_issues(changes)
    assert not issue["fixed"] and issue["severity"] == "medium" and "removed" in issue["detail"]


def test_a_provided_source_missing_from_the_list_gets_its_entry():
    k = keys("harvard")
    text = case("harvard", [" (Zomato 2026)", " (Rao 2024)"], [k["S1"]["reference"]])
    fixed, changes = citation_guard.enforce(text, "harvard", SOURCES, k)
    assert k["S3"]["reference"] in fixed and check_style(fixed, "harvard") == []
    assert citation_guard.as_issues(changes)[0]["problem"] == "missing_citation"


def test_orphan_footnote_gets_a_note_for_the_source_it_uses():
    k = keys("chicago")
    text = case("chicago", ["¹"], [f"1. {k['S1']['reference']}"]).replace(
        "RESULTS\nZomato grew quickly¹.", "RESULTS\nZomato acquired Blinkit in an all-stock deal².")
    fixed, changes = citation_guard.enforce(text, "chicago", SOURCES, k)
    assert f"2. {k['S2']['reference']}" in fixed and check_style(fixed, "chicago") == []
    assert changes[0]["claim"] == "Footnote 2" and changes[0]["source"] == "S2"


def test_correct_text_and_unrelated_brackets_are_left_alone():
    k = keys("apa7")
    text = case("apa7", [" (Zomato, 2026)"], [k["S1"]["reference"]]).replace(
        "THEMES\nZomato grew quickly", "THEMES\nBlinkit (formerly Grofers) grew in March (March 2023) quickly")
    assert citation_guard.enforce(text, "apa7", SOURCES, k) == (text, [])


def test_styles_without_author_date_citations_are_not_changed():
    text = "BACKGROUND\nZomato grew (Ghost 12).\n\nWORKS CITED\nGhost."
    assert citation_guard.enforce(text, "mla", SOURCES, keys("mla")) == (text, [])
    assert citation_guard.enforce(text, "general", SOURCES, keys("general")) == (text, [])
