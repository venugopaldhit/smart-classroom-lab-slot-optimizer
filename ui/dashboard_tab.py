"""Dashboard: counts, schedule status, sample data, backup."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from database import Database
from reports import required_sessions, scheduled_sessions


class DashboardTab(ttk.Frame):
    def __init__(self, parent, db: Database, on_change=None):
        super().__init__(parent)
        self.db = db
        self.on_change = on_change
        ttk.Label(self, text="Smart Classroom & Lab Slot Optimizer",
                  font=("TkDefaultFont", 16, "bold")).pack(anchor="w", padx=16, pady=(14, 2))
        ttk.Label(self, text="Constraint-based timetable generation using Python, Tkinter and SQLite").pack(
            anchor="w", padx=16
        )
        self.stats = ttk.LabelFrame(self, text="Overview")
        self.stats.pack(fill="x", padx=16, pady=14)
        self.labels = {}
        items = [
            ("course", "Courses"), ("faculty", "Faculty"), ("room", "Rooms"),
            ("student_group", "Student groups"), ("time_slot", "Time slots"),
        ]
        for i, (key, text) in enumerate(items):
            ttk.Label(self.stats, text=text).grid(row=0, column=i, padx=18, pady=(8, 0))
            lbl = ttk.Label(self.stats, text="0", font=("TkDefaultFont", 18, "bold"))
            lbl.grid(row=1, column=i, padx=18, pady=(0, 8))
            self.labels[key] = lbl
        self.status = ttk.Label(self, text="", font=("TkDefaultFont", 11))
        self.status.pack(anchor="w", padx=16, pady=4)

        bar = ttk.Frame(self)
        bar.pack(anchor="w", padx=16, pady=14)
        ttk.Button(bar, text="Load sample data (Appendix A)", command=self.load_sample).pack(side="left", padx=4)
        ttk.Button(bar, text="Clear generated schedule", command=self.clear_schedule).pack(side="left", padx=4)
        ttk.Button(bar, text="Backup database...", command=self.backup).pack(side="left", padx=4)
        ttk.Label(
            self,
            text="Workflow: enter data  ->  set availability  ->  Generate  ->  review Timetable  ->  Reports / export CSV",
        ).pack(anchor="w", padx=16, pady=8)

    def refresh(self):
        counts = self.db.counts()
        for key, lbl in self.labels.items():
            lbl.config(text=str(counts[key]))
        problem = self.db.load_problem()
        entries = self.db.load_schedule()
        done = len(scheduled_sessions(entries))
        need = required_sessions(problem)
        if not entries:
            self.status.config(text="Schedule status: not generated yet")
        else:
            self.status.config(text=f"Schedule status: {done} of {need} required sessions scheduled")

    def load_sample(self):
        if messagebox.askyesno(
            "Load sample data", "This replaces ALL current data with the sample data. Continue?", parent=self
        ):
            self.db.load_sample_data(replace=True)
            if self.on_change:
                self.on_change()
            self.refresh()

    def clear_schedule(self):
        self.db.clear_schedule()
        if self.on_change:
            self.on_change()
        self.refresh()

    def backup(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".db", initialfile="timetable_backup.db",
            filetypes=[("SQLite database", "*.db")],
        )
        if path:
            self.db.backup(path)
            messagebox.showinfo("Backup", f"Database copied to:\n{path}", parent=self)
