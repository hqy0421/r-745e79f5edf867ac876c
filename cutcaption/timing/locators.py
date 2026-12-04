"""Read-only program/source location views for editor navigation."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class ShotRow:
    id: str
    medium: str
    title: str
    start: int
    stop: int
    source_start: int
    source_stop: int
    first_tick: int
    through_tick: int
    captions: int
    markers: int
    render_durations: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class SourceUse:
    medium: str
    source: int
    source_tick: int
    shot: str
    program: int
    render_start: int
    render_end: int


def timeline_index(project):
    timeline = project.timeline
    shots = []
    start = 0
    for shot in timeline.shots:
        stop = start + len(shot.durations)
        medium = timeline.medium(shot.media)
        captions = sum(cue.start < stop and start < cue.end for cue in project.cues)
        markers = sum(start <= mark.frame < stop for mark in project.markers)
        shots.append(ShotRow(shot.id, shot.media, medium.title, start, stop,
                            shot.source_start, shot.source_start + len(shot.durations),
                            timeline.tick(start), timeline.tick(stop), captions, markers,
                            tuple(sorted(Counter(shot.durations).items()))))
        start = stop
    return tuple(shots)


def source_uses(timeline, media_id, source_frame=None):
    timeline.medium(media_id)
    if source_frame is not None:
        if type(source_frame) is not int or source_frame < 0:
            raise ValueError("Source frame must be a non-negative integer.")
    return tuple(SourceUse(media_id, frame.source_frame, frame.source_pts, frame.shot.id,
                           frame.index, frame.start_tick, frame.end_tick)
                 for frame in timeline.frames if frame.shot.media == media_id
                 and (source_frame is None or frame.source_frame == source_frame))


def render_time(ticks, clock):
    return Fraction(ticks, clock)


def locate_marker(project, query):
    terms = query.casefold().split()
    markers = tuple(mark for mark in project.markers if all(
        token in f"{mark.id} {mark.text}".casefold() for token in terms))
    return tuple(sorted(markers, key=lambda row: (row.frame, row.id)))
