"""Capability gate for dual-format (WebVTT + IMSC) accessibility delivery.

Every source cue must be expressible in *both* output formats. A cue that one
format cannot carry is reported against its source entry id, and the caller must
abort the dual-format delivery before any output file is written. The plain
single-track WebVTT path keeps its original, more permissive contract.
"""

from dataclasses import dataclass
import re

from ..timing.timeline import milliseconds

# NCName as used by IMSC xml:id: letter/underscore first, then name characters.
_NCNAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]*$")


@dataclass(frozen=True)
class GateError:
    cue_id: str
    language: str
    reason: str


def is_ncname(value):
    return bool(_NCNAME.fullmatch(value))


def is_xml_char(code):
    """Whether a Unicode code point is a legal XML 1.0 character."""
    return code in (0x09, 0x0A, 0x0D) or 0x20 <= code <= 0xD7FF or \
        0xE000 <= code <= 0xFFFD or 0x10000 <= code <= 0x10FFFF


def has_xml_text(value):
    return all(is_xml_char(ord(char)) for char in value)


def gate_cue(cue, timeline):
    """Return the reasons one source cue cannot be delivered in both formats."""
    reasons = []
    if not is_ncname(cue.id):
        reasons.append("cue id is not an XML NCName, so IMSC cannot use it as xml:id")
    if not has_xml_text(cue.text):
        reasons.append("caption text contains characters forbidden in XML 1.0")
    start = milliseconds(timeline.tick(cue.start), timeline.clock)
    end = milliseconds(timeline.tick(cue.end), timeline.clock)
    if start == end:
        reasons.append("nonempty interval collapses at millisecond precision")
    return tuple(reasons)


def preflight(project, languages):
    """Check every selected track; nothing is written when any cue fails."""
    errors = []
    for language in languages:
        project.track(language)
        for cue in project.track_cues(language):
            errors.extend(GateError(cue.id, language, reason)
                          for reason in gate_cue(cue, project.timeline))
    return tuple(errors)


def require_dual_formats(project, languages):
    """Raise ValueError naming the first source entry that blocks dual delivery."""
    errors = preflight(project, languages)
    if errors:
        first = errors[0]
        detail = "; ".join(error.reason for error in errors if error.cue_id == first.cue_id)
        raise ValueError(
            f"dual-format delivery stopped: source cue {first.cue_id} ({first.language}) "
            f"cannot be expressed in both formats: {detail}"
        )
