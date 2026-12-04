"""Parse plain SubRip files and preview their alignment to a program cut."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path
import re
from uuid import uuid4

from ..model.project import Cue


CLOCK = r"(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})"
RANGE = re.compile(fr"{CLOCK}[ \t]+-->[ \t]+{CLOCK}")


@dataclass(frozen=True)
class Subtitle:
    number: int
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class ImportRow:
    subtitle: Subtitle
    start: int | None
    end: int | None
    accepted: bool
    reason: str
    clashes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ImportPlan:
    base: object
    language: str
    speaker: str
    lane: str
    rows: tuple[ImportRow, ...]

    def apply(self, project):
        if project is not self.base:
            raise ValueError("The project changed. Reopen the import preview.")
        created = tuple(Cue(
            id="srt-" + uuid4().hex, language=self.language,
            speaker=self.speaker, start=row.start, end=row.end,
            text=row.subtitle.text, lane=self.lane,
        ) for row in self.rows if row.accepted)
        if not created:
            raise ValueError("There are no new subtitles to import.")
        return replace(project, cues=(*project.cues, *created))


def elapsed(groups):
    hours, minutes, seconds, milliseconds = map(int, groups)
    return (((hours * 60) + minutes) * 60 + seconds) * 1000 + milliseconds


def parse_subrip(text):
    if "\x00" in text:
        raise ValueError("SubRip text contains a null character.")
    lines = text.removeprefix("\ufeff").splitlines()
    records = []
    seen = set()
    for has_text, part in groupby(enumerate(lines, 1), lambda item: bool(item[1].strip())):
        if not has_text:
            continue
        block = tuple(part)
        line, number = block[0]
        if len(block) < 3 or not re.fullmatch(r"[0-9]{1,9}", number.strip()):
            raise ValueError(f"Line {line}: subtitle number, time range and text are required.")
        key = int(number)
        if key < 1 or key in seen:
            raise ValueError(f"Line {line}: subtitle numbers must be positive and unique.")
        timing = RANGE.fullmatch(block[1][1].strip())
        if timing is None:
            raise ValueError(f"Line {line + 1}: use HH:MM:SS,mmm for both timestamps.")
        start, end = elapsed(timing.groups()[:4]), elapsed(timing.groups()[4:])
        if end <= start:
            raise ValueError(f"Line {line + 1}: the end must follow the start.")
        caption = "\n".join(value for _, value in block[2:])
        records.append(Subtitle(key, start, end, caption))
        seen.add(key)
    if not records:
        raise ValueError("The file has no subtitle entries.")
    return tuple(records)


def read_subrip(source):
    with Path(source).open("rb") as stream:
        data = stream.read(8 * 1024**2 + 1)
    if len(data) > 8 * 1024**2:
        raise ValueError("The subtitle file exceeds 8 MiB.")
    return parse_subrip(data.decode("utf-8-sig"))


def plan_import(project, records, language, speaker, lane, offset_ms=0):
    project.track(language)
    if speaker not in dict(project.speakers) or lane not in {"top", "bottom"}:
        raise ValueError("Choose a valid speaker and caption lane.")
    if type(offset_ms) is not int:
        raise ValueError("Enter the offset in whole milliseconds.")
    clock = project.timeline.clock
    boundaries = tuple(tick * 1000 for tick in project.timeline.boundaries)
    cues = [cue for cue in project.track_cues(language) if cue.lane == lane]
    existing = {(cue.start, cue.end, cue.text, cue.speaker) for cue in cues}
    unique_new = set()
    result = []
    for subtitle in records:
        first = (subtitle.start_ms + offset_ms) * clock
        last = (subtitle.end_ms + offset_ms) * clock
        if first < 0 or last > boundaries[-1]:
            result.append(ImportRow(subtitle, None, None, False, "Outside the cut"))
            continue
        start = bisect_right(boundaries, first) - 1
        end = bisect_left(boundaries, last)
        key = (start, end, subtitle.text, speaker)
        if key in existing or key in unique_new:
            result.append(ImportRow(subtitle, start, end, False, "Duplicate caption"))
            continue
        clashes = tuple(cue.id for cue in cues if cue.start < end and cue.end > start)
        result.append(ImportRow(subtitle, start, end, True, "Ready", clashes))
        unique_new.add(key)
    return tuple(result)


def preview_subrip(project, records, language, speaker, lane, offset_ms=0):
    rows = plan_import(project, records, language, speaker, lane, offset_ms)
    return ImportPlan(project, language, speaker, lane, rows)
