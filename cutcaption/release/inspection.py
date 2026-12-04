"""Inspect released subtitle packages while keeping their original evidence.

Legacy packages hold one ``.vtt`` file per language. Dual-format packages hold a
paired ``.vtt`` and ``.ttml`` per language; inspection then reconciles the two
players cue by cue: source id, kind, speaker and millisecond interval must match
the shared review evidence and each other.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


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
    dual: bool = False


def inspect_release(folder):
    path = Path(folder)
    header_path = path / "review.json"
    if header_path.is_symlink() or header_path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("Review evidence cannot be an external file or exceed 10 MiB.")
    header = json.loads(header_path.read_bytes())
    if not isinstance(header, dict) or not isinstance(header.get("tracks"), dict):
        raise ValueError("Review evidence has no track directory.")
    dual = "formats" in header
    identities, verified = [], []
    for lang, record in header["tracks"].items():
        if dual:
            verified.extend(inspect_dual_track(path, lang, record, identities))
        else:
            filename = record.get("file")
            if not isinstance(filename, str) or not re.fullmatch(r"[a-z0-9-]+\.vtt", filename):
                raise ValueError(f"Invalid delivery filename for {lang}.")
            if filename in identities:
                raise ValueError(f"Several records point to {filename}.")
            identities.append(filename)
            verified.append(inspect_track(path, lang, filename, record))
    names = tuple(sorted(child.name for child in path.iterdir()
                         if child.name not in identities and child.name != "review.json"))
    title = str(header.get("title", "Untitled"))
    version = str(header.get("version", "?"))
    return Check(title, version, str(header.get("project_sha256", "")), tuple(verified), names,
                 bool(verified) and all(row.result == "valid" for row in verified) and not names, dual)


def digest_matches(target, record, filename):
    if target.is_symlink():
        return "external file"
    if not target.is_file():
        return "missing"
    if target.stat().st_size > 25 * 1024 * 1024:
        return "too large"
    if sha256(target.read_bytes()).hexdigest() != record.get("sha256"):
        return "content changed"
    return None


def inspect_dual_track(path, language, record, identities):
    rows = []
    for format_key, suffix, parser in (
        ("webvtt", ".vtt", inspect_vtt_cues),
        ("imsc", ".ttml", inspect_ttml_cues),
    ):
        spec = record.get(format_key)
        if not isinstance(spec, dict):
            raise ValueError(f"Review evidence has no {format_key} record for {language}.")
        filename = spec.get("file")
        if not isinstance(filename, str) or not re.fullmatch(rf"[a-z0-9-]+\{suffix}", filename):
            raise ValueError(f"Invalid delivery filename for {language}.")
        if filename in identities:
            raise ValueError(f"Several records point to {filename}.")
        identities.append(filename)
        target = path / filename
        problem = digest_matches(target, spec, filename)
        if problem:
            rows.append(TrackFile(language, filename, problem, len(record.get("cues", [])), 0, "", ""))
            continue
        try:
            observed = parser(target.read_bytes())
        except (ValueError, ET.ParseError) as error:
            rows.append(TrackFile(language, filename, f"parse error: {error}",
                                  len(record.get("cues", [])), 0, "", ""))
            continue
        result = compare_cues(record.get("cues"), observed, format_key)
        first = observed[0][1] if observed else ""
        last = observed[-1][2] if observed else ""
        rows.append(TrackFile(language, filename, result, len(record.get("cues", [])),
                              len(observed), first, last))
    # Cross-format identity: the two files must carry the same ids, timings and
    # kinds in order. Speaker representation differs by format (VTT display name
    # versus IMSC agent id), so each file is checked against the evidence above.
    if len(rows) == 2 and all(row.result == "valid" for row in rows):
        vtt_candidates = [row.file for row in rows if row.file.endswith(".vtt")]
        ttml_candidates = [row.file for row in rows if row.file.endswith(".ttml")]
        if len(vtt_candidates) != 1 or len(ttml_candidates) != 1:
            raise ValueError("Each dual-format language needs one .vtt and one .ttml file.")
        vtt = {cue[0]: cue for cue in inspect_vtt_cues((path / vtt_candidates[0]).read_bytes())}
        ttml = {cue[0]: cue for cue in inspect_ttml_cues((path / ttml_candidates[0]).read_bytes())}
        if set(vtt) != set(ttml) or any(vtt[key][1:4] != ttml[key][1:4] for key in vtt):
            rows = tuple(TrackFile(row.language, row.file, "vtt/ttml mismatch", row.expected,
                                   row.observed, row.first, row.last) for row in rows)
    return rows


def compare_cues(expected, observed, format_key):
    speaker_field = "speaker" if format_key == "imsc" else "speaker_name"
    if not isinstance(expected, list):
        return "invalid evidence"
    if len(expected) != len(observed):
        return "wrong count"
    for entry, (cue_id, first, last, kind, speaker) in zip(expected, observed, strict=True):
        if not isinstance(entry, dict) or entry.get("id") != cue_id:
            return "cue id mismatch"
        if entry.get("milliseconds") != [first, last]:
            return "wrong timing"
        if entry.get("kind") != kind:
            return "kind mismatch"
        expected_speaker = entry.get(speaker_field) if kind == "dialogue" else None
        if expected_speaker != speaker:
            return "speaker mismatch"
    return "valid"


def inspect_track(path, language, filename, record):
    target = path / filename
    expected = record.get("cues")
    if not isinstance(expected, list):
        raise ValueError(f"Review evidence has an invalid caption list for {language}.")
    problem = digest_matches(target, record, filename)
    if problem:
        return TrackFile(language, filename, problem, len(expected), 0, "", "")
    captions = cue_ranges(target.read_bytes())
    if len(captions) != len(expected):
        return TrackFile(language, filename, "wrong count", len(expected), len(captions), "", "")
    if any(not isinstance(entry, dict) or entry.get("milliseconds") != [start, end]
           for entry, (_, _, start, end) in zip(expected, captions, strict=True)):
        return TrackFile(language, filename, "wrong timing", len(expected), len(captions), "", "")
    return TrackFile(language, filename, "valid", len(expected), len(captions),
                     captions[0][0] if captions else "", captions[-1][1] if captions else "")


TIMECODE = r"\d{2,}:\d{2}:\d{2}\.\d{3}"
TIMING = re.compile(f"^({TIMECODE}) --> ({TIMECODE})(?: .*)?$")
CUE_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]*$")


def cue_ranges(content):
    lines = content.decode("utf-8-sig").splitlines()
    if not lines or lines[0] != "WEBVTT":
        raise ValueError("The released caption file is missing its WebVTT header.")
    segments, block = [], []
    for line in [*lines[1:], ""]:
        if line.strip():
            block.append(line)
            continue
        if block:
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


def _cue_kind(body):
    return "sound" if body.lstrip().startswith("<i>") else "dialogue"


def _cue_speaker(body):
    match = re.match(r"<v(?:\s+([^>]+))?>", body)
    return match.group(1).strip() if match else None


def inspect_vtt_cues(content):
    """Return (id, start_ms, end_ms, kind, speaker_name) tuples in file order."""
    lines = content.decode("utf-8-sig").splitlines()
    if not lines or lines[0] != "WEBVTT":
        raise ValueError("The released caption file is missing its WebVTT header.")
    rows, block = [], []
    for line in [*lines[1:], ""]:
        if line.strip():
            block.append(line)
            continue
        if not block:
            continue
        if len(block) < 3 or not CUE_IDENTIFIER.fullmatch(block[0]):
            raise ValueError("A dual-format WebVTT cue must start with its source cue id.")
        found = TIMING.fullmatch(block[1])
        if not found:
            raise ValueError("A delivered WebVTT cue has an invalid time range.")
        body = "\n".join(block[2:])
        start, end = to_ms(found.group(1)), to_ms(found.group(2))
        if start >= end:
            raise ValueError("A delivered WebVTT cue has no visible duration.")
        rows.append((block[0], start, end, _cue_kind(body), _cue_speaker(body)))
        block.clear()
    return rows


TT = "{http://www.w3.org/ns/ttml}"
TTM = "{http://www.w3.org/ns/ttml#metadata}"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"


def inspect_ttml_cues(content):
    """Return (id, start_ms, end_ms, kind, speaker_id) tuples in document order."""
    if len(content) > 25 * 1024 * 1024:
        raise ValueError("The IMSC document exceeds 25 MiB.")
    root = ET.fromstring(content)
    body = root.find(f"{TT}body")
    if body is None:
        raise ValueError("The IMSC document has no body.")
    rows = []
    for paragraph in body.iter(f"{TT}p"):
        cue_id = paragraph.get(XML_ID)
        if not cue_id or not CUE_IDENTIFIER.fullmatch(cue_id):
            raise ValueError("An IMSC cue is missing its source xml:id.")
        start, end = to_ms(paragraph.get("begin", "")), to_ms(paragraph.get("end", ""))
        if start >= end:
            raise ValueError("An IMSC cue has no visible duration.")
        kind = "sound" if paragraph.get(f"{TTM}role") == "x-sound" else "dialogue"
        agent = paragraph.get(f"{TTM}agent")
        speaker = agent[1:] if kind == "dialogue" and agent and agent.startswith("#") else None
        rows.append((cue_id, start, end, kind, speaker))
    return rows


def to_ms(position):
    try:
        h, m, s = position.split(":")
        second, sub = s.split(".")
        if int(m) >= 60 or int(second) >= 60:
            raise ValueError("Subtitle minutes or seconds are out of range.")
        return ((int(h) * 60 + int(m)) * 60 + int(second)) * 1000 + int(sub)
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError(f"Invalid subtitle timestamp {position!r}.") from error
