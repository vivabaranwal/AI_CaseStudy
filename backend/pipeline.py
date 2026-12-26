# pipeline.py — The multi-agent pipeline, as a LangGraph graph:
#
#   retrieve -> draft -> check_citations -> [revise] -> teaching_note
#
# revise runs at most once, and only if a high-severity issue was found.
# At most 4 LLM calls: draft, check_citations, revise, teaching_note.
# After the draft and after revise, code makes every citation point to a source
# that was provided (citation_guard), without another call.

import json
import re
import time
from typing import Callable, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError

from . import citation_guard, config, extraction, generator
from .citation_checks import check_style
from .errors import UserFacingError
from .llm import LLM
from .references import citation_keys
from .retriever import retrieve as search_library
from .scraper import scrape_multiple

STAGES = {
    "retrieve": "Read the sources",
    "draft": "Write the draft",
    "check_citations": "Check claims and citations",
    "revise": "Fix the problems found",
    "teaching_note": "Write the teaching note",
}


class CheckerIssue(BaseModel):
    claim: str = Field(min_length=1)
    problem: Literal["unsupported", "wrong_source", "missing_citation"]
    severity: Literal["high", "medium", "low"]
    detail: str = ""


class State(TypedDict, total=False):
    # input
    company_name: str
    challenge: str
    prefs: dict
    uploads: list[dict]     # [{path, kind, name}]
    urls: list[str]
    want_note: bool
    # filled in by the nodes
    sources: list[dict]     # [{id, kind, title, text}]; web pages also url, page_title, site, author, date
    text: str
    issues: list[dict]      # {claim, problem, severity, detail, checked_by, fixed}
    note: str | None


def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text).lower().strip()


def _cited_after(claim: str, text: str) -> bool:
    """Is there a citation between the claim and the end of its sentence?"""
    _, found, rest = text.partition(claim)
    return bool(found) and bool(re.match(r"[^.\n]{0,150}?(\([^()\n]{2,160}\)|[¹²³⁰-⁹]|\.[¹²³⁰-⁹])", rest))


def _changed(issue: dict, old: str, new: str) -> bool:
    """
    Did the rewrite touch what the AI checker flagged? Code can confirm only that
    the flagged wording is gone, or that a citation now follows it.
    """
    claim = _squash(issue["claim"])
    if not claim or claim not in _squash(old):
        return False
    if claim not in _squash(new):
        return True
    quote = issue["claim"].strip().rstrip(".")
    return issue["problem"] == "missing_citation" and _cited_after(quote, new) and not _cited_after(quote, old)


_CITATION = re.compile(r"\([^()\n]{2,160}\)|\[\d+(?:[,–-]\s*\d+)*\]|[¹²³⁰-⁹]+")


def _stated_word_for_word(claim: str, sources: list[dict]) -> bool:
    """Does a provided source (not a library example) contain the claim's own words?"""
    words = _squash(_CITATION.sub(" ", claim))
    if len(words.split()) < 6:
        return False  # too short to tell a match from a coincidence
    return any(words in _squash(s.get("text", "")) for s in sources if s.get("kind") != "library")


