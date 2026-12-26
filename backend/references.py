# references.py — How each source is cited. Code decides it once, so that the writer,
# the checker, the reviser and the citation guard all use the same in-text citations
# and reference entries, and none of them has to guess an author from a URL.

import os
import re
from urllib.parse import urlsplit

_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"]
_MLA_MONTHS = ["Jan.", "Feb.", "Mar.", "Apr.", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]
_TWO_PART_SUFFIXES = {"co", "com", "org", "net", "gov", "ac", "edu", "ltd", "nic"}
FOOTNOTE_STYLES = ("chicago", "hbs")
AUTHOR_DATE_STYLES = ("apa7", "apa6", "harvard", "harv", "mla")


def _plain(text: str, limit: int = 150) -> str:
    """Scraped text made safe to put in a prompt attribute or a reference list."""
    text = re.sub(r"[<>\"`\[\]{}]", "", text or "")
    return re.sub(r"\s+", " ", text).strip()[:limit].strip()


def _label(text: str, *, digits: bool) -> str:
    """The author part of an in-text citation: no brackets, commas, semicolons or ampersands."""
    text = re.sub(r"[(),;&]", " ", _plain(text, 80))
    if not digits:
        text = re.sub(r"\d", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .-–:")
    return text[:1].upper() + text[1:]  # an author starts with a capital, an aside does not


def _date(raw: str) -> tuple[str, int | None, int | None]:
    """(year or "n.d.", month, day) from an ISO-like date."""
    m = re.search(r"\b((?:19|20)\d{2})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", raw or "")
    if not m:
        return "n.d.", None, None
    month = int(m[2]) if m[2] and 1 <= int(m[2]) <= 12 else None
    day = int(m[3]) if month and m[3] and 1 <= int(m[3]) <= 31 else None
    return m[1], month, day


def _site_from_host(url: str) -> str:
    labels = [p for p in (urlsplit(url).hostname or "").lower().split(".") if p and p != "www"]
    if len(labels) < 2:
        return labels[0].capitalize() if labels else ""
    core = labels[-3] if len(labels) >= 3 and labels[-2] in _TWO_PART_SUFFIXES else labels[-2]
    return core.capitalize()


def _person(author: str) -> tuple[str, str, str] | None:
    """(surname, initials, given names) when `author` looks like one person's name, else None."""
    words = author.split()
    if not 2 <= len(words) <= 4 or not all(re.fullmatch(r"[A-Z][a-zA-Z'’.-]*", w) for w in words):
        return None
    if any(w.lower().strip(".") in {"news", "times", "team", "staff", "bureau", "desk", "ltd", "inc", "limited",
                                    "media", "group", "press", "editor", "editors", "reporter"} for w in words):
        return None
    return words[-1], " ".join(f"{w[0]}." for w in words[:-1]), " ".join(words[:-1])


def _describe(source: dict) -> dict:
    """Author-independent facts about a source: label, year, date parts, title, site, url."""
    kind = source.get("kind")
    if kind == "brief":
        return {"label": "Case brief", "year": "n.d.", "month": None, "day": None,
                "title": "Case brief written by the user", "site": "", "url": "", "person": None, "kind": kind}
    if kind == "document":
        name = _plain(source.get("title", ""), 120)
        stem = os.path.splitext(name)[0].replace("_", " ").replace("-", " ").strip() or "Document"
        year, _, _ = _date(stem)
        label = re.sub(r"\b(?:19|20)\d{2}\b", " ", stem) if year != "n.d." else stem
        return {"label": label, "year": year, "month": None, "day": None, "title": name or stem,
                "site": "", "url": "", "person": None, "kind": kind}
    url = _plain(source.get("permalink") or source.get("url") or "", 300)
    title = _plain(source.get("page_title") or "", 150)
    site = _plain(source.get("site") or "", 80) or _site_from_host(source.get("url") or url)
    year, month, day = _date(source.get("date") or "")
    person = _person(_plain(source.get("author") or "", 80))
    if site == "Wikipedia" and title:
        label = title  # APA, Harvard and MLA put the title first when a work has no author
    elif person:
        label = person[0]
    else:
        label = site or title or "Web page"
    return {"label": label, "year": year, "month": month, "day": day, "title": title or site or url,
            "site": site, "url": url, "person": person, "kind": kind}


def _reference(d: dict, style: str) -> str:
    """The reference entry (or, for footnote styles, the note) of one source."""
    year, month, day = d["year"], d["month"], d["day"]
    title, site, url, person, label = d["title"], d["site"], d["url"], d["person"], d["label"]
    site = "" if site == title else site
    wiki = site == "Wikipedia"

    if style in ("apa7", "apa6"):
        when = year if not month else f"{year}, {_MONTHS[month - 1]}" + (f" {day}" if day else "")
        link = (f"Retrieved from {url}" if style == "apa6" else url) if url else ""
        if d["kind"] == "brief":
            return f"Case brief. ({when}). {title} [Unpublished brief]."
        if d["kind"] == "document":
            return f"{label}. ({when}). {title} [Unpublished document]."
        if wiki:
            return f"{title}. ({when}). In Wikipedia. {link}".strip()
        if person:
            return " ".join(p for p in (f"{person[0]}, {person[1]} ({when}). {title}.",
                                        f"{site}." if site else "", link) if p)
        return " ".join(p for p in (f"{label}. ({when}).", f"{title}." if title != label else "", link) if p)

    if style in ("harvard", "harv"):
        where = f" Available at: {url}." if url else ""
        if d["kind"] == "brief":
            return f"Case brief ({year}) {title}. Unpublished."
        if d["kind"] == "document":
            return f"{label} ({year}) {title}. Unpublished document."
        if wiki:
            return f"{title} ({year}) Wikipedia.{where}"
        if person:
            return f"{person[0]}, {person[1]} ({year}) {title}." + (f" {site}." if site else "") + where
        return f"{label} ({year})" + (f" {title}." if title != label else "") + where

    if year == "n.d.":
        when = ""
    elif style == "mla":
        when = (f"{day} " if day and month else "") + (f"{_MLA_MONTHS[month - 1]} " if month else "") + year
    else:
        when = (f"{_MONTHS[month - 1]} " if month else "") + (f"{day}, " if day and month else "") + year

    if style == "mla":
        if d["kind"] == "brief":
            return "Case brief. Provided by the user."
        if d["kind"] == "document":
            return f"{label}. {title}. Unpublished document" + (f", {year}." if when else ".")
        author = f"{person[0]}, {person[2]}. " if person else ""
        tail = ", ".join(p for p in (site, when, url) if p)
        return f'{author}"{title}."' + (f" {tail}." if tail else "")

    # Footnote styles (the note) and the plain source list.
    if d["kind"] == "brief":
        return "Case brief written by the user, unpublished."
    if d["kind"] == "document":
        return f"{title}, unpublished document" + (f", {year}." if when else ".")
    who = f"{person[2]} {person[0]}, " if person else ""
    named = f'"{title},"' if style in FOOTNOTE_STYLES else f"{title},"
    tail = ", ".join(p for p in (site, when, url) if p)
    return f"{who}{named} {tail}.".replace(",.", ".").replace(', ".', '."') if tail else f"{who}{title}."


def citation_keys(sources: list[dict], style: str) -> dict[str, dict]:
    """
    {source id: {label, in_text, reference}} for every source that may be cited.
    Library examples are never cited. For footnote styles `in_text` is "" and
    `reference` is the note; for styles without in-text citations both may be "".
    """
    described = {s["id"]: _describe(s) for s in sources if s.get("kind") in ("brief", "document", "web")}
    # Two sources must never share a citation: fall back to their titles.
    seen: dict[tuple, list[str]] = {}
    for sid, d in described.items():
        seen.setdefault((d["label"].lower(), d["year"]), []).append(sid)
    for ids in seen.values():
        if len(ids) > 1:
            for sid in ids:
                d = described[sid]
                if d["title"] and d["title"] != d["label"]:
                    d["label"] = " ".join(d["title"].split()[:6])

    keys = {}
    digits = style in ("apa7", "apa6")
    for sid, d in described.items():
        label = _label(d["label"], digits=digits) or "Source"
        d = {**d, "label": label}
        if style in ("apa7", "apa6"):
            in_text = f"({label}, {d['year']})"
        elif style in ("harvard", "harv"):
            in_text = f"({label} {d['year']})"
        elif style == "mla":
            in_text = f"({label})"
        else:
            in_text = ""
        reference = "" if style == "none" else _reference(d, style)
        keys[sid] = {"label": label, "in_text": in_text, "reference": reference}
    return keys
