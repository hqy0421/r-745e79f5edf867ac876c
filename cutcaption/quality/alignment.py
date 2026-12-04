"""Measure timing coverage across a pair of subtitle tracks."""

from dataclasses import dataclass

from .summary import empty_intervals, occupied_intervals


@dataclass(frozen=True)
class TimingMatch:
    language: str
    identifier: str
    start: int
    end: int
    intersected: tuple[str, ...]
    shared_ticks: int
    duration_ticks: int
    kind: str


def shared_slice(points, first, last):
    return sum(max(0, min(last, right) - max(first, left)) for left, right in points)


def compare_tracks(project, original, translation):
    if original == translation:
        raise ValueError("Select two distinct language tracks.")
    project.track(original)
    project.track(translation)
    timeline = project.timeline
    total = timeline.boundaries[-1]
    source = occupied_intervals(project, original)
    target = occupied_intervals(project, translation)
    left_rows = timing_matches(project, original, translation, target)
    right_rows = timing_matches(project, translation, original, source)
    uncovered = empty_intervals(target, total)
    shared = sum(shared_slice(target, left, right) for left, right in source)
    return {
        "source": original, "target": translation, "cut": project.version,
        "source_rows": left_rows, "translated_rows": right_rows,
        "source_ticks": sum(stop - start for start, stop in source),
        "target_ticks": sum(stop - start for start, stop in target),
        "shared_ticks": shared, "target_gaps": uncovered,
    }


def timing_matches(project, left, right, occupied):
    timeline = project.timeline
    prior = project.track_cues(left)
    following = project.track_cues(right)
    table = []
    for cue in prior:
        left_tick = timeline.tick(cue.start)
        right_tick = timeline.tick(cue.end)
        intersections = tuple(other.id for other in following if other.start < cue.end and cue.start < other.end)
        duration = right_tick - left_tick
        shared = shared_slice(occupied, left_tick, right_tick)
        kind = "absent" if shared == 0 else "partial" if shared < duration else "fully covered"
        table.append(TimingMatch(left, cue.id, cue.start, cue.end, intersections, shared, duration, kind))
    return tuple(table)


def alignment_view(report, which, kind=None, query=""):
    words = query.casefold().split()
    rows = report["source_rows"] if which == "source" else report["translated_rows"]
    return tuple(row for row in rows if (not kind or row.kind == kind)
                 and all(word in f"{row.identifier} {row.kind} {' '.join(row.intersected)}".casefold()
                         for word in words))
