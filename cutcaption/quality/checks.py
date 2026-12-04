"""Reading-speed, display-space and edit checks for the current render."""

from collections import defaultdict
from dataclasses import dataclass
import unicodedata


@dataclass(frozen=True)
class Finding:
    rule: str
    cue: str
    language: str
    frame: int
    detail: str
    related: str | None = None


def cell_width(line):
    return sum(2 if unicodedata.east_asian_width(char) in "WF" else 1
               for char in line
               if not unicodedata.category(char).startswith(("M", "C")))


def reading_characters(text):
    return sum(not char.isspace() and not unicodedata.category(char).startswith(("M", "C"))
               for char in text)


def inspect(project, languages=None):
    timeline = project.timeline
    findings = []
    tracks = project.tracks if languages is None else tuple(project.track(lang) for lang in languages)
    for track in tracks:
        active = defaultdict(list)
        for cue in project.track_cues(track.language):
            def report(rule, frame, detail, related=None):
                findings.append(Finding(rule, cue.id, track.language, frame, detail, related))

            duration = timeline.tick(cue.end) - timeline.tick(cue.start)
            characters = reading_characters(cue.text)
            if characters * timeline.clock > track.max_cps * duration:
                speed = characters * timeline.clock / duration
                report("reading-speed", cue.start, f"{speed:.1f} CPS exceeds {track.max_cps}")
            lines = cue.text.splitlines()
            if len(lines) > track.max_lines:
                report("line-count", cue.start, f"{len(lines)} lines exceed {track.max_lines}")
            cells = max(map(cell_width, lines), default=0)
            if cells > track.max_cells:
                report("line-width", cue.start, f"{cells} cells exceed {track.max_cells}")
            for cut in timeline.cuts:
                if cue.start < cut < cue.end:
                    report("shot-crossing", cut, "Caption spans a shot boundary")
            active[cue.lane] = [other for other in active[cue.lane] if other.end > cue.start]
            for other in active[cue.lane]:
                report("lane-overlap", cue.start, f"Overlaps {other.id} in the {cue.lane} lane", other.id)
            active[cue.lane].append(cue)
    return tuple(sorted(findings, key=lambda row: (row.frame, row.language, row.cue, row.rule, row.related or "")))
