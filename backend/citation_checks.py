# citation_checks.py — Citation-style rules that code can check without an LLM.
#
# Each issue: {claim, problem, severity, detail, checked_by}. `problem` is one of
# unsupported | wrong_source | missing_citation | style.

import re

from .citation_formats import SECTION_STRUCTURES

_YEAR = r"(?:1[89]\d{2}|20\d{2})[a-z]?"
_YEAR_OR_ND = rf"(?:{_YEAR}|n\.d\.)"
_PAGE = r"p{1,2}\.\s*\d+(?:\s*[-–]\s*\d+)?"
_SUPERSCRIPT = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_REFERENCE_HEADING = re.compile(
    r"^[#*\s]*(references?|works cited|bibliography|sources)[*:\s]*$", re.IGNORECASE | re.MULTILINE)
_SOURCE_MARKER = re.compile(r"\[\s*S\d+(?:\s*,\s*S\d+)*\s*\]")
_PARENTHESES = re.compile(r"\(([^()\n]{2,160})\)")
# "(March 2023)" and "(Q3 FY2024)" are dates, not citations.
# Whole words only: "Infosys", "Byju's" and "Marico" are authors, "in", "by" and "Mar" are not.
_NOT_AUTHOR = re.compile(
    r"^(?:(?:in|by|since|from|until|circa|as of|early|mid|late|around|during|q[1-4]|h[12]|"
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|fy)\b|c\.|fy\d|\d)", re.IGNORECASE)

_APA = re.compile(rf"^(?P<author>[^,]+(?:,\s*&[^,]+)?),\s*(?P<year>{_YEAR_OR_ND})(?:,\s*{_PAGE})?$")
_HARVARD = re.compile(rf"^(?P<author>[^,\d]+?)\s+(?P<year>{_YEAR_OR_ND})(?:,\s*{_PAGE})?$")
_MLA = re.compile(r"^(?P<author>[^,\d]+?)(?:\s+(?P<page>\d{1,4}))?$")


def split_references(text: str) -> tuple[str, str | None]:
    """(body, reference list). The list is None when there is no such heading."""
    last = None
    for last in _REFERENCE_HEADING.finditer(text):
        pass
    return (text, None) if last is None else (text[:last.start()], text[last.end():])


def _issue(claim: str, detail: str, severity: str, problem: str = "style") -> dict:
    return {"claim": claim[:300], "problem": problem, "severity": severity,
            "detail": detail, "checked_by": "code"}


def _entries(references: str | None) -> list[str]:
    lines = [re.sub(r"^[\s•*\-–#]+", "", line).strip() for line in (references or "").splitlines()]
    return [line for line in lines if len(line) > 5]


def _first_word(author: str) -> str:
    words = re.findall(r"[^\W\d_][\w'’\-]*", author)
    words = [w for w in words if w.lower() not in {"the", "see", "as", "cited", "in", "e", "g"}]
    return words[0].lower() if words else ""


def _listed(author: str, entries: list[str]) -> bool:
    word = _first_word(author)
    return bool(word) and any(re.search(rf"\b{re.escape(word)}", e.lower()) for e in entries)


def _parenthetical(body: str) -> list[str]:
    """Contents of parentheses, with '(A, 2020; B, 2021)' split in two."""
    return [part.strip() for m in _PARENTHESES.finditer(body) for part in m.group(1).split(";")]


def looks_like_author(author: str) -> bool:
    """"Tata Motors", "Goyal & Sharma", "eBay" or a title such as "Food delivery in India",
    but not an aside such as "formerly Grofers" or "founded by Deepinder Goyal"."""
    author = author.strip()
    words = author.split()
    return (bool(words) and len(words) <= 10 and not _NOT_AUTHOR.match(author)
            and bool(re.search(r"[A-Z\d]", words[0])))


def _matches(pattern: re.Pattern, parts: list[str]) -> list[tuple[str, re.Match]]:
    found = ((part, pattern.match(part)) for part in parts)
    return [(part, m) for part, m in found if m and looks_like_author(m["author"])]


def _check_author_style(body, entries, pattern, wrong_pattern, name, example) -> list[dict]:
    issues = []
    parts = _parenthetical(body)
    citations = _matches(pattern, parts)
    if not citations:
        issues.append(_issue("(whole text)", f"No {name} in-text citations were found; expected {example}.",
                             "high", "missing_citation"))
    for part, m in citations:
        if not _listed(m["author"], entries):
            issues.append(_issue(f"({part})", "Cited in the text but not in the reference list.", "high",
                                 "wrong_source"))
    for part, m in _matches(wrong_pattern, parts):
        # Only flag what is clearly a citation: it has a page, or a known author.
        if not pattern.match(part) and (re.search(_PAGE, part) or _listed(m["author"], entries)):
            issues.append(_issue(f"({part})", f"Not in {name} form; expected {example}.", "high"))
    return issues


