"""Keep editorial review notes tied to an observed caption and cut."""

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4


@dataclass(frozen=True)
class Note:
    id: str
    cut: str
    cue: str
    fingerprint: str
    frame: int
    author: str
    text: str
    priority: str
    created: str
    closed: str | None = None
    resolution: str | None = None


@dataclass(frozen=True)
class NoteView:
    note: Note
    state: str
    language: str
    text: str


PRIORITIES = ("Studio", "Urgent", "Delivery")


def cue_fingerprint(cue):
    data = json.dumps(asdict(cue), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_text(value, description, maximum):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise ValueError(f"Enter {description} using at most {maximum} characters.")
    return value.strip()


def review_note(project, cue_id, frame, author, text, priority):
    cue = next((row for row in project.cues if row.id == cue_id), None)
    if not cue or not cue.start <= frame < cue.end:
        raise ValueError("Choose a position inside the caption before writing a note.")
    if priority not in PRIORITIES:
        raise ValueError("Choose a review priority.")
    return Note(uuid4().hex, project.version, cue.id, cue_fingerprint(cue), frame,
                validate_text(author, "a reviewer", 80),
                validate_text(text, "a review note", 1000), priority, utc_now())


def resolve_note(records, identifier, explanation):
    note = next((item for item in records if item.id == identifier), None)
    if note is None or note.closed is not None:
        raise ValueError("Select an unresolved note.")
    result = validate_text(explanation, "a resolution", 1000)
    return tuple(replace(item, closed=utc_now(), resolution=result) if item.id == identifier else item
                 for item in records)


def note_directory(project, records, kind=None, query=""):
    current = {item.id: item for item in project.cues}
    rows = []
    words = query.casefold().split()
    for item in records:
        cue = current.get(item.cue)
        if cue is None:
            state = "Missing caption"
        elif item.cut != project.version or item.fingerprint != cue_fingerprint(cue):
            state = "Different cut or edit"
        else:
            state = "Current"
        if kind == "Open" and item.closed or kind == "Resolved" and not item.closed:
            continue
        if kind == "Changed" and state == "Current":
            continue
        haystack = " ".join((item.cue, item.author, item.text, item.resolution or "",
                             cue.text if cue else "")).casefold()
        if all(word in haystack for word in words):
            rows.append(NoteView(item, state, cue.language if cue else "", cue.text if cue else ""))
    rows.sort(key=lambda row: (bool(row.note.closed), row.note.priority != "Urgent",
                              row.note.cut, row.note.frame, row.note.id))
    return tuple(rows)


def read_notes(target):
    target = Path(target)
    if not target.exists():
        return ()
    if target.stat().st_size > 5 * 1024**2:
        raise ValueError("The review note file exceeds 5 MiB.")
    content = json.loads(target.read_bytes())
    if not isinstance(content, dict) or content.get("format") != "cutcaption-notes/1":
        raise ValueError("Unknown review note format.")
    records = tuple(Note(**item) for item in content["notes"])
    if any(not isinstance(item.id, str) or not item.id or item.priority not in PRIORITIES for item in records):
        raise ValueError("The review note file contains an invalid note.")
    if len({item.id for item in records}) != len(records):
        raise ValueError("The review note file contains repeated identifiers.")
    return records


def save_notes(target, records):
    target = Path(target)
    data = {"format": "cutcaption-notes/1", "notes": [asdict(item) for item in records]}
    path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, suffix=".json", delete=False) as temp:
            path = Path(temp.name)
            json.dump(data, temp, ensure_ascii=False, indent=2)
            temp.write("\n")
        path.replace(target)
    finally:
        if path:
            path.unlink(missing_ok=True)
