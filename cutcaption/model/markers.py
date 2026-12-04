"""Manage named review points on the program timeline."""

from dataclasses import dataclass, replace
import re

from .project import Marker


@dataclass(frozen=True)
class ReviewPoint:
    marker: Marker
    shot: str
    source: str
    source_frame: int
    tick: int


def marker_rows(project, query=""):
    terms = query.casefold().split()
    rows = []
    for marker in sorted(project.markers, key=lambda item: (item.frame, item.id)):
        frame = project.timeline.frames[marker.frame]
        fields = f"{marker.id} {marker.text} {frame.shot.id} {frame.shot.media}".casefold()
        if all(term in fields for term in terms):
            rows.append(ReviewPoint(marker, frame.shot.id, frame.shot.media,
                                    frame.source_frame, frame.start_tick))
    return tuple(rows)


def place_marker(project, identifier, frame, text, *, prior=None):
    identifier = identifier.strip()
    text = text.strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", identifier):
        raise ValueError("Use 1–64 letters, digits, hyphens or underscores for the marker ID.")
    if type(frame) is not int or not 0 <= frame < len(project.timeline.frames):
        raise ValueError("Choose a rendered frame inside the program.")
    if not text:
        raise ValueError("Enter a marker description.")
    entries = {marker.id for marker in project.markers}
    if identifier in entries and identifier != prior:
        raise ValueError(f"Marker {identifier} already exists.")
    if prior is not None and prior not in entries:
        raise ValueError("The selected marker no longer exists.")
    point = Marker(identifier, frame, text)
    if prior is None:
        return replace(project, markers=(*project.markers, point))
    return replace(project, markers=tuple(point if item.id == prior else item for item in project.markers))


def remove_marker(project, marker_id):
    if not any(item.id == marker_id for item in project.markers):
        raise ValueError("Choose a marker from the current timeline.")
    return replace(project, markers=tuple(item for item in project.markers if item.id != marker_id))


def adjacent_marker(project, frame, forward):
    points = marker_rows(project)
    if forward:
        return next((point for point in points if point.marker.frame > frame), None)
    return next((point for point in reversed(points) if point.marker.frame < frame), None)
