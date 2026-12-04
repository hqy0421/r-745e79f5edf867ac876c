"""Compare two on-disk snapshots of a caption project without editing either."""

from dataclasses import dataclass

from .project import Cue, Marker
from ..timing.timeline import milliseconds, timecode


@dataclass(frozen=True)
class CueChange:
    id: str
    old: Cue | None
    new: Cue | None
    fields: tuple[str, ...]
    old_time: str
    new_time: str
    old_speaker: str
    new_speaker: str

    @property
    def status(self):
        if self.old is None:
            return "Added"
        if self.new is None:
            return "Removed"
        return "Modified"

    @property
    def language(self):
        return (self.new or self.old).language


@dataclass(frozen=True)
class MarkerChange:
    id: str
    old: Marker | None
    new: Marker | None
    old_time: str
    new_time: str

    @property
    def status(self):
        if self.old is None:
            return "Added"
        if self.new is None:
            return "Removed"
        return "Modified"


@dataclass(frozen=True)
class ProgramDifference:
    property: str
    old: str
    new: str


@dataclass(frozen=True)
class ProjectComparison:
    previous: str
    current: str
    cues: tuple[CueChange, ...]
    markers: tuple[MarkerChange, ...]
    program: tuple[ProgramDifference, ...]


def clock_label(project, frame):
    tick = project.timeline.tick(frame)
    clock = project.timeline.clock
    return f"{timecode(milliseconds(tick, clock))} ({tick}/{clock})"


def caption_clock(project, cue):
    return f"{clock_label(project, cue.start)} – {clock_label(project, cue.end)}" if cue else ""


def changed_captions(previous, current):
    old = {cue.id: cue for cue in previous.cues}
    new = {cue.id: cue for cue in current.cues}
    old_speakers = dict(previous.speakers)
    new_speakers = dict(current.speakers)
    rows = []
    for identifier in old.keys() | new.keys():
        before, after = old.get(identifier), new.get(identifier)
        previous_time = caption_clock(previous, before)
        current_time = caption_clock(current, after)
        previous_speaker = old_speakers[before.speaker] if before else ""
        current_speaker = new_speakers[after.speaker] if after else ""
        fields = []
        if before and after:
            fields.extend(field for field in ("language", "speaker", "start", "end", "text",
                                              "lane", "parent", "kind")
                          if getattr(before, field) != getattr(after, field))
            if previous_time != current_time:
                fields.append("program time")
            if previous_speaker != current_speaker and before.speaker == after.speaker:
                fields.append("speaker name")
            if not fields:
                continue
        rows.append(CueChange(identifier, before, after, tuple(fields), previous_time,
                              current_time, previous_speaker, current_speaker))
    return tuple(sorted(rows, key=lambda row: (
        row.language, (row.new or row.old).start, row.id,
    )))


def changed_markers(previous, current):
    old = {item.id: item for item in previous.markers}
    new = {item.id: item for item in current.markers}
    rows = []
    for identifier in old.keys() | new.keys():
        before = old.get(identifier)
        after = new.get(identifier)
        old_time = clock_label(previous, before.frame) if before else ""
        new_time = clock_label(current, after.frame) if after else ""
        if before != after or old_time != new_time:
            rows.append(MarkerChange(identifier, before, after, old_time, new_time))
    return tuple(sorted(rows, key=lambda row: ((row.new or row.old).frame, row.id)))


def program_conditions(project):
    timeline = project.timeline
    options = {
        "Project title": project.title,
        "Cut": project.version,
        "Program clock": f"{timeline.clock} ticks/s",
        "Rendered frames": str(len(timeline.frames)),
        "Rendered duration": clock_label(project, len(timeline.frames)),
        "Shot order": ", ".join(shot.id for shot in timeline.shots),
    }
    for track in project.tracks:
        options[f"Track {track.language}"] = (
            f"{track.title} · {track.max_cps} characters/s · "
            f"{track.max_cells} cells · {track.max_lines} lines"
        )
    for key, name in project.speakers:
        options[f"Speaker {key}"] = name
    return options


def compare_projects(previous, current):
    left, right = program_conditions(previous), program_conditions(current)
    changed = tuple(ProgramDifference(key, left.get(key, ""), right.get(key, ""))
                    for key in sorted(left.keys() | right.keys()) if left.get(key) != right.get(key))
    return ProjectComparison(previous.version, current.version, changed_captions(previous, current),
                             changed_markers(previous, current), changed)


def filter_captions(rows, language=None, state=None, query=""):
    words = query.casefold().split()
    result = []
    for row in rows:
        if language and not any(cue and cue.language == language for cue in (row.old, row.new)):
            continue
        if state and state != row.status:
            continue
        haystack = " ".join((row.id, row.old_speaker, row.new_speaker,
                             *(cue.text for cue in (row.old, row.new) if cue))).casefold()
        if all(word in haystack for word in words):
            result.append(row)
    return tuple(result)
