"""SQLite storage, input validation and sample data (the "Data Access" layer).

All SQL uses parameterised queries. Table and column names only ever come from
the TABLES dictionary below, never from user input.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from models import (
    DAYS,
    ROOM_TYPES,
    Course,
    Entry,
    Faculty,
    Problem,
    Room,
    StudentGroup,
    TimeSlot,
)

DEFAULT_DB_PATH = os.path.join("data", "timetable.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS faculty (
    faculty_id  TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    department  TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS student_group (
    group_id    TEXT PRIMARY KEY,
    group_name  TEXT NOT NULL UNIQUE,
    size        INTEGER NOT NULL CHECK (size > 0),
    department  TEXT NOT NULL DEFAULT '',
    semester    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS room (
    room_id     TEXT PRIMARY KEY,
    room_name   TEXT NOT NULL UNIQUE,
    capacity    INTEGER NOT NULL CHECK (capacity > 0),
    room_type   TEXT NOT NULL CHECK (room_type IN ('Classroom', 'Lab')),
    equipment   TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS time_slot (
    slot_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    day         TEXT NOT NULL,
    period_no   INTEGER NOT NULL CHECK (period_no > 0),
    start_time  TEXT NOT NULL,
    end_time    TEXT NOT NULL,
    UNIQUE (day, period_no)
);
CREATE TABLE IF NOT EXISTS course (
    course_id         TEXT PRIMARY KEY,
    title             TEXT NOT NULL,
    faculty_id        TEXT NOT NULL REFERENCES faculty(faculty_id),
    group_id          TEXT NOT NULL REFERENCES student_group(group_id),
    sessions_per_week INTEGER NOT NULL CHECK (sessions_per_week > 0),
    duration          INTEGER NOT NULL DEFAULT 1 CHECK (duration > 0),
    needs_lab         INTEGER NOT NULL DEFAULT 0 CHECK (needs_lab IN (0, 1)),
    expected_students INTEGER NOT NULL CHECK (expected_students > 0)
);
CREATE TABLE IF NOT EXISTS faculty_availability (
    availability_id INTEGER PRIMARY KEY AUTOINCREMENT,
    faculty_id      TEXT NOT NULL REFERENCES faculty(faculty_id) ON DELETE CASCADE,
    slot_id         INTEGER NOT NULL REFERENCES time_slot(slot_id) ON DELETE CASCADE,
    available       INTEGER NOT NULL DEFAULT 1 CHECK (available IN (0, 1)),
    UNIQUE (faculty_id, slot_id)
);
CREATE TABLE IF NOT EXISTS room_availability (
    availability_id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id         TEXT NOT NULL REFERENCES room(room_id) ON DELETE CASCADE,
    slot_id         INTEGER NOT NULL REFERENCES time_slot(slot_id) ON DELETE CASCADE,
    available       INTEGER NOT NULL DEFAULT 1 CHECK (available IN (0, 1)),
    UNIQUE (room_id, slot_id)
);
CREATE TABLE IF NOT EXISTS schedule (
    schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id   TEXT    NOT NULL REFERENCES course(course_id) ON DELETE CASCADE,
    room_id     TEXT    NOT NULL REFERENCES room(room_id) ON DELETE CASCADE,
    slot_id     INTEGER NOT NULL REFERENCES time_slot(slot_id) ON DELETE CASCADE,
    session_no  INTEGER NOT NULL,
    UNIQUE (room_id, slot_id),
    UNIQUE (course_id, session_no, slot_id)
);
"""

# table -> (primary key column, other columns, key is auto-generated?)
TABLES: Dict[str, Tuple[str, List[str], bool]] = {
    "faculty": ("faculty_id", ["name", "department"], False),
    "student_group": ("group_id", ["group_name", "size", "department", "semester"], False),
    "room": ("room_id", ["room_name", "capacity", "room_type", "equipment"], False),
    "time_slot": ("slot_id", ["day", "period_no", "start_time", "end_time"], True),
    "course": (
        "course_id",
        [
            "title",
            "faculty_id",
            "group_id",
            "sessions_per_week",
            "duration",
            "needs_lab",
            "expected_students",
        ],
        False,
    ),
}


