# Smart Classroom & Lab Slot Optimizer

A Python desktop application that generates conflict-free classroom and laboratory
timetables. It stores data in **SQLite**, provides a **Tkinter** interface and uses a
**constraint-based heuristic scheduler** (plain algorithms - no AI/ML).

> Mini Project, 5th Semester B.E. (CSE), Sri Siddhartha School of Engineering, Tumakuru
> (VTU) - 2025-26
> **Team:** Sowmya S (1HM25CS408), Thejaswini T K (1HM25CS409)
> **Guide:** Prof. Shaida Ahamed, Assistant Professor, Dept. of CSE

## Features

| Report ID | Feature | Where |
|---|---|---|
| FR-01 | Add / view / edit / remove courses | *Courses* tab |
| FR-02 | Faculty records and availability | *Faculty* + *Availability* tabs |
| FR-03 | Room capacity, type, equipment | *Rooms* tab |
| FR-04 | Days and time slots | *Time slots* tab |
| FR-05 | Generate a schedule | *Generate* tab -> `scheduler.generate` |
| FR-06 | Room / faculty / group overlap checks | `validator.py` |
| FR-07 | Capacity and lab-room checks | `validator.py` |
| FR-08 | Unscheduled sessions with reasons | *Generate* / *Reports* tabs |
| FR-09 | Weekly timetable by faculty, group, room or day | *Timetable* tab |
| FR-10 | CSV export | *Timetable* tab -> `reports.export_csv` |

Extra: manual "Move session" (blocked by the validator if it creates a conflict),
room-utilization report, database backup.

## Quick start

Requires **Python 3.10+**. Tkinter ships with the standard Windows/macOS installers;
on Debian/Ubuntu run `sudo apt install python3-tk`.

```bash
git clone https://github.com/<your-username>/smart-classroom-lab-slot-optimizer.git
cd smart-classroom-lab-slot-optimizer
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt   # only needed for running the tests
python main.py                    # opens the application
```

Try it quickly:

1. Open **Dashboard** -> **Load sample data (Appendix A)**.
2. **Generate** tab -> **Generate timetable**.
3. **Timetable** tab -> view by faculty / group / room, try **Move selected session...**
   onto a busy slot to see the validator block it, then **Export CSV...**.

No GUI? Run the headless demo (loads sample data, generates, prints metrics, writes
`exports/timetable.csv`):

```bash
python main.py --demo
```

## How the scheduler works

```
1. Expand each course into its weekly sessions
2. Sort sessions most-constrained first (fewest feasible room/slot options)
3. For each session
     a. build candidate (room, block of consecutive slots) pairs
     b. discard candidates that break a HARD constraint
     c. score the rest with the SOFT constraints
     d. choose the lowest score and reserve the room, faculty, group and time
4. If no candidate exists -> record the session as unscheduled (with a reason)
5. Re-validate the whole timetable
```

**Hard constraints** (`validator.py`): one class per room / faculty / group per slot;
room capacity >= class strength; lab courses only in lab rooms (theory courses in
classrooms); faculty and room availability; multi-period sessions use contiguous
periods on one day.

**Soft constraints** (`scheduler.preference_penalty`) - lower is better:

```
Score = w1*FacultyGap + w2*RoomFit + w3*ConsecutivePeriods + w4*PreferredSlot + w5*SameDay
```

`w5` (spread a course's sessions over different days) is a small addition to the four
terms in the report. All weights can be changed on the *Generate* tab.

## Project structure

```
main.py            entry point (GUI, or --demo)
models.py          data classes (Course, Room, Entry, Problem, Weights, ...)
database.py        SQLite schema, validated CRUD, sample data, backup
validator.py       hard constraints + final timetable validation
scheduler.py       heuristic scheduler, soft-constraint scoring, move_session
reports.py         timetable rows, metrics, unscheduled report, CSV export
ui/                Tkinter screens (dashboard, forms, availability, generate, timetable, reports)
tests/             pytest tests for TC-01 .. TC-10 and more
data/              SQLite database is created here (git-ignored)
exports/           CSV exports (git-ignored)
docs/              report, presentation, screenshots
```

The scheduler, validator, database and reports modules never import Tkinter, so they
can be tested without a display.

## Testing

```bash
pip install -r requirements.txt
pytest
```

| Test ID | Scenario | Test |
|---|---|---|
| TC-01 | Same room and slot requested twice | `test_tc01_*` |
| TC-02 | Faculty has two classes at once | `test_tc02_*` |
| TC-03 | Student group has concurrent classes | `test_tc03_*` |
| TC-04 | Strength exceeds capacity | `test_tc04_*` |
| TC-05 | Lab course in a non-lab room | `test_tc05_*` |
| TC-06 | Faculty unavailable | `test_tc06_*` |
| TC-07 | No feasible assignment -> unscheduled | `test_tc07_*` |
| TC-08 | Valid assignment accepted | `test_tc08_*` |
| TC-09 | Regenerate after a room becomes unavailable | `test_tc09_*` |
| TC-10 | CSV export fields | `test_tc10_*` |

### Test execution record (fill in for the report, section 7.4)

Run `python main.py --demo` (or press *Generate*) and copy the values:

| Metric | Observed value | Date / dataset |
|---|---|---|
| Hard-constraint violations | | |
| Sessions scheduled / required | | |
| Room utilization | | |
| Unscheduled sessions | | |
| Generation time | | |

## Limitations

The heuristic is greedy and does not guarantee an optimal timetable; if it dead-ends it
lists the session as unscheduled instead of backtracking. Intended for one department or
a small institution. See *Future enhancements* below.

## Future enhancements

Backtracking / local search, drag-and-drop editing, multiple departments, faculty leave
and room maintenance, Excel/PDF/calendar export, configurable weights profiles.

## Team workflow

`main` is always working. Work on a branch (`feature/<name>`), push, open a Pull
Request, have your partner review it, then merge. GitHub Actions runs the tests on every
push (`.github/workflows/tests.yml`).

## License

MIT - see [LICENSE](LICENSE).
