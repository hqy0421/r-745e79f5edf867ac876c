import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock


class DesktopTests(TestCase):
    def setUp(self):
        if importlib.util.find_spec("tkinter") is None:
            self.skipTest("Tkinter not installed")
        try:
            import tkinter as tk
        except ImportError as error:
            self.skipTest(f"Tkinter unavailable: {error}")
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.addCleanup(root.destroy)
        root.withdraw()
        self.root = root

    def test_desktop_edit_check_conform_and_export_controls(self):
        import tkinter as tk
        from tkinter import ttk

        from cutcaption.cues import load_project
        from cutcaption.desktop import EXAMPLES, Workbench

        def button(container, name):
            children = list(container.winfo_children())
            while children:
                child = children.pop()
                if isinstance(child, ttk.Button) and child.cget("text") == name:
                    return child
                children.extend(child.winfo_children())
            self.fail(f"no button {name}")

        workbench = Workbench(self.root, load_project(EXAMPLES / "pilot.json"))
        self.root.update()
        workbench.rows.selection_set("en-street")
        self.root.update()
        workbench.text_field.delete("1.0", "end")
        workbench.text_field.insert("1.0", "Follow the amber lights.")
        button(self.root, "Apply caption").invoke()
        self.root.update()
        self.assertEqual(workbench.project.visible("en", 11)[0].text, "Follow the amber lights.")
        bridge = next(key for key, row in workbench.finding_rows.items() if row.rule == "shot-crossing")
        workbench.findings.selection_set(bridge)
        self.root.update()
        self.assertEqual(workbench.frame, 6)

        with mock.patch("cutcaption.desktop.filedialog.askopenfilename",
                        return_value=str(EXAMPLES / "revision-b.json")):
            button(self.root, "Load cut decision").invoke()
        self.assertEqual(workbench.project.version, "cut-a")
        popup = next(child for child in self.root.winfo_children() if isinstance(child, tk.Toplevel))
        button(popup, "Accept conform").invoke()
        self.root.update()
        self.assertEqual(workbench.project.version, "cut-b")
        self.assertEqual(workbench.project.visible("en", 1)[0].text, "Follow the amber lights.")
        self.assertEqual(workbench.project.visible("en", 7), [])

        with TemporaryDirectory() as directory:
            with mock.patch("cutcaption.desktop.filedialog.askdirectory", return_value=directory), \
                    mock.patch("cutcaption.desktop.simpledialog.askstring", return_value="release"):
                button(self.root, "Export all tracks").invoke()
            self.assertEqual({path.name for path in (Path(directory) / "release").iterdir()},
                             {"en.vtt", "zh.vtt", "review.json"})

    def test_sound_cue_editor_disables_speaker_and_keeps_type(self):
        from tkinter import ttk

        from cutcaption.cues import load_project
        from cutcaption.desktop import EXAMPLES, Workbench

        def button(container, name):
            children = list(container.winfo_children())
            while children:
                child = children.pop()
                if isinstance(child, ttk.Button) and child.cget("text") == name:
                    return child
                children.extend(child.winfo_children())
            self.fail(f"no button {name}")

        workbench = Workbench(self.root, load_project(EXAMPLES / "pilot.json"))
        self.root.update()
        workbench.new_cue()
        workbench.kind_field.set("sound")
        workbench.toggle_kind()
        self.assertEqual(str(workbench.speaker_field.cget("state")), "disabled")
        workbench.text_field.insert("1.0", "(wind)")
        before = len(workbench.project.cues)
        button(self.root, "Apply caption").invoke()
        self.root.update()
        self.assertEqual(len(workbench.project.cues), before + 1)
        cue = next(cue for cue in workbench.project.cues if cue.text == "(wind)")
        self.assertTrue(cue.is_sound)
        # Reopening the sound cue reflects its type and keeps the speaker field disabled.
        workbench.rows.selection_set(cue.id)
        workbench.choose_cue()
        self.assertEqual(workbench.kind_field.get(), "sound")
        self.assertEqual(str(workbench.speaker_field.cget("state")), "disabled")


    def test_review_menu_catalog_markers_notes_import_and_snapshot_comparison(self):
        import tkinter as tk

        from cutcaption.desktop import EXAMPLES, Workbench
        from cutcaption.model.project import load_project

        work = Workbench(self.root, load_project(EXAMPLES / "pilot.json"))
        self.root.update()
        menu = self.root.nametowidget(self.root["menu"])
        review = self.root.nametowidget(menu.entrycget("Review", "menu"))

        def open_window(label):
            before = set(self.root.winfo_children())
            review.invoke(label)
            self.root.update()
            return next(child for child in self.root.winfo_children()
                        if child not in before and isinstance(child, tk.Toplevel))

        for title in ("Find captions…", "Timeline source register…", "Review track coverage…",
                      "Compare languages…", "Speaker workload…", "Edit timeline markers…",
                      "Project settings…"):
            open_window(title).destroy()

        with TemporaryDirectory() as directory:
            target = Path(directory)
            notes = target / "review.json"
            with mock.patch("cutcaption.workspace.notes_window.filedialog.asksaveasfilename",
                            return_value=str(notes)):
                open_window("Caption review notes…").destroy()
            with mock.patch("cutcaption.workspace.comparison_window.filedialog.askopenfilename",
                            return_value=str(EXAMPLES / "pilot.json")):
                open_window("Compare project snapshots…").destroy()
            with mock.patch("cutcaption.workspace.release_reports.filedialog.askopenfilename",
                            return_value=str(EXAMPLES / "revision-b.json")):
                open_window("Preview conform impact…").destroy()
            source = target / "translation.srt"
            source.write_text("1\n00:00:00,000 --> 00:00:00,100\nFirst draft.\n", encoding="utf-8")
            with mock.patch("cutcaption.workspace.subrip_window.filedialog.askopenfilename", return_value=str(source)):
                dialog = open_window("Import SubRip subtitles…")
            toolbar = next(frame for frame in dialog.winfo_children()
                           if any(getattr(child, "cget", None) and child.winfo_class() == "TButton"
                                  and child.cget("text") == "Import ready subtitles"
                                  for child in frame.winfo_children()))
            next(child for child in toolbar.winfo_children()
                 if child.winfo_class() == "TButton" and child.cget("text") == "Import ready subtitles").invoke()
            self.root.update()
            self.assertIn("First draft.", [cue.text for cue in work.project.cues])