# --------------------------------------------------------------------------
# Input validation helpers (report section 6.17)
# --------------------------------------------------------------------------
def _text(values: Dict[str, Any], name: str, label: str, required: bool = True) -> str:
    v = str(values.get(name, "") or "").strip()
    if required and not v:
        raise ValueError(f"{label} is required.")
    return v


def _int(values: Dict[str, Any], name: str, label: str, minimum: int = 1) -> int:
    raw = values.get(name, "")
    try:
        v = int(str(raw).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a whole number.") from None
    if v < minimum:
        raise ValueError(f"{label} must be at least {minimum}.")
    return v


def _time(values: Dict[str, Any], name: str, label: str) -> datetime:
    raw = _text(values, name, label)
    try:
        return datetime.strptime(raw, "%H:%M")
    except ValueError:
        raise ValueError(f"{label} must be a valid time in HH:MM format (e.g. 09:00).") from None


class Database:
    def __init__(self, path: str = DEFAULT_DB_PATH) -> None:
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # ---------------------------------------------------------------- CRUD
    def list_rows(self, table: str) -> List[Dict[str, Any]]:
        key, _, _ = self._spec(table)
        rows = [dict(r) for r in self.conn.execute(f"SELECT * FROM {table} ORDER BY {key}")]
        if table == "time_slot":
            rows.sort(key=lambda r: (Problem.day_index(r["day"]), r["period_no"]))
        return rows

    def add(self, table: str, values: Dict[str, Any]) -> Any:
        key, cols, auto = self._spec(table)
        clean = self._clean(table, values)
        names = ([] if auto else [key]) + cols
        sql = f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})"
        try:
            with self.conn:
                cur = self.conn.execute(sql, [clean[n] for n in names])
        except sqlite3.IntegrityError as exc:
            raise ValueError(self._friendly(exc)) from None
        return cur.lastrowid if auto else clean[key]

    def update(self, table: str, key_value: Any, values: Dict[str, Any]) -> None:
        key, cols, auto = self._spec(table)
        values = dict(values)
        values[key] = key_value
        clean = self._clean(table, values)
        sets = ", ".join(f"{c} = ?" for c in cols)
        try:
            with self.conn:
                cur = self.conn.execute(
                    f"UPDATE {table} SET {sets} WHERE {key} = ?",
                    [clean[c] for c in cols] + [key_value],
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError(self._friendly(exc)) from None
        if cur.rowcount == 0:
            raise ValueError("Record not found.")

    def delete(self, table: str, key_value: Any) -> None:
        key, _, _ = self._spec(table)
        try:
            with self.conn:
                cur = self.conn.execute(f"DELETE FROM {table} WHERE {key} = ?", (key_value,))
        except sqlite3.IntegrityError as exc:
            raise ValueError(self._friendly(exc)) from None
        if cur.rowcount == 0:
            raise ValueError("Record not found.")

    @staticmethod
    def _spec(table: str) -> Tuple[str, List[str], bool]:
        if table not in TABLES:
            raise ValueError(f"Unknown table: {table}")
        return TABLES[table]

    @staticmethod
    def _friendly(exc: sqlite3.IntegrityError) -> str:
        msg = str(exc)
        if "UNIQUE" in msg:
            return "A record with the same ID, name or day/period already exists."
        if "FOREIGN KEY" in msg:
            return "This record is still used by other data (or refers to something that does not exist)."
        return f"Invalid data: {msg}"

    def _exists(self, table: str, column: str, value: Any) -> bool:
        key, _, _ = self._spec(table)
        row = self.conn.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (value,)).fetchone()
        return row is not None

    def _clean(self, table: str, v: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and convert raw (string) form values for one table."""
        if table == "faculty":
            return {
                "faculty_id": _text(v, "faculty_id", "Faculty ID"),
                "name": _text(v, "name", "Name"),
                "department": _text(v, "department", "Department", required=False),
            }
        if table == "student_group":
            return {
                "group_id": _text(v, "group_id", "Group ID"),
                "group_name": _text(v, "group_name", "Group name"),
                "size": _int(v, "size", "Group size"),
                "department": _text(v, "department", "Department", required=False),
                "semester": _int(v, "semester", "Semester", minimum=0) if str(v.get("semester", "")).strip() else 0,
            }
        if table == "room":
            rtype = _text(v, "room_type", "Room type")
            if rtype not in ROOM_TYPES:
                raise ValueError(f"Room type must be one of: {', '.join(ROOM_TYPES)}.")
            return {
                "room_id": _text(v, "room_id", "Room ID"),
                "room_name": _text(v, "room_name", "Room name"),
                "capacity": _int(v, "capacity", "Capacity"),
                "room_type": rtype,
                "equipment": _text(v, "equipment", "Equipment", required=False),
            }
        if table == "time_slot":
            day = _text(v, "day", "Day")
            if day not in DAYS:
                raise ValueError(f"Day must be one of: {', '.join(DAYS)}.")
            start = _time(v, "start_time", "Start time")
            end = _time(v, "end_time", "End time")
            if end <= start:
                raise ValueError("End time must be after start time.")
            return {
                "day": day,
                "period_no": _int(v, "period_no", "Period number"),
                "start_time": start.strftime("%H:%M"),
                "end_time": end.strftime("%H:%M"),
            }
        if table == "course":
            fid = _text(v, "faculty_id", "Faculty")
            gid = _text(v, "group_id", "Student group")
            if not self._exists("faculty", "faculty_id", fid):
                raise ValueError(f"Faculty '{fid}' does not exist.")
            if not self._exists("student_group", "group_id", gid):
                raise ValueError(f"Student group '{gid}' does not exist.")
            needs_lab = str(v.get("needs_lab", 0)).strip().lower() in ("1", "true", "yes")
            return {
                "course_id": _text(v, "course_id", "Course ID"),
                "title": _text(v, "title", "Title"),
                "faculty_id": fid,
                "group_id": gid,
                "sessions_per_week": _int(v, "sessions_per_week", "Sessions per week"),
                "duration": _int(v, "duration", "Duration (periods)"),
                "needs_lab": 1 if needs_lab else 0,
                "expected_students": _int(v, "expected_students", "Expected students"),
            }
        raise ValueError(f"Unknown table: {table}")

    # -------------------------------------------------------- availability
    def get_unavailable(self, kind: str, owner_id: str) -> Set[int]:
        table, col = self._avail_table(kind)
        rows = self.conn.execute(
            f"SELECT slot_id FROM {table} WHERE {col} = ? AND available = 0", (owner_id,)
        )
        return {r["slot_id"] for r in rows}

    def set_unavailable(self, kind: str, owner_id: str, slot_ids: Iterable[int]) -> None:
        """Replace the list of unavailable slots for a faculty member or a room."""
        table, col = self._avail_table(kind)
        with self.conn:
            self.conn.execute(f"DELETE FROM {table} WHERE {col} = ?", (owner_id,))
            self.conn.executemany(
                f"INSERT INTO {table} ({col}, slot_id, available) VALUES (?, ?, 0)",
                [(owner_id, int(s)) for s in slot_ids],
            )

    @staticmethod
    def _avail_table(kind: str) -> Tuple[str, str]:
        if kind == "faculty":
            return "faculty_availability", "faculty_id"
        if kind == "room":
            return "room_availability", "room_id"
        raise ValueError("kind must be 'faculty' or 'room'")

    # ------------------------------------------------------------ schedule
    def load_schedule(self) -> List[Entry]:
        rows = self.conn.execute(
            "SELECT course_id, room_id, slot_id, session_no FROM schedule ORDER BY schedule_id"
        )
        return [Entry(r["course_id"], r["room_id"], r["slot_id"], r["session_no"]) for r in rows]

    def save_schedule(self, entries: Iterable[Entry]) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM schedule")
            self.conn.executemany(
                "INSERT INTO schedule (course_id, room_id, slot_id, session_no) VALUES (?, ?, ?, ?)",
                [(e.course_id, e.room_id, e.slot_id, e.session_no) for e in entries],
            )

    def clear_schedule(self) -> None:
        self.save_schedule([])

    # ------------------------------------------------------------- problem
    def load_problem(self) -> Problem:
        courses = []
        for r in self.list_rows("course"):
            r["needs_lab"] = bool(r["needs_lab"])
            courses.append(Course(**r))
        unavailable_f = {
            (r["faculty_id"], r["slot_id"])
            for r in self.conn.execute(
                "SELECT faculty_id, slot_id FROM faculty_availability WHERE available = 0"
            )
        }
        unavailable_r = {
            (r["room_id"], r["slot_id"])
            for r in self.conn.execute(
                "SELECT room_id, slot_id FROM room_availability WHERE available = 0"
            )
        }
        return Problem(
            courses=courses,
            faculty=[Faculty(**r) for r in self.list_rows("faculty")],
            rooms=[Room(**r) for r in self.list_rows("room")],
            groups=[StudentGroup(**r) for r in self.list_rows("student_group")],
            slots=[TimeSlot(**r) for r in self.list_rows("time_slot")],
            faculty_unavailable=unavailable_f,
            room_unavailable=unavailable_r,
        )

    def counts(self) -> Dict[str, int]:
        out = {}
        for t in list(TABLES) + ["schedule"]:
            out[t] = self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        return out

    # ------------------------------------------------------------- backup
    def backup(self, dest_path: str) -> None:
        """Copy the whole database to another file (report section 6.17)."""
        dest = sqlite3.connect(dest_path)
        try:
            self.conn.backup(dest)
        finally:
            dest.close()

    # --------------------------------------------------------- sample data
    def reset(self) -> None:
        """Delete all data (keeps the tables)."""
        with self.conn:
            for t in (
                "schedule",
                "faculty_availability",
                "room_availability",
                "course",
                "time_slot",
                "room",
                "student_group",
                "faculty",
            ):
                self.conn.execute(f"DELETE FROM {t}")
            self.conn.execute("DELETE FROM sqlite_sequence")

    def load_sample_data(self, replace: bool = True) -> None:
        """Load Appendix A of the project report (plus two availability examples)."""
        if replace:
            self.reset()
        for i, name in enumerate(["Faculty 1", "Faculty 2", "Faculty 3", "Faculty 4"], 1):
            self.add("faculty", {"faculty_id": f"F0{i}", "name": name, "department": "CSE"})
        for gid, size in (("G1", 45), ("G2", 38)):
            self.add(
                "student_group",
                {"group_id": gid, "group_name": f"Group {gid[1:]}", "size": size,
                 "department": "CSE", "semester": 5},
            )
        for rid, name, rtype, cap, equip in (
            ("R01", "Classroom 101", "Classroom", 60, "Projector"),
            ("R02", "Classroom 102", "Classroom", 40, "Board"),
            ("L01", "Computer Lab 1", "Lab", 50, "Computers, LAN"),
            ("L02", "Computer Lab 2", "Lab", 40, "Computers, LAN"),
        ):
            self.add(
                "room",
                {"room_id": rid, "room_name": name, "capacity": cap,
                 "room_type": rtype, "equipment": equip},
            )
        periods = [
            ("09:00", "10:00"), ("10:00", "11:00"), ("11:15", "12:15"),
            ("12:15", "13:15"), ("14:00", "15:00"), ("15:00", "16:00"),
        ]
        for day in DAYS[:5]:
            for p, (st, en) in enumerate(periods, 1):
                self.add("time_slot", {"day": day, "period_no": p, "start_time": st, "end_time": en})
        for cid, title, fid, gid, spw, lab, strength in (
            ("C101", "Programming", "F01", "G1", 3, 0, 45),
            ("C102", "Database Lab", "F02", "G1", 2, 1, 45),
            ("C103", "Mathematics", "F03", "G2", 4, 0, 38),
            ("C104", "Networking Lab", "F04", "G2", 2, 1, 38),
        ):
            self.add(
                "course",
                {"course_id": cid, "title": title, "faculty_id": fid, "group_id": gid,
                 "sessions_per_week": spw, "duration": 1, "needs_lab": lab,
                 "expected_students": strength},
            )
        # Availability examples: Faculty 3 is away Monday morning, Lab 2 is unavailable Wed P5.
        slot_id = {(r["day"], r["period_no"]): r["slot_id"] for r in self.list_rows("time_slot")}
        self.set_unavailable("faculty", "F03", [slot_id[("Monday", 1)], slot_id[("Monday", 2)]])
        self.set_unavailable("room", "L02", [slot_id[("Wednesday", 5)]])
