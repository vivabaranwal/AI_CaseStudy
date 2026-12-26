# citation_guard.py — Makes sure every citation points to a source the user gave.
#
# Runs on the draft and again on the rewrite, without an LLM. An in-text citation
# that matches neither the reference list nor a provided source was made up: it is
# pointed to the provided source the sentence draws on, or removed when no source
# fits. A provided source that is cited but missing from the list gets its entry.

import re

from .citation_checks import (
    _APA, _HARVARD, _PARENTHESES, _REFERENCE_HEADING, _SUPERSCRIPT, _entries, _first_word, _listed,
    looks_like_author,
)
from .citation_formats import SECTION_STRUCTURES
from .references import FOOTNOTE_STYLES

_STOPWORDS = set("""about above after again against also among because been before being below between
both could does doing down during each even every from further have having here into just more most
much only other over same should some such than that their them then there these they this those
through under until very were what when where which while will with within would year years company
""".split())
_CITATION = re.compile(r"([ \t]?)" + _PARENTHESES.pattern)
_FOOTNOTE = re.compile(rf"[{_SUPERSCRIPT}]+|\[\^?(\d{{1,3}})\]")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z'-]{3,}", text.lower()) if w not in _STOPWORDS}


def _sentence(text: str, start: int, end: int) -> str:
    left = max(text.rfind(c, 0, start) for c in ".!?\n") + 1
    rights = [i for i in (text.find(c, end) for c in ".!?\n") if i != -1]
    return text[left:min(rights) if rights else len(text)]


def _best_source(author: str, sentence: str, keys: dict, texts: dict) -> str | None:
    """The provided source a made-up citation most likely stands for, or None.
    First the source whose text names the cited author (the writer took the name
    from it), then the source that shares the most words with the sentence."""
    word = _first_word(author)
    if word:
        counts = {sid: len(re.findall(rf"\b{re.escape(word)}\b", texts[sid].lower())) for sid in keys}
        named = max(counts, key=counts.get, default=None)
        if named and counts[named]:
            return named
    wanted = _words(re.sub(r"\([^()]*\)", " ", sentence))
    if len(wanted) < 2:
        return None
    scores = {sid: len(wanted & _words(texts[sid])) for sid in keys}
    best = max(scores, key=scores.get, default=None)
    if best is None or scores[best] < 2 or scores[best] < 0.4 * len(wanted):
        return None
    return best


def _split(text: str):
    """(body, heading, references); heading and references are "" without a list."""
    last = None
    for last in _REFERENCE_HEADING.finditer(text):
        pass
    if last is None:
        return text, "", ""
    return text[:last.start()], text[last.start():last.end()], text[last.end():]


def _with_entries(body: str, heading: str, references: str, new: list[str], style: str) -> str:
    if not new:
        return body + heading + references
    if not heading:
        last = (SECTION_STRUCTURES.get(style) or ["REFERENCES"])[-1]
        return body.rstrip() + f"\n\n{last}\n" + "\n".join(new)
    return body + heading + references.rstrip() + "\n" + "\n".join(new) + "\n"


def _author_date(text: str, style: str, keys: dict, texts: dict):
    pattern = _HARVARD if style in ("harvard", "harv") else _APA
    body, heading, references = _split(text)
    entries = _entries(references)
    by_label = {k["label"].lower(): sid for sid, k in keys.items()}
    first_words = [_first_word(k["label"]) for k in keys.values()]
    by_word = {_first_word(k["label"]): sid for sid, k in keys.items()
               if _first_word(k["label"]) and first_words.count(_first_word(k["label"])) == 1}
    changes, needed = [], []

    def fix(m: re.Match) -> str:
        space, parts, kept = m.group(1), m.group(2).split(";"), []
        for part in parts:
            cite = part.strip()
            match = pattern.match(cite)
            if not match or not looks_like_author(match["author"]) or _listed(match["author"], entries):
                kept.append(cite)
                continue
            author = match["author"].strip()
            sid = by_label.get(author.lower()) or by_word.get(_first_word(author))
            if sid:  # a provided source, missing from the list
                needed.append(sid)
                kept.append(cite)
                continue
            sid = _best_source(match["author"], _sentence(body, m.start(), m.end()), keys, texts)
            if sid:
                needed.append(sid)
                kept.append(keys[sid]["in_text"][1:-1])
            changes.append({"claim": f"({cite})", "source": sid, "replacement": keys[sid]["in_text"] if sid else ""})
        kept = list(dict.fromkeys(kept))
        # A citation removed whole takes the space before it along.
        return space + "(" + "; ".join(kept) + ")" if kept else ""

    new_body = _CITATION.sub(fix, body)
    add = []
    for sid in dict.fromkeys(needed):
        if not _listed(keys[sid]["label"], entries + add) and keys[sid]["reference"]:
            add.append(keys[sid]["reference"])
            if not any(c["source"] == sid for c in changes):
                changes.append({"claim": keys[sid]["in_text"], "source": sid, "replacement": keys[sid]["in_text"],
                                "added_entry": True})
    return _with_entries(new_body, heading, references, add, style), changes


