"""Inspect released subtitle packages while keeping their original evidence."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re


@dataclass(frozen=True)
class TrackFile:
    language: str
    file: str
    result: str
    expected: int
    observed: int
    first: str
    last: str


@dataclass(frozen=True)
class Check:
    title: str
    version: str
    project_sha256: str
    tracks: tuple[TrackFile, ...]
    unlisted: tuple[str, ...]
    valid: bool


def inspect_release(folder):
    path = Path(folder)
    header_path = path / "review.json"
    if header_path.is_symlink() or header_path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("Review evidence cannot be an external file or exceed 10 MiB.")
    header = json.loads(header_path.read_bytes())
    if not isinstance(header, dict) or not isinstance(header.get("tracks"), dict):
        raise ValueError("Review evidence has no track directory.")
    identities = []
    verified = []
    for lang, record in header["tracks"].items():
        filename = record.get("file")
        if not isinstance(filename, str) or not re.fullmatch(r"[a-z0-9-]+\.vtt", filename):
            raise ValueError(f"Invalid delivery filename for {lang}.")
        if filename in identities:
            raise ValueError(f"Several records point to {filename}.")
        identities.append(filename)
        row = inspect_track(path, lang, filename, record)
        verified.append(row)
    names = tuple(sorted(child.name for child in path.iterdir() if child.name not in identities and child.name != "review.json"))
    title = str(header.get("title", "Untitled"))
    version = str(header.get("version", "?"))
    return Check(title, version, str(header.get("project_sha256", "")), tuple(verified), names,
                 bool(verified) and all(row.result == "valid" for row in verified) and not names)


def inspect_track(path, language, filename, record):
    target = path / filename
    expected = record.get("cues")
    if not isinstance(expected, list):
        raise ValueError(f"Review evidence has an invalid caption list for {language}.")
    if target.is_symlink():
        return TrackFile(language, filename, "external file", len(expected), 0, "", "")
    if not target.is_file():
        return TrackFile(language, filename, "missing", len(expected), 0, "", "")
    if target.stat().st_size > 25 * 1024 * 1024:
        return TrackFile(language, filename, "too large", len(expected), 0, "", "")
    content = target.read_bytes()
    if sha256(content).hexdigest() != record.get("sha256"):
        return TrackFile(language, filename, "content changed", len(expected), 0, "", "")
    captions = cue_ranges(content)
    if len(captions) != len(expected):
        return TrackFile(language, filename, "wrong count", len(expected), len(captions), "", "")
    if any(not isinstance(entry, dict) or entry.get("milliseconds") != [start, end]
           for entry, (_, _, start, end) in zip(expected, captions, strict=True)):
        return TrackFile(language, filename, "wrong timing", len(expected), len(captions), "", "")
    return TrackFile(language, filename, "valid", len(expected), len(captions),
                     captions[0][0] if captions else "", captions[-1][1] if captions else "")


TIMECODE = r"\d{2,}:\d{2}:\d{2}\.\d{3}"
TIMING = re.compile(f"^({TIMECODE}) --> ({TIMECODE})(?: .*)?$")


def cue_ranges(content):
    lines = content.decode("utf-8-sig").splitlines()
    if not lines or lines[0] != "WEBVTT":
        raise ValueError("The released caption file is missing its WebVTT header.")
    segments = []
    block = []
    for line in [*lines[1:], ""]:
        if line.strip():
            block.append(line)
            continue
        if not block:
            continue
        found = TIMING.fullmatch(block[1]) if len(block) >= 3 else None
        if not found:
            raise ValueError("A delivered WebVTT cue has an invalid time range.")
        first, last = found.groups()
        a, b = to_ms(first), to_ms(last)
        if a >= b:
            raise ValueError("A delivered WebVTT cue has no visible duration.")
        segments.append((first, last, a, b))
        block.clear()
    return segments


def to_ms(position):
    h, m, s = position.split(":")
    second, sub = s.split(".")
    if int(m) >= 60 or int(second) >= 60:
        raise ValueError("WebVTT minutes or seconds are out of range.")
    return ((int(h) * 60 + int(m)) * 60 + int(second)) * 1000 + int(sub)
