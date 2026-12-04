"""Exact program ticks, source frames and shot uses."""

from bisect import bisect_right
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import accumulate


def integer(value, title, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{title} must be an integer at least {minimum}")
    return value


def label(value, title):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{title} must be non-empty text")
    return value


@dataclass(frozen=True)
class Media:
    id: str
    title: str
    color: str
    rate: tuple[int, int]
    pts: tuple[int, ...]

    @classmethod
    def from_dict(cls, data, clock):
        rate = tuple(integer(value, "rate", 1) for value in data["rate"])
        if len(rate) != 2:
            raise ValueError("rate needs a numerator and denominator")
        durations = tuple(integer(n, "source duration", 1) for n in data["durations"])
        if not durations:
            raise ValueError("media needs at least one source frame")
        frame_ticks = Fraction(clock * rate[1], rate[0])
        if data["mode"] == "CFR":
            if any(n != frame_ticks for n in durations):
                raise ValueError("CFR durations disagree with the nominal rate")
        elif data["mode"] != "VFR":
            raise ValueError("unknown media timing mode")
        color = label(data["color"], "media color")
        if len(color) != 7 or color[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in color[1:]):
            raise ValueError("media color requires six hexadecimal digits")
        return cls(label(data["id"], "media id"), label(data["title"], "media title"),
                   color, rate, tuple(accumulate(durations, initial=0)))


@dataclass(frozen=True)
class Shot:
    id: str
    media: str
    source_start: int
    durations: tuple[int, ...]

    @classmethod
    def from_dict(cls, data):
        return cls(label(data["id"], "shot id"), label(data["media"], "media id"),
                   integer(data["source_start"], "source start"),
                   tuple(integer(tick, "render duration", 1) for tick in data["durations"]))


@dataclass(frozen=True)
class RenderFrame:
    index: int
    shot: Shot
    source_frame: int
    source_pts: int
    start_tick: int
    end_tick: int


@dataclass(frozen=True)
class Timeline:
    clock: int
    media: tuple[Media, ...]
    shots: tuple[Shot, ...]
    frames: tuple[RenderFrame, ...] = field(init=False)
    boundaries: tuple[int, ...] = field(init=False)
    cuts: tuple[int, ...] = field(init=False)

    def __post_init__(self):
        integer(self.clock, "time base", 1)
        media_by_id = {medium.id: medium for medium in self.media}
        if len(media_by_id) != len(self.media) or len({shot.id for shot in self.shots}) != len(self.shots):
            raise ValueError("duplicate media or shot id")
        if not self.shots:
            raise ValueError("timeline needs a shot")
        cuts = []
        frames = []
        ticks = 0
        for shot in self.shots:
            medium = media_by_id.get(shot.media)
            if medium is None:
                raise ValueError(f"{shot.id} references unknown media {shot.media}")
            if frames:
                cuts.append(len(frames))
            if (not shot.durations or shot.source_start < 0
                    or shot.source_start + len(shot.durations) >= len(medium.pts)):
                raise ValueError(f"{shot.id} is outside its source media")
            for index, duration in enumerate(shot.durations, shot.source_start):
                integer(duration, "render duration", 1)
                frames.append(RenderFrame(len(frames), shot, index, medium.pts[index], ticks, ticks + duration))
                ticks += duration
        object.__setattr__(self, "frames", tuple(frames))
        object.__setattr__(self, "boundaries", (0, *(frame.end_tick for frame in frames)))
        object.__setattr__(self, "cuts", tuple(cuts))

    def frame_at(self, tick):
        if not 0 <= tick < self.boundaries[-1]:
            raise ValueError("tick is outside the render interval")
        return self.frames[bisect_right(self.boundaries, tick) - 1]

    def tick(self, boundary):
        if not 0 <= integer(boundary, "frame boundary") < len(self.boundaries):
            raise ValueError("frame boundary outside timeline")
        return self.boundaries[boundary]

    def shot_start(self, shot_id):
        for frame in self.frames:
            if frame.shot.id == shot_id:
                return frame.index
        raise ValueError(f"unknown shot {shot_id}")

    def medium(self, media_id):
        return next(medium for medium in self.media if medium.id == media_id)


def milliseconds(tick, clock):
    """Round nonnegative program time to the nearest millisecond, ties up."""
    return (2000 * tick + clock) // (2 * clock)


def timecode(ms):
    s, milli = divmod(ms, 1000)
    minutes, sec = divmod(s, 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour:02}:{minute:02}:{sec:02}.{milli:03}"
