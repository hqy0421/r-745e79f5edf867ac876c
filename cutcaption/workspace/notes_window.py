"""A review room for cue notes kept beside the subtitle project."""

from pathlib import Path
from tkinter import filedialog, ttk

from ..quality.decisions import PRIORITIES, note_directory, read_notes, resolve_note, review_note, save_notes
from ..release.tables import text_csv
from .reporting import Report, Table, describe, entry, note, select, subsection


def workspace_notes(work):
    path = filedialog.asksaveasfilename(parent=work.root, title="Choose a review note file",
                                        initialfile=f"{work.project.version}.notes.json",
                                        defaultextension=".json", filetypes=[("Review notes", "*.json")])
    if path:
        return NoteRoom(work, Path(path))


class NoteRoom(Report):
    def __init__(self, work, target):
        self.work = work
        self.project = work.project
        self.path = target
        self.entries = read_notes(target)
        super().__init__(work.root, "Caption review notes", "960x690")
        row = subsection(self.filters)
        self.scope = select(row, "Notes", ["All", "Open", "Resolved", "Changed"], self.refresh, 12)
        self.query = entry(row, "Search")
        ttk.Button(row, text="Filter", command=self.refresh).pack(side="left")
        row = subsection(self.filters)
        self.cues = list(sorted(self.project.cues, key=lambda item: (item.start, item.language, item.id)))
        names = [f"{item.language} · {item.id}" for item in self.cues]
        self.cue = select(row, "Caption", names, self.pick_cue, 23)
        self.frame = entry(row, "Frame", width=6)
        self.author = entry(row, "Reviewer", width=17)
        self.priority = select(row, "Priority", PRIORITIES, lambda: None, 11)
        row = subsection(self.filters)
        self.comment = entry(row, "Note or resolution", width=55)
        ttk.Button(row, text="Write new note", command=self.add).pack(side="left")
        self.table = Table(self.data, [
            ("Caption", 94), ("Frame", 73), ("Cut", 85), ("Reviewer", 120),
            ("Priority", 100), ("Reference state", 145), ("Review state", 110), ("Note", 260),
        ], select=self.detail, activate=self.seek)
        self.text = note(self.data, 4)
        self.jump = self.button("Seek to referenced frame", self.seek)
        self.finish = self.button("Resolve selected note", self.resolve)
        self.button("Save notes CSV…", self.export)
        self.pick_cue()
        self.refresh()

    def pick_cue(self):
        index = self.cue.current()
        if index >= 0:
            current = self.cues[index]
            self.frame.set(str(current.start))

    @staticmethod
    def values(row):
        item = row.note
        return (item.cue, item.frame, item.cut, item.author, item.priority, row.state,
                "Resolved" if item.closed else "Open", item.text)

    def refresh(self):
        rows = note_directory(self.project, self.entries, self.scope.get(), self.query.get())
        self.table.replace(rows, self.values)
        self.summary.set(f"{self.project.version} · {len(rows)} of {len(self.entries)} saved notes")
        self.detail(None)

    def detail(self, row):
        self.finish.configure(state="normal" if row and not row.note.closed else "disabled")
        self.jump.configure(state="normal" if row and row.state == "Current"
                            and self.project is self.work.project else "disabled")
        if row:
            output = [row.note.text, f"Written {row.note.created}", f"Caption now: {row.text or 'unavailable'}"]
            if row.note.closed:
                output.append(f"Resolved {row.note.closed} · {row.note.resolution}")
            describe(self.text, "\n".join(output))
        else:
            describe(self.text, "")

    def seek(self):
        row = self.table.selection()
        if row and row.state == "Current" and self.project is self.work.project:
            self.work.pause()
            self.work.seek(row.note.frame)

    def persist(self, entries):
        save_notes(self.path, entries)
        self.entries = entries
        self.comment.set("")
        self.status.set("Saved review notes")
        self.refresh()

    def add(self):
        if self.work.project is not self.project:
            self.message("The cut changed. Reopen the note room first.")
            return
        try:
            index = self.cue.current()
            if index < 0:
                raise ValueError("An existing caption is required.")
            current = read_notes(self.path)
            row = review_note(self.project, self.cues[index].id, int(self.frame.get()),
                              self.author.get(), self.comment.get(), self.priority.get())
            self.persist((*current, row))
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.message(error)

    def resolve(self):
        chosen = self.table.selection()
        if not chosen:
            return
        try:
            current = read_notes(self.path)
            self.persist(resolve_note(current, chosen.note.id, self.comment.get()))
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.message(error)

    def export(self):
        rows = ((*self.values(row), row.note.created, row.note.closed, row.note.resolution) for row in self.table.rows)
        cols = ("caption", "frame", "cut", "reviewer", "priority", "reference_state", "review_state",
                "note", "created", "closed", "resolution")
        self.save("caption-notes.csv", text_csv(cols, rows))
