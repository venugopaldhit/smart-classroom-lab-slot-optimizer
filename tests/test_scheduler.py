"""Test cases TC-01 .. TC-10 from the project report (section 7.2)."""
import csv

import pytest

from database import Database
from models import Course, Entry, Faculty, Problem, Room, StudentGroup, TimeSlot
from reports import CSV_COLUMNS, compute_metrics, export_csv, timetable_rows, unscheduled_sessions
from scheduler import generate, move_session
from validator import Reservations, hard_violation, validate_schedule


def make_problem(courses, rooms=None, unavailable_f=(), unavailable_r=(), periods=2):
    rooms = rooms or [
        Room("R1", "Room 1", 60, "Classroom"),
        Room("L1", "Lab 1", 60, "Lab"),
    ]
    slots = [
        TimeSlot(i + 1, "Monday", i + 1, f"{9 + i}:00", f"{10 + i}:00") for i in range(periods)
    ]
    return Problem(
        courses=courses,
        faculty=[Faculty("F1", "Fac 1"), Faculty("F2", "Fac 2")],
        rooms=rooms,
        groups=[StudentGroup("G1", "Group 1", 40), StudentGroup("G2", "Group 2", 40)],
        slots=slots,
        faculty_unavailable=set(unavailable_f),
        room_unavailable=set(unavailable_r),
    )


def course(cid="C1", fid="F1", gid="G1", spw=1, dur=1, lab=False, n=30):
    return Course(cid, cid, fid, gid, spw, dur, lab, n)


# TC-01 ---------------------------------------------------------------
def test_tc01_same_room_same_slot_is_prevented():
    p = make_problem([course("C1", "F1", "G1"), course("C2", "F2", "G2")])
    res = Reservations()
    res.add(p.course_map["C1"], "R1", [1])
    v = hard_violation(p, res, p.course_map["C2"], p.room_map["R1"], [p.slot_map[1]])
    assert v and v.code == "ROOM_CLASH"
    # and the final validator catches it too
    bad = [Entry("C1", "R1", 1, 1), Entry("C2", "R1", 1, 1)]
    assert any(x.code == "ROOM_CLASH" for x in validate_schedule(p, bad))


def test_tc01_database_blocks_double_booking():
    db = Database(":memory:")
    db.load_sample_data()
    with pytest.raises(Exception):
        db.save_schedule([Entry("C101", "R01", 1, 1), Entry("C103", "R01", 1, 1)])


# TC-02 ---------------------------------------------------------------
def test_tc02_faculty_cannot_teach_two_classes_at_once():
    p = make_problem([course("C1", "F1", "G1"), course("C2", "F1", "G2")])
    res = Reservations()
    res.add(p.course_map["C1"], "R1", [1])
    other_room = Room("R2", "Room 2", 60)
    v = hard_violation(p, res, p.course_map["C2"], other_room, [p.slot_map[1]])
    assert v and v.code == "FACULTY_CLASH"


# TC-03 ---------------------------------------------------------------
def test_tc03_student_group_cannot_have_concurrent_classes():
    p = make_problem([course("C1", "F1", "G1"), course("C2", "F2", "G1")])
    res = Reservations()
    res.add(p.course_map["C1"], "R1", [1])
    v = hard_violation(p, res, p.course_map["C2"], Room("R2", "Room 2", 60), [p.slot_map[1]])
    assert v and v.code == "GROUP_CLASH"


# TC-04 ---------------------------------------------------------------
def test_tc04_class_strength_above_capacity_rejected():
    p = make_problem([course("C1", n=50)], rooms=[Room("R1", "Small", 40)])
    v = hard_violation(p, Reservations(), p.courses[0], p.rooms[0], [p.slot_map[1]])
    assert v and v.code == "CAPACITY"


# TC-05 ---------------------------------------------------------------
def test_tc05_lab_course_in_non_lab_room_rejected():
    p = make_problem([course("C1", lab=True)])
    v = hard_violation(p, Reservations(), p.courses[0], p.room_map["R1"], [p.slot_map[1]])
    assert v and v.code == "ROOM_TYPE"
    ok = hard_violation(p, Reservations(), p.courses[0], p.room_map["L1"], [p.slot_map[1]])
    assert ok is None


# TC-06 ---------------------------------------------------------------
def test_tc06_faculty_unavailable_slot_rejected():
    p = make_problem([course("C1")], unavailable_f={("F1", 1)})
    v = hard_violation(p, Reservations(), p.courses[0], p.room_map["R1"], [p.slot_map[1]])
    assert v and v.code == "FACULTY_UNAVAILABLE"
    result = generate(p)
    assert [e.slot_id for e in result.entries] == [2]  # pushed to the free slot