def _short_detail(detail: str, limit: int = 200) -> str:
    """The checker's explanation as one short sentence: never its working-out."""
    detail = " ".join(detail.split())
    first = re.split(r"(?<=[.!?])\s", detail, maxsplit=1)[0]
    if len(first) <= limit:
        return first
    cut = first[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _short(url: str) -> str:
    url = re.sub(r"^https?://(www\.)?", "", url)
    return url if len(url) <= 70 else url[:67] + "..."


def _guard_note(guarded: list[dict]) -> str:
    """What the citation guard changed, for the trace."""
    invented = [i for i in guarded if i["problem"] == "wrong_source"]
    parts = []
    if invented:
        removed = sum(not i["fixed"] for i in invented)
        parts.append(f"code pointed {_count(len(invented) - removed, 'citation')} of sources that were not "
                     f"provided to a provided source" + (f" and removed {removed}" if removed else ""))
    added = len(guarded) - len(invented)
    if added:
        parts.append(f"code added {added} missing reference {'entry' if added == 1 else 'entries'}")
    return "; ".join(parts)


_PROBLEMS = {"unsupported": "unsupported", "unsupported_claim": "unsupported", "not_supported": "unsupported",
             "unverified": "unsupported", "wrong_source": "wrong_source", "wrong_citation": "wrong_source",
             "incorrect_source": "wrong_source", "invented_source": "wrong_source",
             "missing_citation": "missing_citation", "missing": "missing_citation",
             "no_citation": "missing_citation", "uncited": "missing_citation"}
_SEVERITIES = {"high": "high", "critical": "high", "severe": "high", "major": "high", "medium": "medium",
               "moderate": "medium", "low": "low", "minor": "low"}


def _normalised(item):
    """The checker's own wording ("Missing citation", "High") in the schema's terms."""
    if not isinstance(item, dict):
        return item
    word = lambda v: re.sub(r"[\s-]+", "_", str(v).strip().lower()) if v is not None else v
    item = dict(item)
    item["problem"] = _PROBLEMS.get(word(item.get("problem")), item.get("problem"))
    item["severity"] = _SEVERITIES.get(word(item.get("severity")), item.get("severity"))
    if item.get("detail") is None:
        item["detail"] = ""
    return item


def parse_issues(raw: str) -> list[dict]:
    """Validate the checker's JSON. Malformed entries are dropped, never trusted."""
    return read_issues(raw)[0]


def read_issues(raw: str) -> tuple[list[dict], int]:
    """(valid issues, number of entries dropped as malformed) from the checker's JSON."""
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    try:
        data = json.loads(raw)
    except ValueError:
        # Some models put a sentence before or after the JSON object.
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end <= start:
            raise
        data = json.loads(raw[start:end + 1])
    items = data.get("issues") if isinstance(data, dict) else data
    if items is None and isinstance(data, dict) and len(data) == 1:
        items = next(iter(data.values()))
    if not isinstance(items, list):
        raise ValueError("no issue list")
    issues, dropped = [], 0
    for item in items[:25]:
        try:
            issue = CheckerIssue.model_validate(_normalised(item))
        except ValidationError:
            dropped += 1
            continue
        issues.append({"claim": issue.claim[:300], "problem": issue.problem, "severity": issue.severity,
                       "detail": _short_detail(issue.detail), "checked_by": "ai"})
    return issues, dropped


class CasePipeline:
    """One run of the graph for one case study."""

    def __init__(self, on_progress: Callable[[str], None] = lambda stage: None):
        self.llm = LLM()
        self.trace: list[dict] = []
        self._on_progress = on_progress

        graph = StateGraph(State)
        for name in STAGES:
            graph.add_node(name, self._timed(name, getattr(self, f"_{name}")))
        graph.add_edge(START, "retrieve")
        graph.add_edge("retrieve", "draft")
        graph.add_edge("draft", "check_citations")
        graph.add_conditional_edges("check_citations", self._after_check, ["revise", "teaching_note"])
        graph.add_edge("revise", "teaching_note")
        graph.add_edge("teaching_note", END)
        self._graph = graph.compile()

    def run(self, **inputs) -> dict:
        state = self._graph.invoke(inputs)
        if not any(stage["name"] == "revise" for stage in self.trace):
            self.trace.insert(3, {"name": "revise", "label": STAGES["revise"], "status": "skipped",
                                  "duration_ms": 0, "detail": "No serious problems, so no rewrite was needed"})
        issues = state["issues"]
        sources = []
        for s in state["sources"]:
            shown = {k: s[k] for k in ("id", "kind", "title")}
            if s.get("url"):
                shown["url"] = s["url"]
            sources.append(shown)
        return {
            "case_text": state["text"],
            "teaching_note": state.get("note"),
            "trace": {
                "stages": self.trace,
                "issues": issues,
                "issues_found": len(issues),
                "issues_fixed": sum(i["fixed"] for i in issues),
                "llm_calls": self.llm.calls,
                "sources": sources,
            },
        }

    def _timed(self, name: str, node):
        """Record duration and outcome of a node. A node returns (updates, detail[, status])."""
        def wrapped(state: State) -> dict:
            self._on_progress(name)
            started = time.monotonic()
            updates, detail, *status = node(state)
            self.trace.append({"name": name, "label": STAGES[name], "status": status[0] if status else "done",
                               "duration_ms": round((time.monotonic() - started) * 1000), "detail": detail})
            return updates
        return wrapped

    @staticmethod
    def _after_check(state: State) -> str:
        open_high = any(i["severity"] == "high" and not i["fixed"] for i in state["issues"])
        return "revise" if open_high else "teaching_note"

    # ── Nodes ────────────────────────────────────────────────────────────

    def _retrieve(self, state: State):
        found, notes = [], []

        if state["challenge"]:
            found.append({"kind": "brief", "title": "Case brief written by the user", "text": state["challenge"]})

        uploads = state["uploads"]
        for upload in uploads:
            result = extraction.extract(upload["path"], upload["kind"], upload["name"])
            # Documents share the context limit evenly.
            text = result["text"][:config.MAX_DOC_CHARS // len(uploads)]
            found.append({"kind": "document", "title": upload["name"], "text": text})
            notes.append(f"{upload['name']}: {result['note']}" +
                         (" (shortened)" if len(text) < len(result["text"]) else ""))

        pages = scrape_multiple(state["urls"])
        found += [{"kind": "web", "title": p["title"] or p["url"], "page_title": p["title"], "url": p["url"],
                   "site": p["site"], "author": p["author"], "date": p["date"],
                   "permalink": p.get("permalink", ""), "text": p["text"]} for p in pages if p["text"]]
        unread = [p for p in pages if not p["text"]]
        if pages:
            notes.append(f"{len(pages) - len(unread)} of {_count(len(pages), 'link')} read")
        for p in unread:
            notes.append(f"not read: {_short(p['url'])} ({p['error'] or 'no readable text'})")

        try:
            query = state["challenge"] or (found[0]["text"][:500] if found else state["company_name"])
            library = search_library(query)
            found += [{"kind": "library", "title": f"{c['title']} ({c['company']})", "text": c["text"]}
                      for c in library]
            notes.append(f"{_count(len(library), 'similar case')} from the library")
        except Exception as e:
            print(f"[pipeline] library search failed: {type(e).__name__}: {e}")
            notes.append("case library unavailable")

        for number, source in enumerate(found, 1):
            source["id"] = f"S{number}"
        return {"sources": found}, "; ".join(notes), "partial" if unread else "done"

    def _draft(self, state: State):
        try:
            text = self.llm.complete(
                generator.SYSTEM_PROMPT,
                generator.draft_prompt(state["company_name"], state["sources"], state["prefs"]),
                max_tokens=32000, reserve=2 + state["want_note"])
        except UserFacingError:
            if not config.ALLOW_MOCK_FALLBACK:
                raise
            return {"text": generator.mock_case()}, "SAMPLE TEXT: the AI was unavailable (development only)"
        return {"text": text}, f"{len(text.split()):,} words"

    def _guard(self, text: str, state: State) -> tuple[str, list[dict]]:
        """Point citations of sources that were not provided to ones that were (see citation_guard)."""
        style = state["prefs"]["citationStyle"]
        keys = citation_keys(state["sources"], style)
        text, changes = citation_guard.enforce(text, style, state["sources"], keys)
        return text, citation_guard.as_issues(changes)

    def _check_citations(self, state: State):
        text, guarded = self._guard(state["text"], state)
        issues = check_style(text, state["prefs"]["citationStyle"])
        by_code = len(issues)
        status = "done"
        try:
            raw = self.llm.complete(
                generator.VALIDATOR_SYSTEM_PROMPT,
                generator.validator_prompt(state["company_name"], text, state["sources"], state["prefs"]),
                max_tokens=12000, reserve=1 + state["want_note"], json_mode=True, temperature=0.0)
            found, dropped = read_issues(raw)
            # The checker sometimes calls a claim unsupported that a source states word for word.
            backed = [i for i in found if i["problem"] == "unsupported"
                      and _stated_word_for_word(i["claim"], state["sources"])]
            found = [i for i in found if i not in backed]
            issues += found
            detail = f"{len(found)} from the AI checker, {by_code} from the style rules"
            if backed:
                detail += f"; {_count(len(backed), 'checker finding')} left out because a source " \
                          f"states {'it' if len(backed) == 1 else 'them'} word for word"
            if dropped:
                entries = "entry" if dropped == 1 else "entries"
                detail += f"; {dropped} unreadable {entries} from the AI checker left out"
        except (UserFacingError, ValueError) as e:
            print(f"[pipeline] AI checker failed: {type(e).__name__}")
            reason = e.message if isinstance(e, UserFacingError) else "Its answer could not be read."
            detail = f"The AI checker did not run, so claims were not checked. {reason} " \
                     f"{by_code} found by the style rules"
            status = "partial"
        for issue in issues:
            issue["fixed"] = False
        if guarded:
            detail += f"; {_guard_note(guarded)}"
        return {"text": text, "issues": issues + guarded}, detail, status

    def _revise(self, state: State):
        old, issues, style = state["text"], state["issues"], state["prefs"]["citationStyle"]
        try:
            new = self.llm.complete(
                generator.SYSTEM_PROMPT,
                generator.revise_prompt(state["company_name"], old, [i for i in issues if not i["fixed"]],
                                        state["sources"], state["prefs"]),
                max_tokens=32000, reserve=int(state["want_note"]), temperature=0.3)
        except UserFacingError as e:
            return {}, f"The rewrite failed, so the draft was kept. {e.message}", "failed"

        new, guarded = self._guard(new, state)
        after = check_style(new, style)
        high_before = sum(i["checked_by"] == "code" and i["severity"] == "high" and not i.get("guard")
                          for i in issues)
        high_after = sum(i["severity"] == "high" for i in after)
        if len(new) < len(old) * 0.6 or high_after > high_before:
            return {}, "The rewrite was worse than the draft, so the draft was kept", "failed"

        remaining = {(i["claim"], i["detail"]) for i in after}
        known = {(i["claim"], i["detail"]) for i in issues}
        updated = []
        for issue in issues:
            if issue.get("guard"):  # settled by code before the rewrite
                updated.append(issue)
                continue
            if issue["checked_by"] == "code":
                fixed = (issue["claim"], issue["detail"]) not in remaining
            else:
                fixed = _changed(issue, old, new)
            updated.append({**issue, "fixed": fixed})
        updated += [{**i, "fixed": False} for i in after if (i["claim"], i["detail"]) not in known]
        updated += guarded
        done = sum(i["fixed"] for i in updated)
        detail = f"{done} of {_count(len(updated), 'problem')} confirmed changed"
        if guarded:
            detail += f"; {_guard_note(guarded)}"
        return {"text": new, "issues": updated}, detail

    def _teaching_note(self, state: State):
        if not state["want_note"]:
            return {"note": None}, "Not requested", "skipped"
        try:
            note = self.llm.complete(
                generator.TEACHING_NOTE_SYSTEM_PROMPT,
                generator.teaching_note_prompt(state["company_name"], state["text"], state["prefs"]),
                max_tokens=12000)
        except UserFacingError as e:
            # The case study itself is finished; do not lose it over the extra document.
            return {"note": None}, f"The teaching note could not be written. {e.message}", "failed"
        return {"note": note}, f"{len(note.split()):,} words"
