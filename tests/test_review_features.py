from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cutcaption.model.catalog import remove_speaker, remove_track, store_speaker, store_track
from cutcaption.model.comparison import compare_projects, filter_captions
from cutcaption.model.markers import adjacent_marker, marker_rows, place_marker
from cutcaption.model.project import load_project, save_project
from cutcaption.quality.decisions import note_directory, read_notes, resolve_note, review_note, save_notes
from cutcaption.release.package import publish
from cutcaption.release.subrip import parse_subrip, preview_subrip
from cutcaption.workspace.commands import main


EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "pilot.json"
SUBTITLES = """1
00:00:00,000 --> 00:00:00,200
A ruler in the rain.
Second line.

2
00:00:00,000 --> 00:00:00,200
A ruler in the rain.
Second line.

3
00:00:07,300 --> 00:00:07,400
After the cut.
"""


class ReviewFeatureTests(TestCase):
    def setUp(self):
        self.project = load_project(EXAMPLE)

    def test_subrip_keeps_multiline_text_and_rechecks_snapshot(self):
        source = parse_subrip("\ufeff" + SUBTITLES.replace("\n", "\r\n"))
        plan = preview_subrip(self.project, source, "en", self.project.speakers[0][0], "bottom")
        self.assertEqual([row.reason for row in plan.rows], ["Ready", "Duplicate caption", "Outside the cut"])
        with self.assertRaisesRegex(ValueError, "changed"):
            plan.apply(replace(self.project, title="Another title"))
        updated = plan.apply(self.project)
        cue = updated.cues[-1]
        self.assertEqual((cue.start, cue.language, cue.text), (0, "en", "A ruler in the rain.\nSecond line."))
        self.assertGreaterEqual(updated.timeline.tick(cue.end) * 1000, 200 * updated.timeline.clock)
        with self.assertRaisesRegex(ValueError, "timestamps"):
            parse_subrip(SUBTITLES.replace("00:00:00,200", "00:00:00.200"))

    def test_catalog_preserves_references_and_rejects_removing_used_groups(self):
        cue = self.project.cues[0]
        project = store_speaker(self.project, "voice-1", "Guest voice", prior=cue.speaker)
        project = store_track(project, "es", "Spanish", 22, 38, 2, prior=cue.language)
        renamed = next(row for row in project.cues if row.id == cue.id)
        self.assertEqual((renamed.speaker, renamed.language), ("voice-1", "es"))
        with self.assertRaisesRegex(ValueError, "captions"):
            remove_speaker(project, "voice-1")
        with self.assertRaisesRegex(ValueError, "contains"):
            remove_track(project, "es")

    def test_markers_round_trip_and_compare_independently_from_cues(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            updated = place_marker(self.project, "review-final", 9, "Check the room tone")
            save_project(updated, path)
            loaded = load_project(path)
        self.assertEqual(marker_rows(loaded, "room")[0].marker.frame, 9)
        self.assertEqual(adjacent_marker(loaded, 8, True).marker.id, "review-final")
        diff = compare_projects(self.project, loaded)
        self.assertEqual(diff.cues, ())
        self.assertEqual(diff.markers[0].status, "Added")
        cue = self.project.cues[0]
        diff = compare_projects(loaded, loaded.edit_cue(cue.id, replace(cue, text="Rain on set.")))
        self.assertEqual(filter_captions(diff.cues, cue.language, "Modified", "rain")[0].fields, ("text",))

    def test_notes_record_original_caption_and_close_with_a_reason(self):
        cue = self.project.cues[0]
        item = review_note(self.project, cue.id, cue.start, "Editor", "Recheck wording", "Urgent")
        with TemporaryDirectory() as temp:
            path = Path(temp) / "notes.json"
            save_notes(path, (item,))
            notes = read_notes(path)
            self.assertEqual(note_directory(self.project, notes)[0].state, "Current")
            changed = self.project.edit_cue(cue.id, replace(cue, text="A new line"))
            self.assertEqual(note_directory(changed, notes, "Changed")[0].state, "Different cut or edit")
            save_notes(path, resolve_note(notes, item.id, "Confirmed against script"))
            self.assertEqual(note_directory(changed, read_notes(path), "Resolved")[0].note.resolution,
                             "Confirmed against script")

    def test_verify_reports_real_package_and_extra_file(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            folder = path / "delivery"
            out = path / "check.csv"
            publish(self.project, folder, ("en",))
            self.assertEqual(main(["verify", str(folder), "--out", str(out)]), 0)
            self.assertIn("en,en.vtt,valid", out.read_text("utf-8-sig"))
            (folder / "additional.txt").write_text("extra", encoding="utf-8")
            self.assertEqual(main(["verify", str(folder), "--out", str(out)]), 1)
            self.assertIn("additional.txt,unlisted", out.read_text("utf-8-sig"))
