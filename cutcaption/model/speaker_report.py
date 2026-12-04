"""Dialogue workload grouped by speaker and language."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction

from ..quality.checks import reading_characters


@dataclass(frozen=True)
class SpeakerRow:
    id: str
    name: str
    language: str
    count: int
    character_count: int
    ticks: int
    mean_cps: Fraction
    first: int | None
    shots: tuple[str, ...]
    cue_ids: tuple[str, ...]


def speaking_workload(project, *, from_frame=0, through_frame=None, language=None):
    timeline = project.timeline
    limit = len(timeline.frames) if through_frame is None else through_frame
    timeline.tick(from_frame)
    timeline.tick(limit)
    if from_frame >= limit:
        raise ValueError("Select at least one frame.")
    languages = (project.track(language),) if language else project.tracks
    result = []
    for track in languages:
        by_speaker = defaultdict(list)
        for cue in project.track_cues(track.language):
            # Independent sound cues are not credited to a speaking voice.
            if cue.is_sound or not (cue.start < limit and cue.end > from_frame):
                continue
            by_speaker[cue.speaker].append(cue)
        for identifier, name in project.speakers:
            entries = by_speaker[identifier]
            if not entries:
                continue
            clipped = [(max(row.start, from_frame), min(row.end, limit)) for row in entries]
            active = merge_ranges(clipped)
            occupied = sum(timeline.tick(stop) - timeline.tick(start) for start, stop in active)
            cue_exposure = sum(timeline.tick(end) - timeline.tick(start) for start, end in clipped)
            shots = dict.fromkeys(timeline.frames[i].shot.id for start, stop in active for i in range(start, stop))
            symbols = sum(reading_characters(row.text) for row in entries)
            rate = Fraction(symbols * timeline.clock, cue_exposure) if cue_exposure else Fraction()
            result.append(SpeakerRow(identifier, name, track.language, len(entries), symbols, occupied,
                                     rate, min(start for start, _ in active), tuple(shots),
                                     tuple(row.id for row in entries)))
    return tuple(sorted(result, key=lambda row: (-row.count, row.name, row.language)))


def merge_ranges(ranges):
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            previous = merged[-1]
            merged[-1] = previous[0], max(previous[1], end)
        else:
            merged.append((start, end))
    return merged


def dialogue_totals(rows):
    totals = Counter()
    for row in rows:
        totals[row.language] += row.count
    return totals
