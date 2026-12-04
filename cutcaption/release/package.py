"""Publish per-language captions and evidence from the same project snapshot."""

from dataclasses import asdict
from html import escape
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ..model.project import project_data
from ..quality.checks import inspect
from ..timing.timeline import milliseconds, timecode


def digest(data):
    return hashlib.sha256(data).hexdigest()


def caption_text(value):
    return escape(value, quote=False)


def render_track(project, language):
    timeline = project.timeline
    speaker_names = dict(project.speakers)
    lines = ["WEBVTT", ""]
    entries = []
    for cue in project.track_cues(language):
        start_tick, end_tick = timeline.tick(cue.start), timeline.tick(cue.end)
        start = milliseconds(start_tick, timeline.clock)
        end = milliseconds(end_tick, timeline.clock)
        if start == end:
            raise ValueError(f"{cue.id}: nonempty interval collapses at millisecond precision")
        voice = caption_text(" ".join(speaker_names[cue.speaker].split()))
        # A literal blank would terminate a WebVTT cue, so encode it as a space entity.
        body = "\n".join(caption_text(line) if line.strip() else "&#32;"
                         for line in cue.text.splitlines())
        position = "line:0%" if cue.lane == "top" else "line:90%"
        ordinal = len(entries) + 1
        lines.extend((str(ordinal), f"{timecode(start)} --> {timecode(end)} {position}",
                      f"<v {voice}>{body}</v>", ""))
        entries.append({"id": cue.id, "ordinal": ordinal, "parent": cue.parent, "speaker": cue.speaker,
                        "lane": cue.lane, "frames": [cue.start, cue.end],
                        "ticks": [start_tick, end_tick], "milliseconds": [start, end]})
    return ("\n".join(lines) + "\n").encode("utf-8"), entries


def publish(project, destination, languages=None):
    """Publish a new named output directory in an existing parent."""
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"{destination.name} already exists")
    languages = tuple(track.language for track in project.tracks) if languages is None else tuple(languages)
    if not languages or len(set(languages)) != len(languages):
        raise ValueError("select one or more distinct tracks")
    serialized = json.dumps(project_data(project), sort_keys=True, ensure_ascii=False).encode("utf-8")
    timeline = project.timeline
    evidence = {
        "title": project.title, "version": project.version, "project_sha256": digest(serialized),
        "clock": timeline.clock, "render_frames": len(timeline.frames),
        "render_ticks": timeline.boundaries[-1], "cuts": list(timeline.cuts), "tracks": {},
        "markers": [{**asdict(marker), "tick": timeline.tick(marker.frame)} for marker in project.markers],
        "losses": [asdict(loss) for loss in project.losses],
        "findings": [asdict(finding) for finding in inspect(project, languages)],
    }
    with TemporaryDirectory(prefix=".cutcaption-", dir=destination.parent) as staging:
        package = Path(staging) / "package"
        package.mkdir()
        for language in languages:
            data, entries = render_track(project, language)
            name = language + ".vtt"
            (package / name).write_bytes(data)
            evidence["tracks"][language] = {"file": name, "sha256": digest(data), "cues": entries}
        audit = json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
        (package / "review.json").write_bytes(audit.encode("utf-8"))
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"{destination.name} already exists")
        package.rename(destination)
    return evidence
