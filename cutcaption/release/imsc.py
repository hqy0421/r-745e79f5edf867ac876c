"""Render an IMSC 1.2 text profile document from one language track.

The document carries the same source cue ids, the same millisecond intervals and
the same speaker/sound distinctions as the paired WebVTT file, so a downstream
player or reconciliation job can compare the two deliveries cue by cue.
"""

from xml.sax.saxutils import escape

from ..timing.timeline import timecode

PROFILE = "http://www.w3.org/ns/ttml/profile/imsc1.2/text"
TT = "http://www.w3.org/ns/ttml"
TTM = "http://www.w3.org/ns/ttml#metadata"
TTP = "http://www.w3.org/ns/ttml#parameter"
TTS = "http://www.w3.org/ns/ttml#styling"

LANE_REGION = {"top": "top", "bottom": "bottom"}


def xml_text(value):
    """Escape text for attribute or element content."""
    return escape(value, {"'": "&apos;", '"': "&quot;"})


def cue_paragraphs(cue):
    """Return (span attributes, escaped text) pairs, one per source text line."""
    paragraphs = []
    for line in cue.text.splitlines():
        if line.strip():
            paragraphs.append(("", xml_text(line)))
        else:
            # A literal blank line collapses unless whitespace is preserved.
            paragraphs.append((' xml:space="preserve"', " "))
    return paragraphs


def render_imsc(project, language, entries):
    """Build IMSC bytes. ``entries`` are the shared timing rows from the VTT pass."""
    speaker_names = dict(project.speakers)
    speakers = tuple(dict.fromkeys(entry["speaker"] for entry in entries
                                   if entry["kind"] == "dialogue"))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<tt xmlns="{TT}" xmlns:ttm="{TTM}" xmlns:ttp="{TTP}" xmlns:tts="{TTS}"',
        f'  ttp:profile="{PROFILE}" xml:lang="{xml_text(language)}"',
        '  ttp:timeBase="media">',
        "  <head>",
    ]
    if speakers:
        lines.append("    <metadata>")
        for speaker in speakers:
            name = xml_text(" ".join(speaker_names[speaker].split()))
            lines.append(f'      <ttm:agent xml:id="{xml_text(speaker)}" ttm:name="{name}"/>')
        lines.append("    </metadata>")
    lines.extend([
        '    <styling>',
        '      <style xml:id="base" tts:fontFamily="sansSerif" tts:fontSize="100%"',
        '             tts:textAlign="center" tts:color="white" tts:backgroundColor="rgba(0,0,0,128)"/>',
        '      <style xml:id="dialogue" tts:fontStyle="normal"/>',
        '      <style xml:id="sound" tts:fontStyle="italic" tts:textDecoration="underline"/>',
        "    </styling>",
        "    <layout>",
        '      <region xml:id="top" tts:origin="10% 5%" tts:extent="80% 20%"/>',
        '      <region xml:id="bottom" tts:origin="10% 75%" tts:extent="80% 20%"/>',
        "    </layout>",
        "  </head>",
        "  <body>",
        '    <div style="base">',
    ])
    by_id = {cue.id: cue for cue in project.track_cues(language)}
    for entry in entries:
        cue = by_id[entry["id"]]
        begin, end = timecode(entry["milliseconds"][0]), timecode(entry["milliseconds"][1])
        style = "sound" if cue.is_sound else "dialogue"
        attributes = (f'xml:id="{xml_text(cue.id)}" begin="{begin}" end="{end}" '
                      f'region="{LANE_REGION[cue.lane]}" style="{style}"')
        if cue.is_sound:
            attributes += ' ttm:role="x-sound"'
        else:
            attributes += f' ttm:agent="#{xml_text(cue.speaker)}"'
        lines.append(f'      <p {attributes}>')
        lines.extend(f'        <span{extra}>{paragraph}</span>'
                     for extra, paragraph in cue_paragraphs(cue))
        lines.append("      </p>")
    lines.extend(("    </div>", "  </body>", "</tt>", ""))
    return "\n".join(lines).encode("utf-8")
