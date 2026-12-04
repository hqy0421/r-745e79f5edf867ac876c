"""Maintain language review profiles and credited speakers for an open project."""

from dataclasses import replace
import re

from .project import Track


def project_identity(project, title):
    clean = title.strip()
    if not clean:
        raise ValueError("Enter a project title.")
    return replace(project, title=clean)


def store_speaker(project, key, title, *, prior=None):
    key = key.strip()
    title = title.strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}", key):
        raise ValueError("Use letters, digits, hyphens or underscores for the speaker ID.")
    if not title:
        raise ValueError("Enter the credited speaker name.")
    speakers = dict(project.speakers)
    if prior and prior not in speakers:
        raise ValueError("The selected speaker is no longer present.")
    if key in speakers and key != prior:
        raise ValueError(f"Speaker ID {key} is already in use.")
    if prior is None:
        return replace(project, speakers=(*project.speakers, (key, title)))
    updated = tuple((key, title) if identifier == prior else (identifier, name)
                    for identifier, name in project.speakers)
    cues = tuple(replace(cue, speaker=key) if cue.speaker == prior else cue for cue in project.cues)
    return replace(project, speakers=updated, cues=cues)


def remove_speaker(project, key):
    if key not in dict(project.speakers):
        raise ValueError("Choose a speaker from the catalog.")
    if len(project.speakers) == 1:
        raise ValueError("Keep at least one speaker in the project.")
    attached = sum(cue.speaker == key for cue in project.cues)
    if attached:
        raise ValueError(f"{attached} captions still refer to this speaker.")
    return replace(project, speakers=tuple(pair for pair in project.speakers if pair[0] != key))


def store_track(project, language, title, max_cps, max_cells, max_lines, *, prior=None):
    language = language.strip().lower()
    title = title.strip()
    if not title:
        raise ValueError("Enter a track title.")
    profile = Track(language, title, max_cps, max_cells, max_lines)
    languages = {track.language for track in project.tracks}
    if prior and prior not in languages:
        raise ValueError("The selected language track is no longer present.")
    if language in languages and prior != language:
        raise ValueError(f"Track {language} already exists.")
    if prior is None:
        return replace(project, tracks=(*project.tracks, profile))
    tracks = tuple(profile if track.language == prior else track for track in project.tracks)
    cues = tuple(replace(cue, language=language) if cue.language == prior else cue for cue in project.cues)
    return replace(project, tracks=tracks, cues=cues)


def remove_track(project, language):
    project.track(language)
    if len(project.tracks) == 1:
        raise ValueError("Keep at least one language track in the project.")
    attached = len(project.track_cues(language))
    if attached:
        raise ValueError(f"Track {language} contains {attached} captions.")
    return replace(project, tracks=tuple(track for track in project.tracks if track.language != language))


def field_counts(project):
    languages = {track.language: 0 for track in project.tracks}
    speakers = {key: 0 for key, _ in project.speakers}
    for cue in project.cues:
        languages[cue.language] += 1
        speakers[cue.speaker] += 1
    return languages, speakers
