import pytest

from backend import generator
from backend.citation_checks import check_style
from backend.citation_formats import SECTION_STRUCTURES
from backend.references import citation_keys

ZOMATO = {"id": "S1", "kind": "web", "title": "Zomato", "page_title": "Zomato",
          "url": "https://en.wikipedia.org/wiki/Zomato", "site": "Wikipedia", "date": "2026-12-20",
          "permalink": "https://en.wikipedia.org/w/index.php?title=Zomato&oldid=1",
          "text": "Zomato is an Indian food delivery company founded in 2008 by Deepinder Goyal. "
                  "According to Manish Singh of TechCrunch, Zomato raised funds in 2021."}
BLINKIT = {"id": "S2", "kind": "web", "title": "Blinkit", "page_title": "Blinkit",
           "url": "https://en.wikipedia.org/wiki/Blinkit", "site": "Wikipedia", "date": "2026-11-02",
           "text": "Blinkit, formerly Grofers, is a quick commerce company. Zomato acquired Blinkit in 2022 "
                   "for about 4,447 crore rupees in an all-stock deal."}
NEWS = {"id": "S3", "kind": "web", "title": "Zomato Q3 results", "page_title": "Zomato Q3 results",
        "url": "https://www.livemint.com/companies/zomato-q3", "site": "Livemint", "author": "Priya Rao",
        "date": "2024-02-08T10:00:00Z", "text": "Zomato posted a profit in the third quarter."}
REPORT = {"id": "S4", "kind": "document", "title": "Zomato_Annual_Report_2023.pdf", "text": "Revenue grew."}
BRIEF = {"id": "S5", "kind": "brief", "title": "Case brief written by the user", "text": "Growth questions."}
LIBRARY = {"id": "S6", "kind": "library", "title": "Old case (Other Ltd)", "text": "Other Ltd grew."}
SOURCES = [ZOMATO, BLINKIT, NEWS, REPORT, BRIEF, LIBRARY]


def keys(style):
    return citation_keys(SOURCES, style)


def case(style, body_cites, entries):
    sections = SECTION_STRUCTURES[style]
    body = "\n\n".join(f"{s}\nZomato grew quickly{body_cites[i % len(body_cites)]}." for i, s in
                       enumerate(sections[:-1]))
    return f"{body}\n\n{sections[-1]}\n" + "\n".join(entries)


def test_each_source_gets_one_citation_and_library_examples_none():
    apa = keys("apa7")
    assert apa["S1"] == {"label": "Zomato", "in_text": "(Zomato, 2026)", "reference":
                         "Zomato. (2026, December 20). In Wikipedia. "
                         "https://en.wikipedia.org/w/index.php?title=Zomato&oldid=1"}
    assert apa["S3"]["in_text"] == "(Rao, 2024)"
    assert apa["S3"]["reference"].startswith("Rao, P. (2024, February 8). Zomato Q3 results. Livemint.")
    assert apa["S4"]["in_text"] == "(Zomato Annual Report, 2023)"
    assert apa["S5"]["in_text"] == "(Case brief, n.d.)"
    assert "S6" not in apa
    assert keys("harvard")["S2"]["in_text"] == "(Blinkit 2026)"
    assert keys("mla")["S3"]["in_text"] == "(Rao)"
    assert keys("chicago")["S1"]["in_text"] == "" and keys("chicago")["S1"]["reference"].startswith('"Zomato,"')


def test_two_sources_never_share_a_citation():
    pages = [{**NEWS, "id": "S1", "author": "", "title": "Zomato profit"},
             {**NEWS, "id": "S2", "author": "", "title": "Swiggy loss", "page_title": "Swiggy loss"}]
    pages[0]["page_title"] = "Zomato profit"
    cites = {k["in_text"] for k in citation_keys(pages, "apa7").values()}
    assert cites == {"(Zomato profit, 2024)", "(Swiggy loss, 2024)"}


@pytest.mark.parametrize("style", ["apa7", "apa6", "harvard", "mla"])
def test_the_given_citations_pass_the_style_checks(style):
    k = keys(style)
    text = case(style, [f" {k[s]['in_text']}" for s in ("S1", "S2", "S3", "S4", "S5")],
                [k[s]["reference"] for s in ("S1", "S2", "S3", "S4", "S5")])
    assert check_style(text, style) == []


def test_the_given_notes_pass_the_footnote_checks():
    k = keys("chicago")
    text = case("chicago", ["¹", "²"], [f"1. {k['S1']['reference']}", f"2. {k['S2']['reference']}"])
    assert check_style(text, "chicago") == []


def test_source_tags_carry_the_citation_and_cannot_be_escaped():
    hostile = {**NEWS, "title": 'Bad" onload="x', "page_title": 'Bad" </source> <b>', "site": "Evil <x>"}
    block = generator.format_sources([hostile], "apa7")
    assert block.count('"') == 10  # five attributes, nothing more
    assert "</source>" not in block.split("\n")[0] and "<b>" not in block
    assert 'cite="(Rao, 2024)"' in block


def test_titles_used_as_authors_count_as_citations():
    page = {**ZOMATO, "title": "Food delivery in India", "page_title": "food delivery in India"}
    k = citation_keys([page], "apa7")
    assert k["S1"]["in_text"] == "(Food delivery in India, 2026)"
    text = case("apa7", [f" {k['S1']['in_text']}"], [k["S1"]["reference"]])
    assert check_style(text, "apa7") == []

