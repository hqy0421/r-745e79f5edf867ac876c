"""Tkinter workspace for playing, editing, conforming and publishing subtitles."""

from dataclasses import replace
from pathlib import Path
from time import monotonic_ns
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from uuid import uuid4

from ..timing.conform import preview
from ..model.project import Cue, load_project, read_json, save_project
from ..release.package import publish
from ..quality.checks import inspect
from ..timing.timeline import milliseconds, timecode

from .timeline_reports import CaptionSearch, TimelineRegister
from .quality_reports import CheckRegister, DialogueRegister, LanguageAlignment
from .catalog_window import ProjectCatalog
from .comparison_window import choose_comparison
from .marker_window import TimelineMarkers
from .notes_window import workspace_notes
from .release_reports import choose_cut, choose_delivery
from .subrip_window import choose_subrip

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
INPUT_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError)


class Workbench:
    def __init__(self, root, project):
        self.root = root
        self.project = project
        self.frame = 0
        self.selected = None
        self.job = None
        self.anchor_ns = 0
        self.anchor_tick = 0
        self.finding_rows = {}
        self.status = tk.StringVar()
        self.language = tk.StringVar(value=project.tracks[0].language)
        root.title("CutCaption")
        root.geometry("1120x790")
        root.minsize(920, 700)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        self.refresh()

    def build_reports(self):
        bar = tk.Menu(self.root)
        reports = tk.Menu(bar, tearoff=False)
        groups = (
            ("Find captions…", CaptionSearch),
            ("Compare project snapshots…", choose_comparison),
            ("Timeline source register…", TimelineRegister),
            ("Edit timeline markers…", TimelineMarkers),
            ("Review track coverage…", CheckRegister),
            ("Compare languages…", LanguageAlignment),
            ("Speaker workload…", DialogueRegister),
            ("Preview conform impact…", choose_cut),
            ("Inspect subtitle delivery…", choose_delivery),
            ("Caption review notes…", workspace_notes),
            ("Project settings…", ProjectCatalog),
            ("Import SubRip subtitles…", choose_subrip),
        )
        for label, factory in groups:
            reports.add_command(label=label, command=lambda selected=factory: self.open_report(selected))
        bar.add_cascade(label="Review", menu=reports)
        self.root.configure(menu=bar)

    def open_report(self, factory):
        self.pause()
        try:
            return factory(self)
        except INPUT_ERRORS as error:
            self.show_error(error)
            return None

    def build(self):
        self.build_reports()
        toolbar = ttk.Frame(self.root, padding=8)
        toolbar.pack(fill="x")
        for text, action in (("Open project", self.open_project), ("Save project", self.save),
                             ("Load cut decision", self.load_decision), ("Run checks", self.check),
                             ("Export track", lambda: self.export(False)),
                             ("Export all tracks", lambda: self.export(True))):
            ttk.Button(toolbar, text=text, command=action).pack(side="left", padx=(0, 6))
        ttk.Label(toolbar, text="Track").pack(side="left", padx=(12, 5))
        self.track_box = ttk.Combobox(toolbar, textvariable=self.language, state="readonly", width=8)
        self.track_box.pack(side="left")
        self.track_box.bind("<<ComboboxSelected>>", lambda event: self.refresh_track())

        main = ttk.Panedwindow(self.root, orient="horizontal")
        main.pack(fill="both", expand=True, padx=8)
        viewer = ttk.Frame(main, width=530)
        editor = ttk.Frame(main, width=420, padding=(10, 0, 0, 0))
        main.add(viewer, weight=3)
        main.add(editor, weight=2)
        self.canvas = tk.Canvas(viewer, width=530, height=300, highlightthickness=0, background="#19232e")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda event: self.paint())
        self.scrubber = tk.Canvas(viewer, height=54, highlightthickness=0, background="#273544")
        self.scrubber.pack(fill="x", pady=5)
        self.scrubber.bind("<Configure>", lambda event: self.paint())
        self.scrubber.bind("<Button-1>", self.scrub)
        self.scrubber.bind("<B1-Motion>", self.scrub)
        controls = ttk.Frame(viewer)
        controls.pack(fill="x")
        ttk.Button(controls, text="Previous frame", command=lambda: self.seek(self.frame - 1)).pack(side="left")
        self.play_button = ttk.Button(controls, text="Play", command=self.toggle_play)
        self.play_button.pack(side="left", padx=4)
        ttk.Button(controls, text="Next frame", command=lambda: self.seek(self.frame + 1)).pack(side="left")
        self.clock_label = ttk.Label(controls)
        self.clock_label.pack(side="left", padx=10)

        self.rows = self.make_table(editor, (("start", "Start", 52), ("end", "End", 52),
                                             ("kind", "Type", 64), ("speaker", "Speaker", 76),
                                             ("text", "Caption", 185)), 7)
        self.rows.bind("<<TreeviewSelect>>", self.choose_cue)
        fields = ttk.Frame(editor)
        fields.pack(fill="x", pady=7)
        self.start_field = self.entry(fields, "Start frame", 0)
        self.end_field = self.entry(fields, "End (exclusive)", 1)
        ttk.Label(fields, text="Speaker").grid(column=2, row=0, sticky="w")
        self.speaker_field = ttk.Combobox(fields, state="readonly", width=12)
        self.speaker_field.grid(column=2, row=1, sticky="ew", padx=(0, 5))
        ttk.Label(fields, text="Lane").grid(column=3, row=0, sticky="w")
        self.lane_field = ttk.Combobox(fields, values=("bottom", "top"), state="readonly", width=8)
        self.lane_field.grid(column=3, row=1, sticky="ew")
        ttk.Label(fields, text="Type").grid(column=4, row=0, sticky="w")
        self.kind_field = ttk.Combobox(fields, values=("dialogue", "sound"), state="readonly", width=9)
        self.kind_field.grid(column=4, row=1, sticky="ew", padx=(0, 5))
        self.kind_field.bind("<<ComboboxSelected>>", lambda event: self.toggle_kind())
        self.text_field = tk.Text(editor, height=4, width=38, wrap="word", undo=True)
        self.text_field.pack(fill="x")
        actions = ttk.Frame(editor)
        actions.pack(fill="x", pady=7)
        for name, action in (("New caption", self.new_cue), ("Apply caption", self.apply_cue),
                             ("Remove", self.remove_cue)):
            ttk.Button(actions, text=name, command=action).pack(side="left", padx=(0, 5))
        ttk.Label(editor, text="Timeline checks").pack(anchor="w")
        self.findings = self.make_table(editor, (("frame", "Frame", 55), ("rule", "Check", 100),
                                                 ("detail", "Detail", 230)), 6)
        self.findings.bind("<<TreeviewSelect>>", self.choose_finding)
        self.status.set("Ready")
        ttk.Label(self.root, textvariable=self.status, padding=8, anchor="w").pack(fill="x")

    @staticmethod
    def make_table(parent, columns, height):
        section = ttk.Frame(parent)
        section.pack(fill="both", expand=True)
        tree = ttk.Treeview(section, columns=[key for key, _, _ in columns], height=height,
                            show="headings", selectmode="browse")
        for key, title, width in columns:
            tree.heading(key, text=title)
            tree.column(key, minwidth=35, width=width)
        scroll = ttk.Scrollbar(section, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        return tree

    @staticmethod
    def entry(parent, name, column):
        ttk.Label(parent, text=name).grid(column=column, row=0, sticky="w")
        widget = ttk.Entry(parent, width=12)
        widget.grid(column=column, row=1, sticky="ew", padx=(0, 5))
        return widget

    @staticmethod
    def fill(entry, value):
        entry.delete(0, "end")
        entry.insert(0, str(value))

    def refresh(self, project=None):
        if project is not None:
            self.pause()
            self.project = project
            self.frame = min(self.frame, len(project.timeline.frames) - 1)
        self.root.title(f"CutCaption | {self.project.title} | {self.project.version}")
        languages = tuple(track.language for track in self.project.tracks)
        self.track_box.configure(values=languages)
        if self.language.get() not in languages:
            self.language.set(languages[0])
        self.speaker_field.configure(values=tuple(key for key, _ in self.project.speakers))
        self.refresh_track()

    def refresh_track(self):
        self.rows.delete(*self.rows.get_children())
        speakers = dict(self.project.speakers)
        for cue in self.project.track_cues(self.language.get()):
            speaker = "" if cue.is_sound else speakers[cue.speaker]
            self.rows.insert("", "end", iid=cue.id, values=(
                cue.start, cue.end, cue.kind, speaker, " ".join(cue.text.splitlines())))
        self.new_cue()
        self.check(report_status=False)
        self.paint()

    def paint(self):
        timeline = self.project.timeline
        frame = timeline.frames[self.frame]
        medium = timeline.medium(frame.shot.media)
        width = self.canvas.winfo_width()
        height = self.canvas.winfo_height()
        self.canvas.delete("all")
        self.canvas.configure(background=medium.color)
        stage_y = height * .54
        progress = (frame.source_frame + 1) / len(medium.pts)
        self.canvas.create_rectangle(width * .14, height * .24, width * .86, height * .75,
                                     outline="#c3dbe2", width=2)
        x = width * (.16 + .66 * progress)
        self.canvas.create_oval(x - 14, stage_y - 14, x + 14, stage_y + 14,
                                fill="#dfbb77", outline="")
        self.canvas.create_text(width / 2, height * .39, text=medium.title,
                                fill="white", font=("TkDefaultFont", 17, "bold"))
        self.canvas.create_text(width / 2, height * .66,
                                text=f"{frame.shot.id}   •   source frame {frame.source_frame}   •   PTS {frame.source_pts}",
                                fill="#e7edf1", font=("TkDefaultFont", 10))
        names = dict(self.project.speakers)
        cues = self.project.visible(self.language.get(), self.frame)
        for lane, y in (("top", height * .12), ("bottom", height * .87)):
            active = [(f"♪ {cue.text}" if cue.is_sound else f"{names[cue.speaker]}: {cue.text}")
                      for cue in cues if cue.lane == lane]
            if active:
                item = self.canvas.create_text(width / 2, y, width=max(20, width - 35),
                                               text="\n".join(active), fill="white", justify="center",
                                               font=("TkDefaultFont", 12, "bold"))
                x1, y1, x2, y2 = self.canvas.bbox(item)
                box = self.canvas.create_rectangle(x1 - 7, y1 - 3, x2 + 7, y2 + 3,
                                                   fill="#14161c", outline="")
                self.canvas.tag_lower(box, item)
        self.paint_scrubber(frame)
        tc = timecode(milliseconds(frame.start_tick, timeline.clock))
        self.clock_label.configure(text=f"{tc}  •  frame {self.frame}")

    def paint_scrubber(self, frame):
        timeline = self.project.timeline
        width = self.scrubber.winfo_width()
        total = timeline.boundaries[-1]

        def x(tick):
            return width * tick / total

        self.scrubber.delete("all")
        for index, shot in enumerate(timeline.shots):
            start = timeline.shot_start(shot.id)
            left = x(timeline.tick(start))
            right = x(timeline.tick(start + len(shot.durations)))
            color = "#486177" if index % 2 else "#365267"
            self.scrubber.create_rectangle(left, 0, right, 23, fill=color, outline="")
            if right - left > 70:
                self.scrubber.create_text((left + right) / 2, 11, text=shot.id, fill="white")
        for cue in self.project.track_cues(self.language.get()):
            y = 26 if cue.lane == "top" else 34
            self.scrubber.create_rectangle(x(timeline.tick(cue.start)), y,
                                           x(timeline.tick(cue.end)), y + 6, fill="#80b5d6", outline="")
        for marker in self.project.markers:
            pos = x(timeline.tick(marker.frame))
            self.scrubber.create_polygon(pos - 4, 50, pos + 4, 50, pos, 42, fill="#ffd087")
        self.scrubber.create_line(x(frame.start_tick), 0, x(frame.start_tick), 54, fill="white", width=2)

    def scrub(self, event):
        timeline = self.project.timeline
        duration = timeline.boundaries[-1]
        time = event.x * duration // max(1, self.scrubber.winfo_width())
        self.seek(timeline.frame_at(max(0, min(time, duration - 1))).index)

    def seek(self, index):
        self.pause()
        self.frame = max(0, min(index, len(self.project.timeline.frames) - 1))
        self.paint()

    def toggle_play(self):
        if self.job is not None:
            self.pause()
            return
        timeline = self.project.timeline
        self.anchor_ns = monotonic_ns()
        self.anchor_tick = timeline.tick(self.frame)
        self.play_button.configure(text="Pause")
        self.advance()

    def advance(self):
        timeline = self.project.timeline
        tick = self.anchor_tick + (monotonic_ns() - self.anchor_ns) * timeline.clock // 1_000_000_000
        if tick >= timeline.boundaries[-1]:
            self.job = None
            self.seek(len(timeline.frames) - 1)
            return
        frame = timeline.frame_at(tick)
        self.frame = frame.index
        self.paint()
        wait = max(1, (1000 * (frame.end_tick - tick) + timeline.clock - 1) // timeline.clock)
        self.job = self.root.after(wait, self.advance)

    def pause(self):
        if self.job is not None:
            self.root.after_cancel(self.job)
            self.job = None
        self.play_button.configure(text="Play")

    def new_cue(self):
        self.selected = None
        self.rows.selection_remove(*self.rows.selection())
        self.fill(self.start_field, self.frame)
        self.fill(self.end_field, self.frame + 1)
        self.speaker_field.current(0)
        self.speaker_field.configure(state="readonly")
        self.lane_field.set("bottom")
        self.kind_field.set("dialogue")
        self.text_field.delete("1.0", "end")

    def toggle_kind(self):
        # Sound cues are independent audio events: they carry no credited speaker.
        self.speaker_field.configure(state="disabled" if self.kind_field.get() == "sound" else "readonly")

    def choose_cue(self, event=None):
        if not self.rows.selection():
            return
        cue_id = self.rows.selection()[0]
        cue = next(row for row in self.project.cues if row.id == cue_id)
        self.selected = cue
        self.fill(self.start_field, cue.start)
        self.fill(self.end_field, cue.end)
        self.speaker_field.set(cue.speaker)
        self.lane_field.set(cue.lane)
        self.kind_field.set(cue.kind)
        self.toggle_kind()
        self.text_field.delete("1.0", "end")
        self.text_field.insert("1.0", cue.text)
        self.seek(cue.start)

    def apply_cue(self):
        try:
            kind = self.kind_field.get()
            values = dict(start=int(self.start_field.get()), end=int(self.end_field.get()),
                          text=self.text_field.get("1.0", "end-1c"),
                          speaker=self.speaker_field.get(), lane=self.lane_field.get(), kind=kind)
            cue = replace(self.selected, **values) if self.selected else Cue(
                id=uuid4().hex, language=self.language.get(), **values)
            self.refresh(self.project.edit_cue(self.selected.id if self.selected else None, cue))
            self.rows.selection_set(cue.id)
            self.rows.see(cue.id)
            self.status.set(f"Applied caption {cue.id}")
        except INPUT_ERRORS as error:
            self.show_error(error)

    def remove_cue(self):
        if self.selected and messagebox.askyesno("Remove caption", f"Remove {self.selected.id}?"):
            self.refresh(self.project.delete_cue(self.selected.id))
            self.status.set("Caption removed")

    def check(self, report_status=True):
        findings = inspect(self.project, (self.language.get(),))
        self.findings.delete(*self.findings.get_children())
        self.finding_rows.clear()
        for issue in findings:
            key = self.findings.insert("", "end", values=(issue.frame, issue.rule, issue.detail))
            self.finding_rows[key] = issue
        if report_status:
            self.status.set(f"{len(findings)} findings on {self.language.get()}")

    def choose_finding(self, event=None):
        if not self.findings.selection():
            return
        issue = self.finding_rows.get(self.findings.selection()[0])
        if issue is not None:
            # Treeview selection generates its own event; display the current caption before seeking.
            if self.rows.selection() != (issue.cue,):
                self.rows.selection_set(issue.cue)
                self.rows.see(issue.cue)
                self.choose_cue()
            self.root.after_idle(self.seek, issue.frame)

    def open_project(self):
        filename = filedialog.askopenfilename(title="Open CutCaption project", filetypes=[("Project", "*.json")])
        if filename:
            try:
                project = load_project(filename)
                self.frame = 0
                self.refresh(project)
                self.status.set(f"Opened {Path(filename).name}")
            except INPUT_ERRORS as error:
                self.show_error(error)

    def save(self):
        filename = filedialog.asksaveasfilename(title="Save CutCaption project", defaultextension=".json")
        if filename:
            try:
                save_project(self.project, filename)
                self.status.set(f"Saved {Path(filename).name}")
            except INPUT_ERRORS as error:
                self.show_error(error)

    def load_decision(self):
        filename = filedialog.askopenfilename(title="Load cut decision", initialdir=EXAMPLES,
                                               filetypes=[("Cut decision", "*.json")])
        if filename:
            try:
                self.show_proposal(preview(self.project, read_json(filename)))
            except INPUT_ERRORS as error:
                self.show_error(error)

    def show_proposal(self, proposal):
        window = tk.Toplevel(self.root)
        window.title(f"Conform preview | {proposal.project.version}")
        window.geometry("800x450")
        rows = self.make_table(window, (("kind", "Kind", 100), ("id", "ID", 190),
                                        ("frames", "Candidate frames or lost old frames", 350)), 12)
        output = proposal.project
        for shot in output.timeline.shots:
            start = output.timeline.shot_start(shot.id)
            rows.insert("", "end", values=("Shot", shot.id, f"[{start}, {start + len(shot.durations)})"))
        for cue in sorted(output.cues, key=lambda cue: (cue.start, cue.language, cue.id)):
            rows.insert("", "end", values=(cue.language, cue.id, f"[{cue.start}, {cue.end})"))
        for marker in output.markers:
            rows.insert("", "end", values=("Marker", marker.id, marker.frame))
        for loss in output.losses[len(proposal.base.losses):]:
            rows.insert("", "end", values=(f"Lost {loss.kind}", loss.id, ", ".join(map(str, loss.missing))))

        def accept():
            try:
                self.refresh(proposal.accept(self.project))
            except ValueError as error:
                self.show_error(error)
                return
            self.status.set(f"Accepted {output.version}, retaining {proposal.inherited_frames} old frames")
            window.destroy()

        buttons = ttk.Frame(window, padding=8)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Accept conform", command=accept).pack(side="left")
        ttk.Button(buttons, text="Discard preview", command=window.destroy).pack(side="left", padx=6)

    def export(self, all_tracks):
        directory = filedialog.askdirectory(title="Choose parent for delivery package")
        if not directory:
            return
        name = simpledialog.askstring("Delivery package", "New package folder name", parent=self.root)
        if not name:
            return
        if name in {".", ".."} or Path(name).name != name or any(char in name for char in '/\\:'):
            self.show_error(ValueError("enter one folder name"))
            return
        try:
            publish(self.project, Path(directory) / name, None if all_tracks else (self.language.get(),))
            self.status.set(f"Published {Path(directory) / name}")
        except INPUT_ERRORS as error:
            self.show_error(error)

    def show_error(self, error):
        messagebox.showerror("CutCaption", str(error), parent=self.root)

    def close(self):
        self.pause()
        self.root.destroy()


def main():
    project = load_project(EXAMPLES / "pilot.json")
    root = tk.Tk()
    Workbench(root, project)
    root.mainloop()