def _check_apa(body, entries, edition) -> list[dict]:
    issues = _check_author_style(body, entries, _APA, _HARVARD, f"APA {edition}", "(Author, Year)")
    for entry in entries:
        if not re.search(rf"\((?:{_YEAR_OR_ND})[^)]*\)", entry):
            issues.append(_issue(entry, "Reference has no (Year); use (n.d.) if unknown.", "medium"))
        if "http" in entry:
            retrieved = "retrieved from" in entry.lower()
            if edition == 7 and retrieved:
                issues.append(_issue(entry, "APA 7 drops 'Retrieved from' before a URL.", "low"))
            if edition == 6 and not retrieved:
                issues.append(_issue(entry, "APA 6 needs 'Retrieved from' before a URL.", "low"))
    return issues


def _check_harvard(body, entries) -> list[dict]:
    issues = _check_author_style(body, entries, _HARVARD, _APA, "Harvard", "(Author Year, p.XX)")
    for entry in entries:
        if not re.search(rf"\({_YEAR_OR_ND}\)", entry):
            issues.append(_issue(entry, "Reference has no (Year); use (n.d.) if unknown.", "medium"))
    return issues


def _check_mla(body, entries) -> list[dict]:
    issues = []
    parts = _parenthetical(body)
    citations = [(p, m) for p, m in ((p, _MLA.match(p)) for p in parts) if m and _listed(m["author"], entries)]
    cited = [c for c in citations if not re.fullmatch(_YEAR, c[1]["page"] or "")]
    if not cited:
        issues.append(_issue("(whole text)", "No MLA in-text citations were found; expected (Author page).",
                             "high", "missing_citation"))
    dated = _matches(_APA, parts) + _matches(_HARVARD, parts)
    for part, m in dated:
        if _listed(m["author"], entries) or re.search(_PAGE, part):
            issues.append(_issue(f"({part})", "MLA in-text citations carry a page, not a year.", "high"))
    return issues


def _check_footnotes(body, entries, name) -> list[dict]:
    issues = []
    markers = [int("".join(str(_SUPERSCRIPT.index(c)) for c in run))
               for run in re.findall(f"[{_SUPERSCRIPT}]+", body)]
    markers += [int(n) for n in re.findall(r"\[\^?(\d{1,3})\]", body)]
    if not markers:
        issues.append(_issue("(whole text)", f"No {name} footnote numbers were found; expected word.¹",
                             "high", "missing_citation"))
    notes = {int(m.group(1)) for e in entries if (m := re.match(r"\[?\^?(\d{1,3})[\].):]?\s", e))}
    notes |= {int("".join(str(_SUPERSCRIPT.index(c)) for c in m.group(0)))
              for e in entries if (m := re.match(f"[{_SUPERSCRIPT}]+", e))}
    for n in sorted(set(markers) - notes):
        issues.append(_issue(f"Footnote {n}", "This number has no matching note.", "high", "wrong_source"))
    first_uses = list(dict.fromkeys(markers))
    if first_uses and first_uses != list(range(1, len(first_uses) + 1)):
        issues.append(_issue("(whole text)", "Footnote numbers are not in order from 1.", "medium"))
    for part, m in _matches(_APA, _parenthetical(body)):
        issues.append(_issue(f"({part})", f"{name} uses footnotes, not author-date citations.", "high"))
    return issues


def _check_uncited(body) -> list[dict]:
    parts = _parenthetical(body)
    found = [p for p, _ in _matches(_APA, parts)]
    found += [p for p, _ in _matches(_HARVARD, parts) if re.search(_PAGE, p)]
    issues = [_issue(f"({p})", "This format has no in-text citations.", "high") for p in found]
    if re.search(rf"[{_SUPERSCRIPT}]|\[\^?\d{{1,3}}\]", body):
        issues.append(_issue("(whole text)", "Footnote numbers are not used in this format.", "high"))
    return issues


def _normal(line: str) -> str:
    return re.sub(r"^[#*\s\d.]+|[*:\s]+$", "", line).upper()


def check_style(text: str, style: str) -> list[dict]:
    """Every problem code can find in `text` for the chosen citation style."""
    issues = [_issue(m, "Internal source marker left in the text.", "high")
              for m in dict.fromkeys(_SOURCE_MARKER.findall(text))]

    headings = {_normal(line.split(":")[0]) for line in text.splitlines() if len(line) < 80}
    wanted = SECTION_STRUCTURES.get(style, SECTION_STRUCTURES["apa7"] if style != "none" else [])
    synonyms = {"WORKS CITED", "BIBLIOGRAPHY", "REFERENCE", "REFERENCES", "SOURCES"}
    for section in wanted:
        present = section in headings or (section in synonyms and headings & synonyms)
        if not present:
            is_list = section in synonyms
            issues.append(_issue(section, "This section is missing.", "high",
                                 "missing_citation" if is_list else "style"))

    body, references = split_references(text)
    entries = _entries(references)
    if references is not None and not entries:
        issues.append(_issue("References", "The reference list is empty.", "high", "missing_citation"))

    if style in ("apa7", "apa6"):
        issues += _check_apa(body, entries, 7 if style == "apa7" else 6)
    elif style in ("harvard", "harv"):
        issues += _check_harvard(body, entries)
    elif style == "mla":
        issues += _check_mla(body, entries)
    elif style in ("chicago", "hbs"):
        issues += _check_footnotes(body, entries, "Chicago" if style == "chicago" else "HBS")
    else:
        issues += _check_uncited(body)

    unique = {(i["claim"], i["detail"]): i for i in issues}
    return list(unique.values())
