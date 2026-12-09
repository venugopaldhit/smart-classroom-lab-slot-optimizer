"""Plain data classes shared by every layer.

No database or GUI code lives here, so the scheduler can be tested without
opening the application.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
ROOM_TYPES = ("Classroom", "Lab")


@dataclass(frozen=True)
class Faculty:
    faculty_id: str
    name: str
    department: str = ""


@dataclass(frozen=True)
class Room:
    room_id: str
    room_name: str
    capacity: int
    room_type: str = "Classroom"  # "Classroom" or "Lab"
    equipment: str = ""


@dataclass(frozen=True)
class StudentGroup:
    group_id: str
    group_name: str
    size: int
    department: str = ""
    semester: int = 0


@dataclass(frozen=True)
class TimeSlot:
    slot_id: int
    day: str
    period_no: int
    start_time: str
    end_time: str

    @property
    def label(self) -> str:
        return f"{self.day} P{self.period_no} ({self.start_time}-{self.end_time})"


@dataclass(frozen=True)
class Course:
    course_id: str
    title: str
    faculty_id: str
    group_id: str
    sessions_per_week: int
    duration: int  # number of consecutive periods per session
    needs_lab: bool
    expected_students: int


@dataclass(frozen=True)
class Entry:
    """One occupied (room, slot) of one session. A 2-period session has 2 entries."""

    course_id: str
    room_id: str
    slot_id: int
    session_no: int


class Violation(NamedTuple):
    code: str
    message: str


@dataclass
class Unscheduled:
    course_id: str
    session_no: int
    reason: str


@dataclass
class Weights:
    """Configurable weights for the soft-constraint score (lower score = better).

    Score = w1*FacultyGap + w2*RoomFit + w3*ConsecutivePeriods
            + w4*PreferredSlot + w5*SameDay
    (w5 is a small extension that spreads a course's sessions over the week.)
    """

    faculty_gap: float = 3.0
    room_fit: float = 2.0
    consecutive: float = 2.0
    preferred_slot: float = 1.0
    same_day: float = 4.0
    max_consecutive: int = 3
    theory_preferred_periods: Tuple[int, ...] = (1, 2, 3, 4)
    lab_preferred_periods: Tuple[int, ...] = (3, 4, 5, 6)


@dataclass
class ScheduleResult:
    entries: List[Entry]
    unscheduled: List[Unscheduled]
    elapsed: float  # seconds


class Problem:
    """Everything the scheduler needs, held in memory."""

    def __init__(
        self,
        courses: Iterable[Course],
        faculty: Iterable[Faculty],
        rooms: Iterable[Room],
        groups: Iterable[StudentGroup],
        slots: Iterable[TimeSlot],
        faculty_unavailable: Optional[Set[Tuple[str, int]]] = None,
        room_unavailable: Optional[Set[Tuple[str, int]]] = None,
    ) -> None:
        self.courses = list(courses)
        self.faculty = list(faculty)
        self.rooms = list(rooms)
        self.groups = list(groups)
        self.slots = sorted(slots, key=lambda s: (self.day_index(s.day), s.period_no))
        self.faculty_unavailable = set(faculty_unavailable or ())
        self.room_unavailable = set(room_unavailable or ())

        self.course_map: Dict[str, Course] = {c.course_id: c for c in self.courses}
        self.faculty_map: Dict[str, Faculty] = {f.faculty_id: f for f in self.faculty}
        self.room_map: Dict[str, Room] = {r.room_id: r for r in self.rooms}
        self.group_map: Dict[str, StudentGroup] = {g.group_id: g for g in self.groups}
        self.slot_map: Dict[int, TimeSlot] = {s.slot_id: s for s in self.slots}
        self._windows: Dict[int, List[Tuple[TimeSlot, ...]]] = {}

    @staticmethod
    def day_index(day: str) -> int:
        return DAYS.index(day) if day in DAYS else len(DAYS)

    def windows(self, duration: int) -> List[Tuple[TimeSlot, ...]]:
        """All blocks of `duration` consecutive periods on the same day."""
        if duration in self._windows:
            return self._windows[duration]
        result: List[Tuple[TimeSlot, ...]] = []
        by_day: Dict[str, List[TimeSlot]] = {}
        for s in self.slots:
            by_day.setdefault(s.day, []).append(s)
        for day_slots in by_day.values():
            for i in range(len(day_slots) - duration + 1):
                block = tuple(day_slots[i : i + duration])
                if all(
                    block[k + 1].period_no == block[k].period_no + 1
                    for k in range(duration - 1)
                ):
                    result.append(block)
        self._windows[duration] = result
        return result
