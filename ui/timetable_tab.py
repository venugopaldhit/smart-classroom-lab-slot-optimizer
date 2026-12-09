"""Timetable view: weekly grid, filters, manual move (blocked by the validator), CSV export."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from database import Database
from models import Problem
from reports import export_csv, filter_rows, timetable_rows
from scheduler import move_session

VIEWS = ["All", "Faculty", "Group", "Room", "Day"]


class TimetableTab(ttk.Frame):
    def __init__(self, parent, db: Database, on_change=None):
        super().__init__(parent)
        self.db = db
        self.on_change = on_change
        self.problem = None
        self.entries = []
        self.rows = []
        self.view = tk.StringVar(value="All")
        self.value = tk.StringVar()
        self.value_ids = []

        top = ttk.Frame(self)
        top.pack(fill="x", padx=10, pady=8)
        ttk.Label(top, text="View by:").pack(side="left")
        cb = ttk.Combobox(top, textvariable=self.view, values=VIEWS, state="readonly", width=10)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda _e: self._load_values())
        self.value_box = ttk.Combobox(top, textvariable=self.value, state="readonly", width=28)
        self.value_box.pack(side="left", padx=6)
        self.value_box.bind("<<ComboboxSelected>>", lambda _e: self._draw())
        ttk.Button(top, text="Move selected session...", command=self.move_dialog).pack(side="left", padx=14)
        ttk.Button(top, text="Export CSV...", command=self.export).pack(side="left", padx=4)

        self.grid_frame = ttk.Frame(self)
        self.grid_frame.pack(fill="x", padx=10)

        cols = ("Day", "Period", "Time", "Course", "Faculty", "Room", "Group", "Session")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=9, selectmode="browse")
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=90 if c != "Course" else 150, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=10, pady=8)

    # ------------------------------------------------------------- loading
    def refresh(self):
        self.problem = self.db.load_problem()
        self.entries = self.db.load_schedule()
        self.rows = timetable_rows(self.problem, self.entries)
        self._load_values()

    def _load_values(self):
        by = self.view.get()
        p = self.problem
        if by == "Faculty":
            pairs = [(f.faculty_id, f"{f.faculty_id} - {f.name}") for f in p.faculty]
        elif by == "Group":
            pairs = [(g.group_id, f"{g.group_id} - {g.group_name}") for g in p.groups]
        elif by == "Room":
            pairs = [(r.room_id, f"{r.room_id} - {r.room_name}") for r in p.rooms]
        elif by == "Day":
            days = sorted({s.day for s in p.slots}, key=Problem.day_index)
            pairs = [(d, d) for d in days]
        else:
            pairs = []
        self.value_ids = [a for a, _ in pairs]
        self.value_box["values"] = [b for _, b in pairs]
        self.value_box.state(["!disabled"] if pairs else ["disabled"])
        if pairs:
            self.value_box.current(0)
        else:
            self.value.set("")
        self._draw()

    def _current_rows(self):
        by = self.view.get()
        idx = self.value_box.current()
        if by == "All" or idx < 0:
            return self.rows
        return filter_rows(self.rows, by, self.value_ids[idx])

    # ------------------------------------------------------------- drawing
    def _draw(self):
        rows = self._current_rows()
        for child in self.grid_frame.winfo_children():
            child.destroy()
        slots = self.problem.slots
        days = sorted({s.day for s in slots}, key=Problem.day_index)
        periods = sorted({s.period_no for s in slots})
        time_of = {s.period_no: f"{s.start_time}-{s.end_time}" for s in slots}
        by = self.view.get()

        def cell_text(r):
            if by == "Faculty":
                return f"{r['Course']}\n{r['Room']} / {r['Group']}"
            if by == "Group":
                return f"{r['Course']}\n{r['Room']} / {r['Faculty']}"
            if by == "Room":
                return f"{r['Course']}\n{r['Faculty']} / {r['Group']}"
            return f"{r['Course']} | {r['Room']}\n{r['Faculty']} | {r['Group']}"

        cells = {}
        for r in rows:
            cells.setdefault((r["Day"], r["Period"]), []).append(cell_text(r))

        tk.Label(self.grid_frame, text="Period", relief="solid", borderwidth=1, width=14).grid(
            row=0, column=0, sticky="nsew"
        )
        for c, d in enumerate(days, 1):
            tk.Label(self.grid_frame, text=d, relief="solid", borderwidth=1, font=("TkDefaultFont", 9, "bold")).grid(
                row=0, column=c, sticky="nsew"
            )
            self.grid_frame.columnconfigure(c, weight=1, uniform="day")
        for r_i, p in enumerate(periods, 1):
            tk.Label(self.grid_frame, text=f"P{p}\n{time_of[p]}", relief="solid", borderwidth=1).grid(
                row=r_i, column=0, sticky="nsew"
            )
            for c, d in enumerate(days, 1):
                text = "\n".join(cells.get((d, p), []))
                tk.Label(
                    self.grid_frame, text=text, relief="solid", borderwidth=1, wraplength=150,
                    bg="#e8f4e8" if text else "white", fg="black", justify="left",
                ).grid(row=r_i, column=c, sticky="nsew")

        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(rows):
            self.tree.insert(
                "", "end", iid=str(i),
                values=(r["Day"], f"P{r['Period']}", f"{r['Start']}-{r['End']}",
                        f"{r['Course']} {r['Title']}", r["Faculty"], r["Room"], r["Group"], r["Session"]),
            )
        self._shown = rows

    # ------------------------------------------------------------- actions
    def export(self):
        if not self.rows:
            messagebox.showinfo("Export", "There is no timetable to export yet.", parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv", initialdir="exports", initialfile="timetable.csv",
            filetypes=[("CSV file", "*.csv")],
        )
        if path:
            n = export_csv(self._current_rows(), path)
            messagebox.showinfo("Export", f"Wrote {n} rows to:\n{path}", parent=self)

    def move_dialog(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Move session", "Select a row in the list first.", parent=self)
            return
        row = self._shown[int(sel[0])]
        course_id, session_no = row["Course"], row["Session"]
        p = self.problem
        win = tk.Toplevel(self)
        win.title(f"Move {course_id} session {session_no}")
        win.transient(self.winfo_toplevel())
        ttk.Label(win, text="New room:").grid(row=0, column=0, padx=10, pady=8, sticky="w")
        room_var = tk.StringVar()
        room_cb = ttk.Combobox(win, textvariable=room_var, state="readonly", width=30,
                               values=[f"{r.room_id} - {r.room_name}" for r in p.rooms])
        room_cb.grid(row=0, column=1, padx=10)
        room_cb.current(0)
        ttk.Label(win, text="New start slot:").grid(row=1, column=0, padx=10, pady=8, sticky="w")
        slot_var = tk.StringVar()
        slot_cb = ttk.Combobox(win, textvariable=slot_var, state="readonly", width=30,
                               values=[s.label for s in p.slots])
        slot_cb.grid(row=1, column=1, padx=10)
        slot_cb.current(0)

        def apply():
            room = p.rooms[room_cb.current()]
            slot = p.slots[slot_cb.current()]
            new_entries, violations = move_session(
                p, self.entries, course_id, session_no, room.room_id, slot.slot_id
            )
            if violations:
                messagebox.showerror(
                    "Move blocked by validator",
                    "\n".join(f"[{v.code}] {v.message}" for v in violations),
                    parent=win,
                )
                return
            self.db.save_schedule(new_entries)
            win.destroy()
            if self.on_change:
                self.on_change()
            self.refresh()

        ttk.Button(win, text="Move", command=apply).grid(row=2, column=0, columnspan=2, pady=12)
