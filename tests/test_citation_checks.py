import pytest

from backend.citation_checks import check_style
from backend.citation_formats import SECTION_STRUCTURES


def case(style, cite, *references):
    sections = SECTION_STRUCTURES[style]
    body = "\n\n".join(f"{s}\nSales grew in March {cite}." for s in sections[:-1])
    return f"{body}\n\n{sections[-1]}\n" + "\n".join(references)


GOOD = {
    "apa7": case("apa7", "(Tata Motors, 2023)", "Tata Motors. (2023). Annual report. https://tata.example"),
    "apa6": case("apa6", "(Tata Motors, 2023)", "Tata Motors. (2023). Report. Retrieved from https://tata.example"),
    "harvard": case("harvard", "(Murthy 2021, p.34)", "Murthy, N. (2021) Building Infosys. Bangalore: Infosys Press."),
    "chicago": case("chicago", "¹", '1. Deepinder Goyal, "Strategy," Economic Times, March 2023, 12.'),
    "mla": case("mla", "(Tata 45)", "Tata, Ratan. Leadership at Scale. Penguin India, 2022."),
    "general": case("general", "(March 2023)", "• Company website"),
}
BAD_CITATION = {
    "apa7": "(Tata Motors 2023, p. 4)", "apa6": "(Tata Motors 2023, p. 4)", "harvard": "(Murthy, 2021)",
    "chicago": "(Goyal, 2023)", "mla": "(Tata, 2022)", "general": "(Tata, 2022)",
}


def high(issues):
    return [i for i in issues if i["severity"] == "high"]


@pytest.mark.parametrize("style", GOOD)
def test_correct_text_passes(style):
    assert check_style(GOOD[style], style) == []


@pytest.mark.parametrize("style", GOOD)
def test_citation_in_another_style_is_reported(style):
    text = GOOD[style].replace("Sales grew", f"Costs fell {BAD_CITATION[style]}. Sales grew", 1)
    assert any(BAD_CITATION[style] == i["claim"] for i in high(check_style(text, style)))


@pytest.mark.parametrize("style", [s for s in GOOD if s != "general"])
def test_no_citations_is_reported(style):
    text = case(style, "", "Tata Motors. (2023). Annual report.")
    assert any(i["problem"] == "missing_citation" for i in high(check_style(text, style)))


@pytest.mark.parametrize("style, stray", [
    ("apa7", "(Ghost, 2020)"), ("apa6", "(Ghost, 2020)"), ("harvard", "(Ghost 2020, p.1)"), ("chicago", "²")])
def test_citation_missing_from_the_list_is_reported(style, stray):
    text = GOOD[style].replace("Sales grew", f"Costs fell {stray}. Sales grew", 1)
    assert any(i["problem"] == "wrong_source" for i in high(check_style(text, style)))


@pytest.mark.parametrize("style", GOOD)
def test_missing_section_and_leaked_marker_are_reported(style):
    text = GOOD[style].replace("BACKGROUND\n", "[S1] ", 1)
    details = [i["detail"] for i in high(check_style(text, style))]
    assert "This section is missing." in details
    assert "Internal source marker left in the text." in details


def test_retrieved_from_differs_between_apa_editions():
    assert any("APA 7" in i["detail"] for i in check_style(GOOD["apa6"], "apa7"))
    assert any("APA 6" in i["detail"] for i in check_style(GOOD["apa7"], "apa6"))


@pytest.mark.parametrize("text", ["(March 2023)", "(Q3 FY2024)", "(in 2023)", "(formerly Grofers)", "(CEO)"])
def test_ordinary_parentheses_are_not_citations(text):
    assert check_style(GOOD["apa7"].replace("Sales grew", f"Costs {text} fell. Sales grew", 1), "apa7") == []


def test_markdown_headings_and_paired_citations_are_understood():
    text = GOOD["apa7"].replace("BACKGROUND", "## **BACKGROUND**").replace(
        "(Tata Motors, 2023)", "(Tata Motors, 2023; Tata Motors, 2023, p. 4)", 1)
    assert check_style(text, "apa7") == []


@pytest.mark.parametrize("author", ["Infosys", "Byju's", "Marico", "Decathlon", "Fynd", "India Today"])
def test_authors_that_start_like_a_date_word_are_citations(author):
    text = GOOD["apa7"].replace("Sales grew", f"Costs fell ({author}, 2023). Sales grew", 1)
    assert any(i["claim"] == f"({author}, 2023)" and i["problem"] == "wrong_source" for i in check_style(text, "apa7"))


@pytest.mark.parametrize("aside", ["(founded by Deepinder Goyal, 2008)", "(formerly Grofers, 2013)",
                                   "(about 4,447 crore, 2022)"])
def test_asides_with_a_year_are_not_citations(aside):
    assert check_style(GOOD["apa7"].replace("Sales grew", f"Costs {aside} fell. Sales grew", 1), "apa7") == []
