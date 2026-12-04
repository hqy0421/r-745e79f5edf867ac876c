"""Duration, coverage and findings calculations for selected tracks."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from .checks import inspect, reading_characters


@dataclass(frozen=True)
class TrackSummary:
    language: str
    captions: int
    characters: int
    occupied_ticks: int
    empty_ticks: int
    longest_gap_ticks: int
    weighted_cps: Fraction
    finding_counts: tuple[tuple[str, int], ...]


def occupied_intervals(project, language):
    timeline = project.timeline
    intervals = []
    for cue in project.track_cues(language):
        start, end = timeline.tick(cue.start), timeline.tick(cue.end)
        if intervals and intervals[-1][1] >= start:
            left, right = intervals[-1]
            intervals[-1] = left, max(right, end)
        else:
            intervals.append((start, end))
    return tuple(intervals)


def empty_intervals(active, duration):
    gaps = []
    left = 0
    for start, end in active:
        if start > left:
            gaps.append((left, start))
        left = end
    if left < duration:
        gaps.append((left, duration))
    return tuple(gaps)


def summarize_tracks(project, languages=None):
    languages = tuple(languages) if languages is not None else tuple(row.language for row in project.tracks)
    timeline = project.timeline
    findings = inspect(project, languages)
    rows = []
    for language in languages:
        cues = project.track_cues(language)
        active = occupied_intervals(project, language)
        occupied = sum(end - start for start, end in active)
        gaps = empty_intervals(active, timeline.boundaries[-1])
        longest = max((end - start for start, end in gaps), default=0)
        chars = sum(reading_characters(cue.text) for cue in cues)
        exposure = sum(timeline.tick(cue.end) - timeline.tick(cue.start) for cue in cues)
        counts = Counter(row.rule for row in findings if row.language == language)
        rows.append(TrackSummary(language, len(cues), chars, occupied, timeline.boundaries[-1] - occupied,
                                 longest, Fraction(chars * timeline.clock, exposure) if exposure else Fraction(),
                                 tuple(sorted(counts.items()))))
    return tuple(rows), findings


def choose_findings(findings, language=None, rule=None, terms=""):
    search = terms.casefold().split()
    return tuple(row for row in findings
                 if (not language or row.language == language) and (not rule or row.rule == rule)
                 and all(word in f"{row.cue} {row.related or ''} {row.detail}".casefold() for word in search))
