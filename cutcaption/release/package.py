"""Publish per-language captions and evidence from the same project snapshot.

Two delivery contracts live here:

* ``publish`` renders the legacy single-track WebVTT package exactly as before,
  including numeric cue ordinals and voice tags for every caption.
* ``publish_dual`` renders the same source cues once into a shared timing row and
  emits both WebVTT and IMSC 1.2 files, after the dual-format capability gate has
  approved every source entry. Both files keep the source cue id and the same
  millisecond visible interval so players can be reconciled cue by cue.
"""

from dataclasses import asdict
from html import escape
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ..model.project import project_data
from ..quality.checks import inspect
from ..timing.timeline import milliseconds, timecode
from .dual import require_dual_formats
from .imsc import render_imsc


def digest(data):
    return hashlib.sha256(data).hexdigest()


def caption_text(value):
    return escape(value, quote=False)


def timing_rows(project, language):
    """Compute the shared source-id/timing rows used by both output formats."""
    timeline = project.timeline
    speaker_names = dict(project.speakers)
    rows = []
    for ordinal, cue in enumerate(project.track_cues(language), start=1):
        start_tick, end_tick = timeline.tick(cue.start), timeline.tick(cue.end)
        start = milliseconds(start_tick, timeline.clock)
        end = milliseconds(end_tick, timeline.clock)
        if start == end:
            raise ValueError(f"{cue.id}: nonempty interval collapses at millisecond precision")
        rows.append({
            "id": cue.id, "ordinal": ordinal, "parent": cue.parent, "speaker": cue.speaker,
            "speaker_name": speaker_names[cue.speaker] if cue.kind == "dialogue" else None,
            "kind": cue.kind, "lane": cue.lane, "frames": [cue.start, cue.end],
            "ticks": [start_tick, end_tick], "milliseconds": [start, end],
        })
    return rows


def render_track(project, language):
    """Legacy WebVTT output: numeric ordinals; dialogue keeps its voice tag."""
    speaker_names = dict(project.speakers)
    cues = {cue.id: cue for cue in project.track_cues(language)}
    lines = ["WEBVTT", ""]
    entries = timing_rows(project, language)
    for entry in entries:
        cue = cues[entry["id"]]
        start, end = entry["milliseconds"]
        # A literal blank would terminate a WebVTT cue, so encode it as a space entity.
        body = "\n".join(caption_text(line) if line.strip() else "&#32;"
                         for line in cue.text.splitlines())
        position = "line:0%" if cue.lane == "top" else "line:90%"
        if cue.is_sound:
            rendered = f"<i>{body}</i>"
        else:
            voice = caption_text(" ".join(speaker_names[cue.speaker].split()))
            rendered = f"<v {voice}>{body}</v>"
        lines.extend((str(entry["ordinal"]), f"{timecode(start)} --> {timecode(end)} {position}",
                      rendered, ""))
    return ("\n".join(lines) + "\n").encode("utf-8"), entries


def render_dual_vtt(project, language, entries):
    """WebVTT for dual delivery: source cue ids and explicit sound styling."""
    speaker_names = dict(project.speakers)
    cues = {cue.id: cue for cue in project.track_cues(language)}
    lines = ["WEBVTT", ""]
    for entry in entries:
        cue = cues[entry["id"]]
        start, end = entry["milliseconds"]
        body = "\n".join(caption_text(line) if line.strip() else "&#32;"
                         for line in cue.text.splitlines())
        position = "line:0%" if cue.lane == "top" else "line:90%"
        settings = position + (" i" if cue.is_sound else "")
        lines.append(caption_text(cue.id))
        lines.append(f"{timecode(start)} --> {timecode(end)} {settings}")
        if cue.is_sound:
            # Independent sound cue: no speaker voice, italic styling carries the role.
            lines.append(f"<i>{body}</i>")
        else:
            voice = caption_text(" ".join(speaker_names[cue.speaker].split()))
            lines.append(f"<v {voice}>{body}</v>")
        lines.append("")
    return ("\n".join(lines) + "\n").encode("utf-8")


def evidence_header(project, languages, findings):
    timeline = project.timeline
    serialized = json.dumps(project_data(project), sort_keys=True, ensure_ascii=False).encode("utf-8")
    return {
        "title": project.title, "version": project.version, "project_sha256": digest(serialized),
        "clock": timeline.clock, "render_frames": len(timeline.frames),
        "render_ticks": timeline.boundaries[-1], "cuts": list(timeline.cuts), "tracks": {},
        "markers": [{**asdict(marker), "tick": timeline.tick(marker.frame)} for marker in project.markers],
        "losses": [asdict(loss) for loss in project.losses],
        "findings": [asdict(finding) for finding in findings],
    }


def write_package(destination, evidence, files):
    with TemporaryDirectory(prefix=".cutcaption-", dir=destination.parent) as staging:
        package = Path(staging) / "package"
        package.mkdir()
        for name, data in files:
            (package / name).write_bytes(data)
        audit = json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
        (package / "review.json").write_bytes(audit.encode("utf-8"))
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"{destination.name} already exists")
        package.rename(destination)


def publish(project, destination, languages=None):
    """Publish a new named output directory in an existing parent."""
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"{destination.name} already exists")
    languages = tuple(track.language for track in project.tracks) if languages is None else tuple(languages)
    if not languages or len(set(languages)) != len(languages):
        raise ValueError("select one or more distinct tracks")
    evidence = evidence_header(project, languages, inspect(project, languages))
    files = []
    for language in languages:
        data, entries = render_track(project, language)
        name = language + ".vtt"
        files.append((name, data))
        evidence["tracks"][language] = {"file": name, "sha256": digest(data), "cues": entries}
    write_package(destination, evidence, files)
    return evidence


def publish_dual(project, destination, languages=None):
    """Publish paired WebVTT + IMSC files, stopping unless every cue is dual-capable."""
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"{destination.name} already exists")
    languages = tuple(track.language for track in project.tracks) if languages is None else tuple(languages)
    if not languages or len(set(languages)) != len(languages):
        raise ValueError("select one or more distinct tracks")
    # The gate names the blocking source entry and raises before anything is written.
    require_dual_formats(project, languages)
    evidence = evidence_header(project, languages, inspect(project, languages))
    evidence["formats"] = {"webvtt": ".vtt", "imsc": ".ttml", "profile": "imsc1.2-text"}
    files = []
    for language in languages:
        entries = timing_rows(project, language)
        vtt = render_dual_vtt(project, language, entries)
        ttml = render_imsc(project, language, entries)
        vtt_name, ttml_name = language + ".vtt", language + ".ttml"
        files.extend(((vtt_name, vtt), (ttml_name, ttml)))
        evidence["tracks"][language] = {
            "webvtt": {"file": vtt_name, "sha256": digest(vtt)},
            "imsc": {"file": ttml_name, "sha256": digest(ttml)},
            "cues": entries,
        }
    write_package(destination, evidence, files)
    return evidence