# TC-07 ---------------------------------------------------------------
def test_tc07_course_without_feasible_assignment_is_unscheduled():
    p = make_problem([course("C1", lab=True, n=30)], rooms=[Room("R1", "Room 1", 60)])
    result = generate(p)
    assert result.entries == []
    assert len(result.unscheduled) == 1
    assert result.unscheduled[0].course_id == "C1"
    assert result.unscheduled[0].reason
    assert unscheduled_sessions(p, result.entries)[0].course_id == "C1"


# TC-08 ---------------------------------------------------------------
def test_tc08_valid_assignment_is_accepted():
    p = make_problem([course("C1")])
    result = generate(p)
    assert len(result.entries) == 1
    assert validate_schedule(p, result.entries) == []


# TC-09 ---------------------------------------------------------------
def test_tc09_regenerate_after_room_becomes_unavailable():
    db = Database(":memory:")
    db.load_sample_data()
    first = generate(db.load_problem())
    used_rooms = {e.room_id for e in first.entries}
    assert "R01" in used_rooms

    all_slots = [s["slot_id"] for s in db.list_rows("time_slot")]
    db.set_unavailable("room", "R01", all_slots)  # R01 closed for the whole week
    problem = db.load_problem()
    second = generate(problem)
    assert all(e.room_id != "R01" for e in second.entries)
    assert validate_schedule(problem, second.entries) == []


# TC-10 ---------------------------------------------------------------
def test_tc10_csv_export_has_expected_fields(tmp_path):
    db = Database(":memory:")
    db.load_sample_data()
    problem = db.load_problem()
    result = generate(problem)
    path = tmp_path / "out" / "timetable.csv"
    n = export_csv(timetable_rows(problem, result.entries), str(path))
    assert n == len(result.entries)
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == CSV_COLUMNS
        assert len(list(reader)) == n


# Extra tests ---------------------------------------------------------
def test_sample_data_gives_conflict_free_complete_schedule():
    db = Database(":memory:")
    db.load_sample_data()
    problem = db.load_problem()
    result = generate(problem)
    m = compute_metrics(problem, result.entries, result.elapsed)
    assert m["violations"] == []
    assert m["sessions_scheduled"] == m["sessions_required"] == 11
    assert result.unscheduled == []


def test_multi_period_session_uses_contiguous_slots():
    p = make_problem([course("C1", lab=True, dur=2)], periods=4)
    result = generate(p)
    periods = sorted(p.slot_map[e.slot_id].period_no for e in result.entries)
    assert len(periods) == 2 and periods[1] == periods[0] + 1
    assert validate_schedule(p, result.entries) == []


def test_manual_move_blocked_by_validator_and_allowed_when_free():
    db = Database(":memory:")
    db.load_sample_data()
    problem = db.load_problem()
    entries = generate(problem).entries
    c101 = next(e for e in entries if e.course_id == "C101" and e.session_no == 1)
    c103 = next(e for e in entries if e.course_id == "C103" and e.session_no == 1)

    # Faculty 3 is unavailable Monday P1 (sample data) -> moving C103 there must be blocked.
    mon_p1 = next(s for s in problem.slots if s.day == "Monday" and s.period_no == 1)
    new, violations = move_session(problem, entries, "C103", 1, "R02", mon_p1.slot_id)
    assert violations and new == entries

    # Moving onto the slot C101 occupies in the same room is a room clash.
    new, violations = move_session(problem, entries, "C103", 1, c101.room_id, c101.slot_id)
    assert violations and violations[0].code in {"ROOM_CLASH", "GROUP_CLASH", "FACULTY_UNAVAILABLE"}

    # A free slot is accepted and the result still validates.
    used = {e.slot_id for e in entries}
    free = next(s for s in problem.slots if s.slot_id not in used and s.day == "Friday")
    new, violations = move_session(problem, entries, "C103", 1, "R02", free.slot_id)
    assert violations == []
    assert validate_schedule(problem, new) == []


def test_database_input_validation():
    db = Database(":memory:")
    with pytest.raises(ValueError):
        db.add("room", {"room_id": "R1", "room_name": "X", "capacity": "-5", "room_type": "Classroom"})
    with pytest.raises(ValueError):
        db.add("room", {"room_id": "R1", "room_name": "X", "capacity": "abc", "room_type": "Classroom"})
    with pytest.raises(ValueError):
        db.add("time_slot", {"day": "Monday", "period_no": 1, "start_time": "10:00", "end_time": "09:00"})
    with pytest.raises(ValueError):
        db.add("course", {"course_id": "C1", "title": "T", "faculty_id": "NOPE", "group_id": "NOPE",
                          "sessions_per_week": 1, "duration": 1, "needs_lab": 0, "expected_students": 10})
    db.add("faculty", {"faculty_id": "F1", "name": "A"})
    with pytest.raises(ValueError):  # duplicate id
        db.add("faculty", {"faculty_id": "F1", "name": "B"})
