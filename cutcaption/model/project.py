"""Project, caption tracks, speaker catalog, markers and storage."""

from dataclasses import asdict, dataclass, replace
from pathlib import Path
import json
import re
from tempfile import NamedTemporaryFile

from ..timing.timeline import Media, Shot, Timeline, integer, label


@dataclass(frozen=True)
class Track:
    language: str
    title: str
    max_cps: int
    max_cells: int
    max_lines: int


@dataclass(frozen=True)
class Cue:
    id: str
    language: str
    speaker: str
    start: int
    end: int
    text: str
    lane: str = "bottom"
    parent: str | None = None
    kind: str = "dialogue"

    @property
    def is_sound(self):
        return self.kind == "sound"


@dataclass(frozen=True)
class Marker:
    id: str
    frame: int
    text: str


@dataclass(frozen=True)
class Loss:
    kind: str
    id: str
    from_version: str
    missing: tuple[int, ...]


@dataclass(frozen=True)
class Project:
    title: str
    version: str
    timeline: Timeline
    speakers: tuple[tuple[str, str], ...]
    tracks: tuple[Track, ...]
    cues: tuple[Cue, ...]
    markers: tuple[Marker, ...]
    losses: tuple[Loss, ...] = ()

    def __post_init__(self):
        label(self.title, "title")
        label(self.version, "version")
        names = dict(self.speakers)
        if len(names) != len(self.speakers) or not names:
            raise ValueError("speaker ids must be unique and nonempty")
        for key, title in self.speakers:
            label(key, "speaker id")
            label(title, "speaker title")
        languages = {track.language for track in self.tracks}
        if len(languages) != len(self.tracks) or not languages:
            raise ValueError("track languages must be unique and nonempty")
        for track in self.tracks:
            if not re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})*", track.language):
                raise ValueError(f"invalid language code {track.language}")
            label(track.title, "track title")
            integer(track.max_cps, "maximum CPS", 1)
            integer(track.max_cells, "maximum cells", 1)
            integer(track.max_lines, "maximum lines", 1)
        for records, description in ((self.cues, "cue"), (self.markers, "marker")):
            ids = {label(record.id, description + " id") for record in records}
            if len(records) != len(ids):
                raise ValueError(f"duplicate {description} id")
        for cue in self.cues:
            self.timeline.tick(cue.start)
            self.timeline.tick(cue.end)
            if cue.start >= cue.end or cue.language not in languages or cue.speaker not in names:
                raise ValueError(f"{cue.id}: invalid range, language or speaker")
            if cue.lane not in {"top", "bottom"}:
                raise ValueError(f"{cue.id}: lane must be top or bottom")
            if cue.kind not in {"dialogue", "sound"}:
                raise ValueError(f"{cue.id}: kind must be dialogue or sound")
            label(cue.text, "caption text")
        for marker in self.markers:
            if self.timeline.tick(marker.frame) == self.timeline.boundaries[-1]:
                raise ValueError(f"{marker.id}: marker must reference a render frame")
            label(marker.text, "marker text")

    def track(self, language):
        for track in self.tracks:
            if track.language == language:
                return track
        raise ValueError(f"unknown language {language}")

    def track_cues(self, language):
        self.track(language)
        return sorted((cue for cue in self.cues if cue.language == language),
                      key=lambda cue: (cue.start, cue.end, cue.id))

    def visible(self, language, frame):
        return [cue for cue in self.track_cues(language) if cue.start <= frame < cue.end]

    def edit_cue(self, prior_id, cue):
        if prior_id is None:
            return replace(self, cues=(*self.cues, cue))
        if not any(row.id == prior_id for row in self.cues):
            raise ValueError("selected caption no longer exists")
        return replace(self, cues=tuple(cue if row.id == prior_id else row for row in self.cues))

    def delete_cue(self, cue_id):
        if not any(row.id == cue_id for row in self.cues):
            raise ValueError("selected caption no longer exists")
        return replace(self, cues=tuple(cue for cue in self.cues if cue.id != cue_id))


def read_json(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def load_project(path):
    data = read_json(path)
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("unsupported project schema")
    clock = integer(data["clock"], "time base", 1)
    return Project(
        data["title"], data["version"],
        Timeline(clock, tuple(Media.from_dict(row, clock) for row in data["media"]),
                 tuple(Shot.from_dict(row) for row in data["shots"])),
        tuple(data["speakers"].items()), tuple(Track(**row) for row in data["tracks"]),
        tuple(Cue(**row) for row in data["cues"]),
        tuple(Marker(**row) for row in data["markers"]),
        tuple(Loss(row["kind"], row["id"], row["from_version"], tuple(row["missing"]))
              for row in data.get("losses", [])),
    )


def project_data(project):
    timeline = project.timeline
    media = []
    for medium in timeline.media:
        durations = [b - a for a, b in zip(medium.pts, medium.pts[1:])]
        numerator, denominator = medium.rate
        cfr = all(tick * numerator == timeline.clock * denominator for tick in durations)
        media.append({"id": medium.id, "title": medium.title, "color": medium.color,
                      "rate": medium.rate, "mode": "CFR" if cfr else "VFR", "durations": durations})
    return {
        "schema": 1, "title": project.title, "version": project.version, "clock": timeline.clock,
        "media": media, "shots": [asdict(shot) for shot in timeline.shots],
        "speakers": dict(project.speakers), "tracks": [asdict(track) for track in project.tracks],
        "cues": [asdict(cue) for cue in project.cues], "markers": [asdict(marker) for marker in project.markers],
        "losses": [asdict(loss) for loss in project.losses],
    }


def save_project(project, path):
    path = Path(path)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(project_data(project), stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
