"""Tests for the reproduction and mortality system (v0.2).

Everything runs against temporary databases. The user's save is only ever
copied for a read-only migration check.
"""

import shutil
import sqlite3
import sys
import tempfile
import traceback
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import database.database as dbmod
from database.database import connection, initialize_database, transaction
from simulation import config, engine, mortality, reproduction
from simulation.calendar import format_date
from simulation.citizens import generate_population
from simulation.clock import (
    AVERAGE_MONTH_DAYS,
    SIMULATED_MONTHS_PER_REAL_DAY,
    SIMULATION_SPEED,
    advance_clock,
    initialize_clock,
    peek_simulation_date,
)
from simulation.demographics import collect_statistics, format_report
from simulation.lifecycle import annual_to_monthly

RESULTS = []
CREATED = []

START = datetime(1, 1, 1)


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition)))
    print(("PASS " if condition else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def temp_db(name):
    path = Path(tempfile.gettempdir()) / f"mccntry-lifecycle-{name}.db"
    if path.exists():
        path.unlink()
    CREATED.append(path)
    return path


@contextmanager
def patched_config(**values):
    original = {name: getattr(config, name) for name in values}
    try:
        for name, value in values.items():
            setattr(config, name, value)
        yield
    finally:
        for name, value in original.items():
            setattr(config, name, value)


def set_clock(when):
    with transaction() as db:
        db.execute(
            "UPDATE clock SET simulation_date = ?, last_real_time = ? "
            "WHERE id = 1",
            (when.isoformat(), datetime.now(timezone.utc).isoformat()),
        )


def fresh_db(name):
    path = temp_db(name)
    dbmod.DATABASE_PATH = path
    initialize_clock()
    set_clock(START)
    engine.initialize_engine()
    return path


def insert_citizen(db, label, gender="female", age=25, is_alive=1,
                   death_date=None):
    birth_date = format_date(1 - age, 1, 1)
    cursor = db.execute("""
        INSERT INTO citizens (
            first_name, last_name, birth_date, gender, occupation,
            education, monthly_income, wealth, happiness, party_id,
            is_alive, death_date
        ) VALUES (?, 'Test', ?, ?, 'unemployed', 'none', 0, 0, 50, NULL, ?, ?)
    """, (label, birth_date, gender, is_alive, death_date))
    return cursor.lastrowid


def living_count():
    with connection() as db:
        return db.execute(
            "SELECT COUNT(*) FROM citizens WHERE is_alive = 1"
        ).fetchone()[0]


def next_month(moment):
    if moment.month == 12:
        return datetime(moment.year + 1, 1, 1)
    return datetime(moment.year, moment.month + 1, 1)


def test_clock_speed():
    fresh_db("clock-speed")

    one_day_ago = datetime.now(timezone.utc) - timedelta(days=1)
    with transaction() as db:
        db.execute(
            "UPDATE clock SET simulation_date = ?, last_real_time = ? "
            "WHERE id = 1",
            (START.isoformat(), one_day_ago.isoformat()),
        )

    advanced = advance_clock()
    elapsed_days = (advanced - START).total_seconds() / 86400.0

    check("one real day advances two simulated months",
          abs(elapsed_days - SIMULATION_SPEED) < 0.01,
          f"{elapsed_days:.4f} simulated days")
    check("speed is two average Gregorian months per real day",
          SIMULATED_MONTHS_PER_REAL_DAY == 2
          and abs(SIMULATION_SPEED - 2 * AVERAGE_MONTH_DAYS) < 1e-9,
          f"{SIMULATION_SPEED:.5f} days/real day")


def test_rates():
    check("population capacity is 2,000",
          config.POPULATION_CAPACITY == 2000,
          str(config.POPULATION_CAPACITY))

    adults = [reproduction.fertility_annual(age) for age in (18, 25, 39)]
    middle = [reproduction.fertility_annual(age) for age in (40, 50, 59)]
    teens = [reproduction.fertility_annual(age) for age in (13, 16, 17)]
    seniors = [reproduction.fertility_annual(age) for age in (60, 70, 74)]
    old = [reproduction.fertility_annual(age) for age in (75, 90, 120)]

    check("adults are fertile", all(rate > 0 for rate in adults), str(adults))
    check("middle-aged are fertile", all(rate > 0 for rate in middle),
          str(middle))
    check("middle-aged fertility is reduced",
          max(middle) < min(adults),
          f"{max(middle)} < {min(adults)}")
    check("teens are not fertile", all(rate == 0 for rate in teens))
    check("seniors are not fertile", all(rate == 0 for rate in seniors))
    check("elderly are not fertile", all(rate == 0 for rate in old))

    ages = list(range(0, 111))
    rates = [mortality.annual_mortality(age) for age in ages]
    monotonic = all(
        rates[index] <= rates[index + 1]
        for index in range(len(rates) - 1)
    )
    check("mortality never decreases with age", monotonic)
    check("mortality rises substantially with age",
          rates[-1] > rates[0] * 100,
          f"{rates[0]} -> {rates[-1]}")
    check("young citizens are much safer than the elderly",
          mortality.annual_mortality(10) < mortality.annual_mortality(70))

    monthly = annual_to_monthly(0.18)
    check("annual rates convert to smaller monthly rates",
          0.0 < monthly < 0.18, str(monthly))


def test_controlled_births():
    fresh_db("births")

    with patched_config(
        FERTILITY_ANNUAL={"adult": 1.0, "middle_aged": 0.0},
        MORTALITY_ANNUAL=((0, 0.0),),
        BIRTH_SPACING_DAYS=0,
    ):
        with transaction() as db:
            mother_id = insert_citizen(db, "Mother", "female", 25)
            father_id = insert_citizen(db, "Father", "male", 25)

        summary = engine.process_pending(datetime(1, 2, 1))
        check("eligible couple produces a birth", summary["births"] == 1,
              str(summary))
        check("no deaths when mortality is zero", summary["deaths"] == 0)

        with connection() as db:
            child = db.execute("""
                SELECT * FROM citizens
                WHERE id NOT IN (?, ?)
                ORDER BY id DESC
                LIMIT 1
            """, (mother_id, father_id)).fetchone()
            birth = db.execute(
                "SELECT * FROM births ORDER BY id DESC LIMIT 1"
            ).fetchone()

        check("newborn receives a unique id",
              child is not None and child["id"] not in (mother_id, father_id))
        check("newborn records both parents",
              child["mother_id"] == mother_id
              and child["father_id"] == father_id)
        check("newborn birth date is the simulation date",
              child["birth_date"] == "0001-02-01", child["birth_date"])
        check("newborn is a living child",
              child["is_alive"] == 1
              and engine.citizen_life_stage(child["birth_date"],
                                            datetime(1, 2, 1)) == "child")
        check("newborn starts with child-level attributes",
              child["occupation"] == "child"
              and child["education"] == "none"
              and child["monthly_income"] == 0
              and child["wealth"] == 0)
        check("newborn gender is valid",
              child["gender"] in ("male", "female"), child["gender"])
        check("birth record links child and parents",
              birth is not None
              and birth["child_id"] == child["id"]
              and birth["mother_id"] == mother_id
              and birth["father_id"] == father_id
              and birth["simulation_date"] == "0001-02-01T00:00:00")

        # Re-processing the same simulated month is a no-op.
        repeat = engine.process_pending(datetime(1, 2, 1))
        check("same month is never processed twice",
              repeat["months"] == 0 and repeat["births"] == 0
              and repeat["deaths"] == 0,
              str(repeat))

        with connection() as db:
            birth_count = db.execute("SELECT COUNT(*) FROM births").fetchone()[0]
            distinct_children = db.execute(
                "SELECT COUNT(DISTINCT child_id) FROM births"
            ).fetchone()[0]
        check("birth records are not duplicated",
              birth_count == 1 and distinct_children == 1)

        # A later month may produce another birth; the previous one persists.
        later = engine.process_pending(datetime(1, 3, 1))
        check("later months can produce more births", later["births"] == 1,
              str(later))
        check("all births persist", living_count() == 4)

        # Capacity is measured on living citizens only.
        with patched_config(POPULATION_CAPACITY=living_count()):
            blocked = engine.process_pending(datetime(1, 4, 1))
        check("births stop at population capacity",
              blocked["births"] == 0 and living_count() == 4, str(blocked))

    set_clock(datetime(1, 3, 1))
    stats = collect_statistics()
    check("statistics count living citizens", stats["total"] == 4)
    check("statistics count all historical citizens",
          stats["historical_total"] == 4)
    check("statistics count births", stats["births"] == 2, str(stats["births"]))
    check("statistics count deaths", stats["deaths"] == 0)
    check("statistics expose capacity",
          stats["capacity"] == 2000
          and stats["remaining_capacity"] == 1996)
    check("statistics include recent birth counts and rates",
          stats["recent_births"] == 2 and stats["birth_rate"] > 0)
    check("gender distribution covers living citizens",
          sum(count for _, count in stats["genders"]) == 4)
    check("age distribution covers living citizens",
          sum(stats["ages"].values()) == 4)
    report = format_report(stats)
    check("report shows births, deaths and capacity",
          all(label in report for label in (
              "Births recorded", "Deaths recorded",
              "Population capacity", "Remaining capacity",
          )))

    # Restart: checkpoint and birth dates survive.
    engine.initialize_engine()
    engine.process_pending(datetime(1, 3, 1))
    check("restart does not duplicate births", stats["births"] == 2)
    check("restart keeps the same living population", living_count() == 4)


def test_ineligible_parents():
    fresh_db("ineligible")

    with patched_config(
        FERTILITY_ANNUAL={"adult": 1.0, "middle_aged": 0.0},
        MORTALITY_ANNUAL=((0, 0.0),),
        BIRTH_SPACING_DAYS=0,
    ):
        with transaction() as db:
            insert_citizen(db, "Teen", "female", 16)
            insert_citizen(db, "Senior", "female", 60)
            insert_citizen(db, "Old", "female", 80)
            insert_citizen(db, "Man", "male", 25)

        summary = engine.process_pending(datetime(1, 2, 1))
        check("teens, seniors and the elderly do not reproduce",
              summary["births"] == 0, str(summary))

        with transaction() as db:
            dead_mother = insert_citizen(
                db, "DeadMother", "female", 25, is_alive=0,
                death_date="0001-01-15T00:00:00",
            )
        summary = engine.process_pending(datetime(1, 3, 1))
        check("dead citizens do not reproduce", summary["births"] == 0,
              str(summary))
        with connection() as db:
            dead_births = db.execute(
                "SELECT COUNT(*) FROM births WHERE mother_id = ?",
                (dead_mother,),
            ).fetchone()[0]
        check("no birth record references a dead mother", dead_births == 0)

        with transaction() as db:
            insert_citizen(db, "AdultWoman", "female", 25)
        summary = engine.process_pending(datetime(1, 4, 1))
        check("a living eligible pair still reproduces", summary["births"] == 1,
              str(summary))


def test_mortality():
    fresh_db("mortality")

    with patched_config(
        FERTILITY_ANNUAL={},
        MORTALITY_ANNUAL=((0, 1.0),),
    ):
        with transaction() as db:
            old_id = insert_citizen(db, "Old", "male", 80)
            young_id = insert_citizen(db, "Young", "female", 20)

        summary = engine.process_pending(datetime(1, 2, 1))
        check("mortality applies to every living citizen at a forced rate",
              summary["deaths"] == 2, str(summary))

        with connection() as db:
            old = db.execute(
                "SELECT is_alive, death_date FROM citizens WHERE id = ?",
                (old_id,),
            ).fetchone()
            young = db.execute(
                "SELECT is_alive, death_date FROM citizens WHERE id = ?",
                (young_id,),
            ).fetchone()
            still_there = db.execute(
                "SELECT COUNT(*) FROM citizens WHERE id IN (?, ?)",
                (old_id, young_id),
            ).fetchone()[0]

        check("dead citizens are marked dead",
              old["is_alive"] == 0 and young["is_alive"] == 0)
        check("death date records the simulated month",
              old["death_date"] == "0001-02-01T00:00:00")
        check("dead citizens remain in the database", still_there == 2)

        repeat = engine.process_pending(datetime(1, 3, 1))
        check("citizens cannot die twice", repeat["deaths"] == 0)

        with connection() as db:
            death_date = db.execute(
                "SELECT death_date FROM citizens WHERE id = ?", (old_id,)
            ).fetchone()[0]
        check("death date is never overwritten",
              death_date == "0001-02-01T00:00:00")

    set_clock(datetime(1, 3, 1))
    stats = collect_statistics()
    check("statistics include deceased citizens",
          stats["total"] == 0
          and stats["historical_total"] == 2
          and stats["deaths"] == 2,
          f"total={stats['total']} historical={stats['historical_total']}")


def test_migration():
    path = temp_db("migration")
    conn = sqlite3.connect(path)
    try:
        conn.executescript("""
            CREATE TABLE citizens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                birth_date TEXT NOT NULL,
                gender TEXT NOT NULL,
                occupation TEXT NOT NULL,
                education TEXT NOT NULL,
                monthly_income INTEGER NOT NULL,
                wealth INTEGER NOT NULL,
                happiness INTEGER NOT NULL,
                party_id INTEGER,
                is_alive INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT 'old'
            );
            INSERT INTO citizens (
                first_name, last_name, birth_date, gender, occupation,
                education, monthly_income, wealth, happiness, is_alive
            ) VALUES
                ('Old', 'Citizen', '0001-01-01', 'female', 'farmer',
                 'primary', 100, 200, 50, 1),
                ('Older', 'Citizen', '-0049-06-15', 'male', 'retired',
                 'secondary', 0, 500, 60, 1);
        """)
        conn.commit()
    finally:
        conn.close()

    dbmod.DATABASE_PATH = path
    initialize_database()

    with connection() as db:
        columns = {
            row["name"] for row in db.execute("PRAGMA table_info(citizens)")
        }
        rows = db.execute("""
            SELECT first_name, last_name, birth_date, is_alive
            FROM citizens ORDER BY id
        """).fetchall()
        foreign_keys = {
            row["from"] for row in db.execute("PRAGMA foreign_key_list(citizens)")
        }
        tables = {
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    check("migration adds lifecycle columns",
          {"mother_id", "father_id", "death_date"} <= columns, str(columns))
    check("migration preserves existing citizen rows",
          [(row["first_name"], row["last_name"], row["birth_date"],
            row["is_alive"]) for row in rows] == [
              ("Old", "Citizen", "0001-01-01", 1),
              ("Older", "Citizen", "-0049-06-15", 1),
          ])
    check("migration creates parent foreign keys",
          {"mother_id", "father_id"} <= foreign_keys, str(foreign_keys))
    check("migration creates births and engine_state tables",
          {"births", "engine_state"} <= tables, str(tables))


def test_real_save_migration():
    save = PROJECT / "saves" / "microcountry.db"
    if not save.exists():
        print("SKIP real save migration check (no save file)")
        return

    path = temp_db("save-copy")
    shutil.copy2(save, path)

    conn = sqlite3.connect(path)
    try:
        before_count = conn.execute("SELECT COUNT(*) FROM citizens").fetchone()[0]
        before_rows = conn.execute("""
            SELECT id, birth_date, first_name, last_name
            FROM citizens ORDER BY id
        """).fetchall()
    finally:
        conn.close()

    dbmod.DATABASE_PATH = path
    initialize_database()

    with connection() as db:
        after_count = db.execute("SELECT COUNT(*) FROM citizens").fetchone()[0]
        after_rows = [
            (row["id"], row["birth_date"], row["first_name"], row["last_name"])
            for row in db.execute("""
                SELECT id, birth_date, first_name, last_name
                FROM citizens ORDER BY id
            """)
        ]
        columns = {
            row["name"] for row in db.execute("PRAGMA table_info(citizens)")
        }

    check("existing save citizens remain intact",
          before_count == after_count and before_rows == after_rows,
          f"{before_count} -> {after_count}")
    check("existing save is migrated in place",
          {"mother_id", "father_id", "death_date"} <= columns)
    if before_count == 1000:
        check("the real save still has 1,000 citizens", after_count == 1000)


def test_extended_simulation():
    path = temp_db("extended")
    dbmod.DATABASE_PATH = path
    initialize_clock()
    set_clock(START)
    generate_population(seed=42)
    engine.initialize_engine()

    start = peek_simulation_date()
    target = datetime(start.year + 50, start.month, start.day)

    total_births = 0
    total_deaths = 0
    months = 0
    max_living = living_count()
    reached_capacity = False

    current = start
    while True:
        current = next_month(current)
        if current > target:
            break

        summary = engine.process_pending(current)
        total_births += summary["births"]
        total_deaths += summary["deaths"]
        months += 1

        population = living_count()
        max_living = max(max_living, population)
        if population >= config.POPULATION_CAPACITY:
            reached_capacity = True

    set_clock(target)
    stats = collect_statistics()

    with connection() as db:
        birth_rows = db.execute("""
            SELECT child_id, mother_id, father_id, simulation_date
            FROM births ORDER BY id
        """).fetchall()
        duplicate_children = db.execute("""
            SELECT COUNT(*), COUNT(DISTINCT child_id) FROM births
        """).fetchone()
        orphan_records = db.execute("""
            SELECT COUNT(*) FROM births b
            LEFT JOIN citizens c ON c.id = b.child_id
            LEFT JOIN citizens m ON m.id = b.mother_id
            LEFT JOIN citizens f ON f.id = b.father_id
            WHERE c.id IS NULL OR m.id IS NULL OR f.id IS NULL
        """).fetchone()[0]
        wrong_birth_dates = db.execute("""
            SELECT COUNT(*) FROM births b
            JOIN citizens c ON c.id = b.child_id
            WHERE c.birth_date != substr(b.simulation_date, 1, 10)
        """).fetchone()[0]
        dead_rows = db.execute("""
            SELECT COUNT(*) FROM citizens
            WHERE is_alive = 0 AND death_date IS NOT NULL
        """).fetchone()[0]
        ages = [
            engine.citizen_age(row["birth_date"])
            for row in db.execute(
                "SELECT birth_date FROM citizens WHERE is_alive = 1"
            )
        ]

    check("accelerated simulation runs 600 months", months == 600, str(months))
    check("population never exceeds capacity",
          max_living <= config.POPULATION_CAPACITY,
          f"max={max_living}")
    check("population grows but stays within capacity",
          stats["total"] > 1000 and stats["total"] <= config.POPULATION_CAPACITY,
          f"living={stats['total']}")
    check("births occur in the extended simulation", total_births > 0,
          str(total_births))
    check("deaths occur in the extended simulation", total_deaths > 0,
          str(total_deaths))
    check("statistics match the engine totals",
          stats["births"] == total_births
          and stats["deaths"] == total_deaths,
          f"births {stats['births']}/{total_births}, "
          f"deaths {stats['deaths']}/{total_deaths}")
    check("historical records include the deceased",
          stats["historical_total"] == stats["total"] + stats["deaths"]
          and dead_rows == stats["deaths"])
    check("gender and age distributions cover living citizens",
          sum(count for _, count in stats["genders"]) == stats["total"]
          and sum(stats["ages"].values()) == stats["total"])
    check("all birth records are unique",
          duplicate_children[0] == duplicate_children[1])
    check("all birth records reference existing parents and children",
          orphan_records == 0, str(orphan_records))
    check("every newborn is born on its recorded simulation date",
          wrong_birth_dates == 0, str(wrong_birth_dates))
    check("living ages are all valid",
          ages and min(ages) >= 0 and max(ages) <= 200,
          f"{min(ages) if ages else None}-{max(ages) if ages else None}")

    # Birth spacing per mother.
    spacing_violations = []
    last_by_mother = {}
    for row in birth_rows:
        moment = datetime.fromisoformat(row["simulation_date"])
        previous = last_by_mother.get(row["mother_id"])
        if previous is not None and (moment - previous).days < config.BIRTH_SPACING_DAYS:
            spacing_violations.append(row["mother_id"])
        last_by_mother[row["mother_id"]] = moment
    check("birth spacing is respected per mother",
          not spacing_violations, str(len(spacing_violations)))

    before_repeat = stats["historical_total"]
    repeat = engine.process_pending(target)
    check("reopening at the same date does not duplicate events",
          repeat["months"] == 0 and repeat["births"] == 0
          and repeat["deaths"] == 0
          and stats["historical_total"] == before_repeat,
          str(repeat))

    report = format_report(stats)
    check("extended report shows lifecycle statistics",
          all(label in report for label in (
              "Births recorded", "Deaths recorded",
              "Birth rate", "Population capacity",
          )))

    print()
    print("EXTENDED SIMULATION (50 simulated years)")
    print(f"  months processed:      {months}")
    print(f"  starting population:   1,000")
    print(f"  living population:     {stats['total']:,}")
    print(f"  historical citizens:   {stats['historical_total']:,}")
    print(f"  births:                {stats['births']:,}")
    print(f"  deaths:                {stats['deaths']:,}")
    print(f"  peak living:           {max_living:,}")
    print(f"  reached capacity:      {'yes' if reached_capacity else 'no'}")
    print(f"  age range (living):    {min(ages) if ages else 0}-{max(ages) if ages else 0}")
    print("  living life stages:")
    for label, count in stats["life_stages"]:
        print(f"    {label:<12} {count:>6,}")


def run():
    original_path = dbmod.DATABASE_PATH
    try:
        test_clock_speed()
        test_rates()
        test_controlled_births()
        test_ineligible_parents()
        test_mortality()
        test_migration()
        test_real_save_migration()
        test_extended_simulation()
    finally:
        dbmod.DATABASE_PATH = original_path
        for path in CREATED:
            if path.exists():
                try:
                    path.unlink()
                except PermissionError:
                    pass

    failed = [name for name, ok in RESULTS if not ok]
    print()
    print(f"{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    return not failed


if __name__ == "__main__":
    try:
        success = run()
    except Exception:
        traceback.print_exc()
        success = False
    sys.exit(0 if success else 1)
