import hashlib
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cutcaption.conform import preview
from cutcaption.cues import Cue, load_project, read_json, save_project
from cutcaption.delivery import publish, render_track
from cutcaption.review import cell_width, inspect
from cutcaption.timeline import Media, Shot, Timeline, milliseconds, timecode

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.project = load_project(EXAMPLES / "pilot.json")
        self.decision = read_json(EXAMPLES / "revision-b.json")

    def test_frame_boundaries_and_visibility(self):
        timeline = self.project.timeline
        self.assertEqual(timeline.cuts, (6, 10))
        self.assertEqual(timeline.tick(3), 130000)
        self.assertEqual(timeline.frame_at(99999).index, 1)
        self.assertEqual(timeline.frame_at(100000).index, 2)
        self.assertEqual(timeline.frame_at(100000).source_pts, 100000)
        with self.assertRaises(ValueError):
            timeline.frame_at(timeline.boundaries[-1])
        self.assertEqual(self.project.visible("en", 2)[0].id, "en-welcome")
        self.assertEqual(self.project.visible("en", 3), [])

    def test_retime_reorders_stretches_and_drops_by_shot_use(self):
        proposal = preview(self.project, self.decision)
        result = proposal.accept(self.project)
        self.assertEqual(proposal.inherited_frames, 11)
        self.assertEqual(result.timeline.cuts, (6, 9))
        cues = {cue.id: cue for cue in result.cues}
        self.assertEqual((cues["en-street"].start, cues["en-street"].end), (1, 4))
        self.assertEqual((cues["zh-street"].language, cues["zh-street"].speaker), ("zh", "keeper"))
        self.assertEqual((result.timeline.tick(1), result.timeline.tick(4)), (70000, 270000))
        self.assertEqual(result.timeline.frames[2].source_pts, 100000)
        self.assertEqual({m.id: (m.frame, result.timeline.tick(m.frame)) for m in result.markers},
                         {"lamp": (10, 540000), "turn": (2, 130000)})
        self.assertEqual((cues["en-bridge"].start, cues["en-bridge"].end), (12, 14))
        self.assertEqual([cue for cue in result.cues if cue.start < 9 and cue.end > 6], [])
        self.assertEqual({loss.id: loss.missing for loss in result.losses},
                         {"en-welcome": (0,), "zh-welcome": (0,), "en-bridge": (6,),
                          "en-booth": (7, 8), "zh-booth": (7, 8), "en-hum": (9,),
                          "booth": (8,)})
        changed = self.project.edit_cue("en-welcome", replace(self.project.cues[0], text="Edit after preview"))
        with self.assertRaisesRegex(ValueError, "changed"):
            proposal.accept(changed)

    def test_split_fragments_do_not_bridge_lost_source_frames(self):
        cue = Cue("span", "en", "guide", 0, 5, "Across a removed frame")
        project = self.project.edit_cue(None, cue)
        decision = {
            "base_version": "cut-a", "version": "cut-split", "shots": [
                {"id": "first", "media": "terrace", "source_start": 0, "durations": [40000, 60000],
                 "retain": {"shot": "terrace-a", "offset": 0}},
                {"id": "second", "media": "terrace", "source_start": 3, "durations": [70000, 50000],
                 "retain": {"shot": "terrace-a", "offset": 3}},
            ],
        }
        revised = preview(project, decision).project
        self.assertEqual([(c.start, c.end, c.parent) for c in revised.cues if c.parent == "span"],
                         [(0, 2, "span"), (2, 4, "span")])
        self.assertIn(("span", (2,)), [(loss.id, loss.missing) for loss in revised.losses])
        decision["shots"][1] = {**decision["shots"][0], "id": "duplicate"}
        with self.assertRaisesRegex(ValueError, "used only once"):
            preview(project, decision)

    def test_language_checks_use_actual_ticks_cells_and_half_open_range(self):
        self.assertEqual(cell_width("灯e\u0301"), 3)
        before = inspect(self.project, ("en",))
        self.assertIn(("en-street", "reading-speed"), {(f.cue, f.rule) for f in before})
        self.assertIn(("en-bridge", "shot-crossing"), {(f.cue, f.rule) for f in before})
        result = preview(self.project, self.decision).project
        after = {(f.cue, f.rule) for f in inspect(result, ("en",))}
        self.assertNotIn(("en-street", "reading-speed"), after)
        self.assertNotIn(("en-bridge", "shot-crossing"), after)
        self.assertNotIn(("en-street-sign", "lane-overlap"), after)

    def test_save_reopen_and_publish_same_snapshot(self):
        result = preview(self.project, self.decision).project
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            saved = folder / "editor.json"
            save_project(result, saved)
            reopened = load_project(saved)
            self.assertEqual(reopened, result)
            package = folder / "delivery"
            evidence = publish(reopened, package)
            self.assertEqual(set(path.name for path in package.iterdir()), {"en.vtt", "zh.vtt", "review.json"})
            audit = json.loads((package / "review.json").read_text(encoding="utf-8"))
            self.assertEqual(audit["version"], "cut-b")
            self.assertEqual(audit["project_sha256"], evidence["project_sha256"])
            for language in ("en", "zh"):
                data = (package / f"{language}.vtt").read_bytes()
                self.assertEqual(audit["tracks"][language]["sha256"], hashlib.sha256(data).hexdigest())
                self.assertNotIn(b"booth", data)
                self.assertIn(b"00:00:00.583 --> 00:00:02.250", data)
            self.assertIn(b"LEFT &amp; RIGHT", (package / "en.vtt").read_bytes())
            self.assertEqual(next(cue for cue in audit["tracks"]["en"]["cues"] if cue["id"] == "en-street")["ticks"],
                             [70000, 270000])
            self.assertEqual(next(m for m in audit["markers"] if m["id"] == "turn")["tick"], 130000)
            self.assertTrue(any(loss["id"] == "en-booth" for loss in audit["losses"]))
            with self.assertRaises(FileExistsError):
                publish(reopened, package)
            self.assertEqual(audit, json.loads((package / "review.json").read_text(encoding="utf-8")))

    def test_rejected_track_or_rounding_failure_does_not_publish_partial_package(self):
        medium = Media("synthetic", "Synthetic", "#123456", (24, 1), (0, 1, 2, 3))
        timeline = Timeline(120000, (medium,), (Shot("tiny", "synthetic", 0, (1, 1, 1)),))
        project = replace(self.project, timeline=timeline, markers=(), cues=(
            Cue("short", "zh", "guide", 0, 1, "短"),
        ))
        self.assertEqual(milliseconds(60, 120000), 1)
        self.assertEqual(timecode(360000123), "100:00:00.123")
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            with self.assertRaisesRegex(ValueError, "collapses"):
                publish(project, folder / "cannot-publish")
            with self.assertRaisesRegex(ValueError, "unknown language"):
                publish(self.project, folder / "invalid-track", ("en", "fr"))
            self.assertEqual(list(folder.iterdir()), [])
        self.assertTrue(render_track(project, "en")[0].startswith(b"WEBVTT"))