def _footnotes(text: str, style: str, keys: dict, texts: dict):
    body, heading, references = _split(text)
    entries = _entries(references)
    notes = {int(m.group(1)) for e in entries if (m := re.match(r"\[?\^?(\d{1,3})[\].):]?\s", e))}
    notes |= {int("".join(str(_SUPERSCRIPT.index(c)) for c in m.group(0)))
              for e in entries if (m := re.match(f"[{_SUPERSCRIPT}]+", e))}

    def number(m: re.Match) -> int:
        return int(m.group(1)) if m.group(1) else int("".join(str(_SUPERSCRIPT.index(c)) for c in m.group(0)))

    orphans: dict[int, str | None] = {}
    for m in _FOOTNOTE.finditer(body):
        n = number(m)
        if n not in notes and n not in orphans:
            orphans[n] = _best_source("", _sentence(body, m.start(), m.end()), keys, texts)
    if not orphans:
        return text, []
    removed = {n for n, sid in orphans.items() if sid is None}
    new_body = _FOOTNOTE.sub(lambda m: "" if number(m) in removed else m.group(0), body)
    add = [f"{n}. {keys[sid]['reference']}" for n, sid in sorted(orphans.items()) if sid]
    changes = [{"claim": f"Footnote {n}", "source": sid, "footnote": True,
                "replacement": keys[sid]["reference"] if sid else ""} for n, sid in sorted(orphans.items())]
    return _with_entries(new_body, heading, references, add, style), changes


def enforce(text: str, style: str, sources: list[dict], keys: dict) -> tuple[str, list[dict]]:
    """
    (text, changes). Each change is {claim, source, replacement}: the citation as
    written, the id of the provided source it now points to (None if removed), and
    what replaced it. MLA's "(Author page)" looks like any aside in brackets, so
    only the citation checks look at it.
    """
    keys = {sid: k for sid, k in keys.items() if k["reference"]}
    if not keys or style not in ("apa7", "apa6", "harvard", "harv", *FOOTNOTE_STYLES):
        return text, []
    texts = {s["id"]: f"{s.get('title', '')} {s.get('text', '')}" for s in sources if s["id"] in keys}
    if style in FOOTNOTE_STYLES:
        return _footnotes(text, style, keys, texts)
    return _author_date(text, style, keys, texts)


def as_issues(changes: list[dict]) -> list[dict]:
    """The guard's changes, as entries for the check trace."""
    issues = []
    for c in changes:
        if c.get("added_entry"):
            detail = "Cited in the text but missing from the reference list; code added its entry."
            issues.append({"claim": c["claim"], "problem": "missing_citation", "severity": "medium",
                           "detail": detail, "checked_by": "code", "guard": True, "fixed": True})
        elif c.get("footnote"):
            detail = (f"This number had no note; code added one for the provided source this sentence draws on: "
                      f"{c['replacement']} Check that it fits." if c["source"] else
                      "This number had no note and no provided source fits, so code removed it. "
                      "Check whether this sentence is supported.")
            issues.append({"claim": c["claim"], "problem": "wrong_source", "severity": "high" if c["source"] else
                           "medium", "detail": detail, "checked_by": "code", "guard": True, "fixed": bool(c["source"])})
        elif c["source"]:
            detail = (f"Cites a source that was not provided; code replaced it with {c['replacement']}, "
                      "the provided source this sentence draws on. Check that it fits.")
            issues.append({"claim": c["claim"], "problem": "wrong_source", "severity": "high",
                           "detail": detail, "checked_by": "code", "guard": True, "fixed": True})
        else:
            detail = ("Cites a source that was not provided, and no provided source fits, so code removed "
                      "the citation. Check whether this sentence is supported.")
            issues.append({"claim": c["claim"], "problem": "wrong_source", "severity": "medium",
                           "detail": detail, "checked_by": "code", "guard": True, "fixed": False})
    return issues
