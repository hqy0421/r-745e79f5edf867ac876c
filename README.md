# CutCaption

An offline Tkinter workbench for editing timed subtitles against a synthetic film timeline,
conforming them to a revised cut, and delivering language tracks with review evidence.

## Run

Use Python 3.11 or newer with Tkinter and an available graphical display. This project uses
only the standard library. From the repository root:

```text
python -m cutcaption
python -m unittest discover -s tests -v
```

On Linux, install the Tk package that matches the interpreter and run the desktop test inside
a graphical session or via `xvfb-run -a python -m unittest discover -s tests -v`.
The test reports a skip when Tk or the display is unavailable. Headless business tests still run.

## Try the included project

1. The app opens **The Lantern Rehearsal**, cut A. Use Play or scrub across a shot boundary.
   The moving dot, shot title and source frame form the project's generated silent footage.
2. Switch between English and Chinese. Select a caption and change the text, speaker, lane
   or the integer frame boundaries. Apply caption commits the edit. Save project writes JSON.
3. Use Run checks, then select the shot-crossing issue for the English bridge caption to seek to the cut point.
4. Load cut decision and choose `examples/revision-b.json`. The preview shows target ranges and
   removed old frames. Accept it to move the street sequence forward and stretch two of its frames.
   The street caption and turn marker shift with that use. No captions from the removed ticket
   booth inherit into the new ticket insert, even though it shows the same source material.
5. Choose Export all tracks, an existing parent and a new folder name. The result is `en.vtt`,
   `zh.vtt` and `review.json`. The single-track action uses the selected track. The review
   file lists exact timings, issues, missing frames and SHA-256 digests for caption files.
   The English track also contains the `en-hum` sound cue, which the desktop shows without a
   speaker prefix and exports through `publish-imsc` as a paired `en.vtt`/`en.ttml` entry.

## Time and interchange

A project clock is ticks per second. Source PTS starts at zero and accumulates source durations,
whereas program time accumulates the render durations of ordered shot uses. On variable-frame-rate
media, nominal rate is informational. Timeline intervals use zero-based, half-open frame boundaries
and the last boundary is valid as an end. Markers and cursor positions identify rendered frames.

Project JSON schema 1 retains media durations, ordered shot uses, speaker names, language profiles,
caption lanes and frame ranges, markers and conform loss records. A decision declares its base
and destination version and a complete replacement shot list. A shot's optional `retain` references
an old use ID and zero-based offset within it. The source media and starting frame must agree with
that reference. Reusing material without `retain` inserts fresh material. A retained old frame
may be mapped once. Consecutive inherited runs require adjacency in both versions.

Review measures characters per actual rendered second and estimates single-line display cells.
WebVTT uses nearest milliseconds with ties up, rejects a collapsed interval, and retains speaker
annotations and lanes. The package contains language-specific bytes and review evidence generated
from the same in-memory snapshot. It publishes to a new directory.

## Dual-format accessibility delivery

Two playback parties receive the same engineering content in two files per language: one WebVTT
and one IMSC 1.2 text profile document. Both formats distinguish speakers, dialogue and independent
sound cues, and both play over the same visible time interval.

A cue has a `kind` of `dialogue` (the default; schema 1 files without the field stay dialogue) or
`sound`. Dialogue keeps a credited speaker. A sound cue is an independent audio event: WebVTT
renders it without a voice tag in italic styling, while IMSC marks the paragraph
`ttm:role="x-sound"` with a distinct sound style and no `ttm:agent`. Speakers become
`ttm:agent` entries with `ttm:name`, and top/bottom lanes map to two regions.

```text
python -m cutcaption publish-imsc examples/pilot.json dual-release
python -m cutcaption verify dual-release
```

The folder holds `<lang>.vtt`, `<lang>.ttml` and one shared `review.json`. Before any dual-format
file is written, a capability gate checks every source cue. A cue fails the gate when its id is not
an XML NCName (IMSC needs it as `xml:id`; the same id is the WebVTT cue identifier), its text has
characters forbidden in XML 1.0, or its interval collapses at millisecond precision. On failure the
command names that source entry and stops, so no partial dual package is published. The ordinary
single-track `publish` path keeps its original contract, and its plain dialogue WebVTT still plays
as before.

Both files carry the source cue id and the same rounded millisecond begin/end, and the review
evidence records each cue's id, kind, speaker id and display name, lane, frame range, ticks and
milliseconds per language. `verify` digests every file and then reconciles the two players cue by
cue — id order, interval, kind and speaker — and reports the first divergence (for example
`wrong timing`, `cue id mismatch`, `kind mismatch` or `speaker mismatch`), which supports frequent
title changes and account reconciliation downstream.

```text
python -m cutcaption publish examples/pilot.json local-release
python -m cutcaption verify local-release
```

Worked example after cut B: **en-street** occupies frames [1, 4), ticks [70000, 270000) at a
120000 ticks/s clock. The **turn** marker moves to frame 2, tick 130000. Frames [6, 9) are the new
ticket insert and contain no inherited captions; `en-booth` remains in the loss evidence.

## Review tools

The Review menu includes caption search, program and source frame registers, language overlap,
track coverage, speaker workload and a read-only comparison of cuts and saved project files.
Use Project settings to add a language or speaker, or preview the effect of updated reading limits.
Edit timeline markers to leave named review points that travel with the corresponding program frames.
Caption notes are stored in a separate local JSON file and show when their referenced caption has
changed. Import SubRip subtitles previews UTF-8 SRT entries against the open cut before adding them
to a language track. Use a signed millisecond offset when the imported file starts at a different time.
Skipped duplicate or out-of-cut entries remain visible in the preview.

The same underlying checks can be run without opening the desktop.

```text
python -m cutcaption findings examples/pilot.json --language en
python -m cutcaption coverage examples/pilot.json --out coverage.csv
python -m cutcaption publish examples/pilot.json local-release
python -m cutcaption verify local-release
```
