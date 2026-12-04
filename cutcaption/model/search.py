"""Cross-track caption discovery with timing and evidence references."""

from dataclasses import dataclass
import re
from unicodedata import normalize

from ..quality.checks import cell_width, reading_characters


@dataclass(frozen=True)
class Search:
    text: str = ""
    language: str | None = None
    speaker: str | None = None
    shot: str | None = None
    start: int | None = None
    through: int | None = None
    case_sensitive: bool = False
    whole_word: bool = False


@dataclass(frozen=True)
class Hit:
    cue: object
    speaker: str
    start_tick: int
    end_tick: int
    speed: float
    width: int
    shots: tuple[str, ...]


def search_captions(project, query):
    timeline = project.timeline
    start = query.start if query.start is not None else 0
    end = query.through if query.through is not None else len(timeline.frames)
    timeline.tick(start)
    timeline.tick(end)
    if start >= end:
        raise ValueError("Select an ordered range with at least one render frame.")
    if query.language:
        project.track(query.language)
    names = dict(project.speakers)
    if query.speaker and query.speaker not in names:
        raise ValueError("The selected speaker does not appear in the project.")
    if query.shot:
        timeline.shot_start(query.shot)
    terms = re.split(r"\s+", canonical(query.text, query.case_sensitive).strip()) if query.text.strip() else []
    expressions = [re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)" if query.whole_word else re.escape(term))
                   for term in terms]
    hits = []
    for cue in project.cues:
        if cue.end <= start or cue.start >= end:
            continue
        if query.language and cue.language != query.language:
            continue
        if query.speaker and cue.speaker != query.speaker:
            continue
        shots = tuple(dict.fromkeys(frame.shot.id for frame in timeline.frames[cue.start:cue.end]))
        if query.shot and query.shot not in shots:
            continue
        speaker = names[cue.speaker]
        searchable = canonical(f"{cue.id} {speaker} {cue.text}", query.case_sensitive)
        if not all(pattern.search(searchable) for pattern in expressions):
            continue
        left, right = timeline.tick(cue.start), timeline.tick(cue.end)
        hits.append(Hit(cue, speaker, left, right,
                        reading_characters(cue.text) * timeline.clock / (right - left),
                        max(map(cell_width, cue.text.splitlines()), default=0), shots))
    hits.sort(key=lambda row: (row.cue.start, row.cue.end, row.cue.language, row.cue.id))
    return tuple(hits)


def canonical(value, case_sensitive):
    value = normalize("NFC", value)
    return value if case_sensitive else value.casefold()


def alignment_clusters(hits):
    groups = []
    segment = []
    last = 0
    for hit in sorted(hits, key=lambda row: (row.start_tick, row.end_tick, row.cue.language)):
        if segment and hit.start_tick >= last:
            groups.append(tuple(segment))
            segment = []
        segment.append(hit)
        last = max(last, hit.end_tick) if len(segment) > 1 else hit.end_tick
    if segment:
        groups.append(tuple(segment))
    return tuple(groups)
