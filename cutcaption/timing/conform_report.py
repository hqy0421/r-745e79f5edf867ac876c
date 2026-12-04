"""Describe where captions and markers go under a proposed cut."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from .conform import preview


@dataclass(frozen=True)
class Change:
    kind: str
    identifier: str
    language: str
    before: tuple[tuple[int, int], ...]
    after: tuple[tuple[int, int], ...]
    old_ticks: tuple[tuple[int, int], ...]
    new_ticks: tuple[tuple[int, int], ...]
    removed_frames: tuple[int, ...]
    state: str


def compare_cut(project, decision):
    proposal = preview(project, decision)
    resulting = proposal.accept(project)
    by_id = {cue.id: cue for cue in project.cues}
    inherited = defaultdict(list)
    for cue in resulting.cues:
        if cue.parent in by_id:
            inherited[cue.parent].append(cue)
        elif cue.id in by_id:
            inherited[cue.id].append(cue)
    lost = {(row.kind, row.id): row.missing for row in resulting.losses if row.from_version == project.version}
    changes = []
    for stored in project.cues:
        mapped = inherited.get(stored.id, ())
        before = ((stored.start, stored.end),)
        after = tuple((row.start, row.end) for row in mapped)
        removed = lost.get(("cue", stored.id), ())
        changes.append(make_change("Caption", stored.id, stored.language, before, after, project, resulting, removed))
    markers = {row.id: row for row in resulting.markers}
    for old in project.markers:
        got = markers.get(old.id)
        before = ((old.frame, old.frame + 1),)
        after = ((got.frame, got.frame + 1),) if got else ()
        removed = lost.get(("marker", old.id), ())
        changes.append(make_change("Marker", old.id, "", before, after, project, resulting, removed))
    counts = Counter(row.state for row in changes)
    return proposal, resulting, tuple(changes), counts


def make_change(kind, identifier, language, before, after, base, next_project, removed):
    old_ticks = tuple((base.timeline.tick(a), base.timeline.tick(b)) for a, b in before)
    new_ticks = tuple((next_project.timeline.tick(a), next_project.timeline.tick(b)) for a, b in after)
    if not after:
        state = "removed"
    elif len(after) > 1:
        state = "split"
    elif removed:
        state = "shortened"
    elif before != after and old_ticks != new_ticks:
        state = "moved"
    elif old_ticks != new_ticks:
        state = "retimed"
    elif before != after:
        state = "renumbered"
    else:
        state = "unchanged"
    return Change(kind, identifier, language, before, after, old_ticks, new_ticks, tuple(removed), state)
