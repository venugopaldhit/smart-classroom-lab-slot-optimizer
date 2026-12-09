"""Reports: validation metrics, unscheduled sessions, room utilization."""
import tkinter as tk
from tkinter import ttk

from database import Database
from reports import compute_metrics, format_metrics, format_unscheduled, unscheduled_sessions


class ReportsTab(ttk.Frame):
    def __init__(self, parent, db: Database):
        super().__init__(parent)
        self.db = db
        ttk.Button(self, text="Refresh report", command=self.refresh).pack(anchor="w", padx=12, pady=8)
        self.text = tk.Text(self, wrap="word", font=("Courier", 10))
        self.text.pack(fill="both", expand=True, padx=12, pady=(0, 10))

    def refresh(self):
        problem = self.db.load_problem()
        entries = self.db.load_schedule()
        if not entries:
            body = "No timetable has been generated yet.\nGo to the 'Generate' tab first."
        else:
            body = (
                format_metrics(compute_metrics(problem, entries))
                + "\n\n"
                + format_unscheduled(unscheduled_sessions(problem, entries))
            )
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", body)
        self.text.config(state="disabled")
