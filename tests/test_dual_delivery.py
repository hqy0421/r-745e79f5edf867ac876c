"""Dual-format accessibility delivery: gate, paired rendering and reconciliation."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from cutcaption.cues import Cue, load_project
from cutcaption.delivery import preflight, publish, publish_dual
from cutcaption.release.imsc import PROFILE
from cutcaption.release.inspection import (
    inspect_release, inspect_ttml_cues, inspect_vtt_cues,
)
from cutcaption.timeline import Media, Shot, Timeline

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TT = "{http://www.w3.org/ns/ttml}"
TTM = "{http://www.w3.org/ns/ttml#metadata}"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"


class DualDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.project = load_project(EXAMPLES / "pilot.json")
        self.sound = Cue(id="en-bell", language="en", speaker="guide", start=3, end=4,
                         text="(bell ringing)", lane="top", kind="sound")
        self.project = self.project.edit_cue(None, self.sound)

    def test_sound_cue_round_trips_through_project_json(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "project.json"
            from cutcaption.cues import save_project
            save_project(self.project, path)
            reopened = load_project(path)
            self.assertTrue(next(cue for cue in reopened.cues if cue.id == "en-bell").is_sound)
            # Schema 1 files without a kind field default to dialogue.
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(next(cue for cue in raw["cues"] if cue["id"] == "en-welcome")["kind"],
                             "dialogue")

    def test_invalid_kind_is_rejected(self):
        bad = replace(self.sound, id="en-bell-bad", kind="narration")
        with self.assertRaisesRegex(ValueError, "kind"):
            self.project.edit_cue(None, bad)

    def test_gate_collects_every_blocking_source_entry(self):
        bad_id = replace(self.project, cues=(*self.project.cues, Cue(
            id="1-bad", language="en", speaker="guide", start=0, end=2, text="Hi")))
        errors = preflight(bad_id, ("en",))
        self.assertEqual([error.cue_id for error in errors], ["1-bad"])
        self.assertIn("NCName", errors[0].reason)

        bad_text = replace(self.project, cues=(*self.project.cues, Cue(
            id="en-ctrl", language="en", speaker="guide", start=0, end=2, text="Hi\x01there")))
        self.assertTrue(any("XML 1.0" in error.reason for error in preflight(bad_text, ("en",))))
        medium = Media("synthetic", "Synthetic", "#123456", (24, 1), (0, 1, 2, 3))
        collapsed = Timeline(120000, (medium,), (Shot("tiny", "synthetic", 0, (1, 1, 1)),))
        short = replace(self.project, timeline=collapsed, markers=(),
                        cues=(Cue("short", "en", "guide", 0, 1, "Hi"),))
        self.assertTrue(any("collapses" in error.reason for error in preflight(short, ("en",))))

    def test_gate_stops_dual_delivery_without_writing_files(self):
        bad = replace(self.project, cues=(*self.project.cues, Cue(
            id="bad id", language="en", speaker="guide", start=0, end=2, text="Hi")))
        with TemporaryDirectory() as directory:
            destination = Path(directory) / "blocked"
            with self.assertRaisesRegex(ValueError, "bad id"):
                publish_dual(bad, destination)
            self.assertEqual(list(Path(directory).iterdir()), [])
            # The plain WebVTT contract still plays the same dialogue cues.
            legacy = Path(directory) / "legacy"
            publish(bad, legacy, ("en",))
            self.assertEqual(sorted(path.name for path in legacy.iterdir()), ["en.vtt", "review.json"])

    def test_paired_files_share_ids_intervals_and_roles(self):
        with TemporaryDirectory() as directory:
            destination = Path(directory) / "dual"
            publish_dual(self.project, destination, ("en",))
            self.assertEqual(sorted(path.name for path in destination.iterdir()),
                             ["en.ttml", "en.vtt", "review.json"])
            vtt_rows = {row[0]: row for row in inspect_vtt_cues((destination / "en.vtt").read_bytes())}
            ttml_rows = {row[0]: row for row in inspect_ttml_cues((destination / "en.ttml").read_bytes())}
            self.assertEqual(set(vtt_rows), set(ttml_rows))
            for cue_id in vtt_rows:
                self.assertEqual(vtt_rows[cue_id][1:4], ttml_rows[cue_id][1:4])
            self.assertEqual(vtt_rows["en-bell"][3:], ("sound", None))
            self.assertEqual(ttml_rows["en-bell"][3:], ("sound", None))
            self.assertEqual(ttml_rows["en-welcome"][3:], ("dialogue", "guide"))
            self.assertEqual(vtt_rows["en-welcome"][3:], ("dialogue", "Guide"))

    def test_imsc_document_structure(self):
        with TemporaryDirectory() as directory:
            destination = Path(directory) / "dual"
            publish_dual(self.project, destination, ("en",))
            root = ET.fromstring((destination / "en.ttml").read_bytes())
            self.assertEqual(root.attrib["{http://www.w3.org/ns/ttml#parameter}profile"], PROFILE)
            self.assertEqual(root.attrib["{http://www.w3.org/XML/1998/namespace}lang"], "en")
            agents = {agent.attrib[XML_ID]: agent.attrib[f"{TTM}name"]
                      for agent in root.iter(f"{TTM}agent")}
            self.assertEqual(agents, {"guide": "Guide", "keeper": "Keeper"})
            paragraphs = list(root.iter(f"{TT}p"))
            bell = next(p for p in paragraphs if p.attrib[XML_ID] == "en-bell")
            self.assertEqual(bell.get(f"{TTM}role"), "x-sound")
            self.assertIsNone(bell.get(f"{TTM}agent"))
            welcome = next(p for p in paragraphs if p.attrib[XML_ID] == "en-welcome")
            self.assertEqual(welcome.get(f"{TTM}agent"), "#guide")
            self.assertEqual("".join(welcome.itertext()).strip(), "Mind the lantern.")
            self.assertEqual(PROFILE, "http://www.w3.org/ns/ttml/profile/imsc1.2/text")

    def test_dual_vtt_uses_source_ids_and_sound_styling(self):
        with TemporaryDirectory() as directory:
            destination = Path(directory) / "dual"
            publish_dual(self.project, destination, ("en",))
            content = (destination / "en.vtt").read_text("utf-8")
            self.assertIn("en-bell\n", content)
            bell_block = next(block for block in content.split("\n\n") if block.startswith("en-bell"))
            self.assertIn("<i>(bell ringing)</i>", bell_block)
            self.assertNotIn("<v ", bell_block)
            welcome_block = next(block for block in content.split("\n\n") if block.startswith("en-welcome"))
            self.assertIn("<v Guide>", welcome_block)

    def test_review_evidence_records_each_cue_for_both_formats(self):
        with TemporaryDirectory() as directory:
            destination = Path(directory) / "dual"
            evidence = publish_dual(self.project, destination, ("en",))
            record = evidence["tracks"]["en"]
            self.assertEqual(set(record), {"webvtt", "imsc", "cues"})
            for entry in record["cues"]:
                self.assertIn("kind", entry)
                self.assertIn("speaker_name", entry)
            bell = next(entry for entry in record["cues"] if entry["id"] == "en-bell")
            self.assertEqual((bell["kind"], bell["speaker_name"]), ("sound", None))
            on_disk = json.loads((destination / "review.json").read_text("utf-8"))
            for format_key in ("webvtt", "imsc"):
                data = (destination / record[format_key]["file"]).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), record[format_key]["sha256"])
            self.assertEqual(on_disk["formats"]["profile"], "imsc1.2-text")

    def test_inspection_reconciles_cue_by_cue_and_flags_tampering(self):
        with TemporaryDirectory() as directory:
            destination = Path(directory) / "dual"
            publish_dual(self.project, destination, ("en",))
            check = inspect_release(destination)
            self.assertTrue(check.dual and check.valid)
            self.assertTrue(all(row.result == "valid" for row in check.tracks))

            review_path = destination / "review.json"
            review = json.loads(review_path.read_text("utf-8"))
            ttml = destination / "en.ttml"
            ttml.write_text(ttml.read_text("utf-8").replace(
                'end="00:00:01.667"', 'end="00:00:01.500"', 1), encoding="utf-8")
            review["tracks"]["en"]["imsc"]["sha256"] = hashlib.sha256(ttml.read_bytes()).hexdigest()
            review_path.write_text(json.dumps(review), encoding="utf-8")
            check = inspect_release(destination)
            self.assertFalse(check.valid)
            self.assertIn("wrong timing", [row.result for row in check.tracks])

    def test_kind_mismatch_between_formats_is_reported(self):
        with TemporaryDirectory() as directory:
            destination = Path(directory) / "dual"
            publish_dual(self.project, destination, ("en",))
            review_path = destination / "review.json"
            review = json.loads(review_path.read_text("utf-8"))
            vtt_path = destination / "en.vtt"
            vtt = vtt_path.read_text("utf-8").replace(
                "<i>(bell ringing)</i>", "<v Guide>(bell ringing)</v>", 1)
            vtt_path.write_text(vtt, encoding="utf-8")
            review["tracks"]["en"]["webvtt"]["sha256"] = hashlib.sha256(vtt.encode("utf-8")).hexdigest()
            review_path.write_text(json.dumps(review), encoding="utf-8")
            check = inspect_release(destination)
            self.assertFalse(check.valid)
            self.assertIn("kind mismatch", [row.result for row in check.tracks])

    def test_legacy_package_and_multiline_blank_line_handling(self):
        multiline = Cue(id="en-multi", language="en", speaker="guide", start=4, end=7,
                        text="First line.\n\nThird line.", lane="bottom")
        project = self.project.edit_cue(None, multiline)
        with TemporaryDirectory() as directory:
            legacy = Path(directory) / "legacy"
            publish(project, legacy, ("en",))
            self.assertTrue(inspect_release(legacy).valid)
            dual = Path(directory) / "dual"
            publish_dual(project, dual, ("en",))
            check = inspect_release(dual)
            self.assertTrue(check.valid)
            root = ET.fromstring((dual / "en.ttml").read_bytes())
            paragraph = next(p for p in root.iter(f"{TT}p") if p.attrib[XML_ID] == "en-multi")
            spans = list(paragraph.iter(f"{TT}span"))
            self.assertEqual([span.attrib.get("{http://www.w3.org/XML/1998/namespace}space")
                              for span in spans], [None, "preserve", None])


if __name__ == "__main__":
    unittest.main()
