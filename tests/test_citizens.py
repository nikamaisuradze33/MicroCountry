"""Tests for the v0.1 citizen system. Runs against temporary databases."""

import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import database.database as dbmod
from database.database import connection, initialize_database
from simulation.calendar import age_on, days_from_civil, parse_date
from simulation.clock import initialize_clock, peek_simulation_date
from simulation.citizens import (
    EDUCATION_RANK,
    NON_WORKING_OCCUPATIONS,
    OCCUPATIONS,
    PopulationExistsError,
    ensure_population,
    generate_population,
    population_count,
)
from simulation.demographics import (
    INCOME_BINS,
    collect_statistics,
    format_report,
)

EDUCATION_BY_OCCUPATION = {
    job.name: job.min_education for job in OCCUPATIONS
}

RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition)))
    print(("PASS " if condition else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def income_bin(income):
    for label, minimum, maximum in INCOME_BINS:
        if maximum is None:
            if income >= minimum:
                return label
        elif minimum <= income <= maximum:
            return label
    return INCOME_BINS[-1][0]


def temp_db(name):
    path = Path(tempfile.gettempdir()) / f"mccntry-test-{name}.db"
    if path.exists():
        path.unlink()
    return path


def rows(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("""
            SELECT first_name, last_name, birth_date, gender, occupation,
                   education, monthly_income, wealth, happiness, party_id,
                   is_alive
            FROM citizens ORDER BY id
        """).fetchall()
    finally:
        conn.close()


def run():
    original_path = dbmod.DATABASE_PATH
    db_a = temp_db("a")
    db_b = temp_db("b")
    db_c = temp_db("c")

    try:
        # --- calendar sanity -------------------------------------------------
        check("day-number epoch", days_from_civil(1970, 1, 1) == 0)
        check("negative-year round trip",
              parse_date("-0089-03-14") == (-89, 3, 14))

        # --- fresh database + generation ------------------------------------
        dbmod.DATABASE_PATH = db_a
        initialize_clock()
        clock_before = peek_simulation_date()

        result = generate_population(seed=12345)
        check("generation reports 1,000", result["count"] == 1000)
        check("generation records its seed", result["seed"] == 12345)
        check("clock not advanced by generation",
              peek_simulation_date() == clock_before)

        check("exactly 1,000 citizens stored", population_count() == 1000)

        with connection() as db:
            ids = [row[0] for row in db.execute("SELECT id FROM citizens")]
            check("all IDs unique", len(set(ids)) == 1000)
            check("IDs are 1..1000",
                  sorted(ids) == list(range(1, 1001)))
            check("no citizens reference a party",
                  db.execute(
                      "SELECT COUNT(*) FROM citizens WHERE party_id IS NOT NULL"
                  ).fetchone()[0] == 0)
            check("all generated citizens alive",
                  db.execute(
                      "SELECT COUNT(*) FROM citizens WHERE is_alive = 1"
                  ).fetchone()[0] == 1000)
            check("population event recorded",
                  db.execute("""
                      SELECT COUNT(*) FROM events
                      WHERE event_type = 'population_generated'
                  """).fetchone()[0] == 1)
            check("event stores the seed",
                  "12345" in db.execute(
                      "SELECT data_json FROM events "
                      "WHERE event_type = 'population_generated'"
                  ).fetchone()[0])

            data = db.execute("""
                SELECT first_name, last_name, birth_date, gender, occupation,
                       education, monthly_income, wealth, happiness,
                       created_at
                FROM citizens
            """).fetchall()

        valid_genders = {"male", "female"}
        valid_education = set(EDUCATION_RANK)
        children = 0
        teenagers = 0
        retirees = 0
        workers = 0
        students = 0
        working_seniors = 0
        problems = []

        for row in data:
            age = age_on(row["birth_date"], clock_before)

            if row["gender"] not in valid_genders:
                problems.append(f"bad gender {row['gender']}")
            if row["education"] not in valid_education:
                problems.append(f"bad education {row['education']}")
            if not (0 <= row["happiness"] <= 100):
                problems.append("happiness out of range")
            if row["monthly_income"] < 0 or row["wealth"] < 0:
                problems.append("negative money")
            if not (0 <= age <= 100):
                problems.append(f"implausible age {age}")
            if "T" not in row["created_at"]:
                problems.append("created_at is not ISO 8601")

            occupation = row["occupation"]
            education = row["education"]

            if occupation == "child":
                children += 1
                if age >= 16:
                    problems.append(f"child aged {age}")
                if row["monthly_income"] != 0:
                    problems.append("child with income")
                if age < 6 and education != "none":
                    problems.append("young child with education")
            elif age < 16:
                problems.append(f"under-16 with occupation {occupation}")

            if 16 <= age < 18:
                teenagers += 1
                if occupation in ("doctor", "lawyer", "engineer"):
                    problems.append("teenager in a professional job")

            if occupation == "student":
                students += 1
                if not (16 <= age <= 24):
                    problems.append(f"student aged {age}")
                if row["monthly_income"] != 0:
                    problems.append("student with income")

            if occupation == "retired":
                retirees += 1
                if age < 65:
                    problems.append(f"retired aged {age}")
                if row["monthly_income"] < 400:
                    problems.append("retired without pension")
            elif age >= 65:
                if row["monthly_income"] < 0:
                    problems.append("negative pension/income")

            if occupation in ("unemployed", "homemaker"):
                if row["monthly_income"] != 0:
                    problems.append(f"{occupation} with income")

            if occupation not in NON_WORKING_OCCUPATIONS:
                workers += 1
                if age >= 65:
                    working_seniors += 1
                if row["monthly_income"] <= 0:
                    problems.append(f"worker {occupation} without income")
                required = EDUCATION_RANK[
                    EDUCATION_BY_OCCUPATION[occupation]
                ]
                if EDUCATION_RANK[education] < required:
                    problems.append(
                        f"{occupation} needs {EDUCATION_BY_OCCUPATION[occupation]}, "
                        f"has {education}"
                    )

            if age < 18 and row["wealth"] != 0:
                problems.append("minor with wealth")

        check("no contradictory records", not problems, "; ".join(problems[:5]))
        check("children present", children > 0, str(children))
        check("teenagers present", teenagers > 0, str(teenagers))
        check("retirees present", retirees > 0, str(retirees))
        check("students present", students > 0, str(students))
        check("workers present", workers > 0, str(workers))

        # Retirement is probabilistic, not automatic.
        check("some citizens work past retirement age", working_seniors > 0)

        # --- statistics come from the database ------------------------------
        stats = collect_statistics()
        with connection() as db:
            sql_total = db.execute(
                "SELECT COUNT(*) FROM citizens WHERE is_alive = 1"
            ).fetchone()[0]
            sql_avg = db.execute("""
                SELECT AVG(monthly_income), AVG(wealth), AVG(happiness)
                FROM citizens WHERE is_alive = 1
            """).fetchone()
            incomes = [row[0] for row in db.execute(
                "SELECT monthly_income FROM citizens WHERE is_alive = 1"
            )]
            wealth_values = [row[0] for row in db.execute(
                "SELECT wealth FROM citizens WHERE is_alive = 1"
            )]
            occupation_counts = {
                row[0]: row[1] for row in db.execute("""
                    SELECT occupation, COUNT(*) FROM citizens
                    WHERE is_alive = 1 GROUP BY occupation
                """)
            }

        check("report total matches database", stats["total"] == sql_total)
        check("gender counts match database",
              sum(count for _, count in stats["genders"]) == sql_total)
        check("age bands cover everyone",
              sum(stats["ages"].values()) == sql_total)
        check("occupation counts match database",
              sum(count for _, count in stats["occupations"]) == sql_total)
        check("education counts match database",
              sum(count for _, count in stats["education"]) == sql_total)
        check("average income matches SQL",
              abs(stats["avg_income"] - sql_avg[0]) < 1e-9)
        check("average wealth matches SQL",
              abs(stats["avg_wealth"] - sql_avg[1]) < 1e-9)
        check("average happiness matches SQL",
              abs(stats["avg_happiness"] - sql_avg[2]) < 1e-9)

        check("median income matches database",
              stats["median_income"] == median(incomes),
              f"{stats['median_income']} vs {median(incomes)}")
        check("median wealth matches database",
              stats["median_wealth"] == median(wealth_values),
              f"{stats['median_wealth']} vs {median(wealth_values)}")

        unemployed = occupation_counts.get("unemployed", 0)
        employed = sum(
            count for occupation, count in occupation_counts.items()
            if occupation not in NON_WORKING_OCCUPATIONS
        )
        expected_rate = unemployed / (employed + unemployed) * 100.0
        check("unemployment rate matches database",
              abs(stats["unemployment_rate"] - expected_rate) < 1e-9,
              f"{stats['unemployment_rate']:.2f}%")

        expected_bins = {label: 0 for label, _, _ in INCOME_BINS}
        for income in incomes:
            expected_bins[income_bin(income)] += 1
        check("income distribution matches database",
              stats["income_distribution"] == expected_bins)
        check("income distribution covers everyone",
              sum(stats["income_distribution"].values()) == sql_total)

        report_text = format_report(stats)
        check("report shows new statistics",
              all(label in report_text for label in (
                  "Median monthly income", "Median personal wealth",
                  "Unemployment rate", "Income distribution",
              )))

        # --- persistence and duplicate protection ---------------------------
        initialize_clock()
        check("restart does not duplicate population",
              population_count() == 1000)
        check("ensure_population is a no-op when populated",
              ensure_population(seed=999) is None)
        try:
            generate_population(seed=999)
            duplicate_blocked = False
        except PopulationExistsError:
            duplicate_blocked = True
        check("second generation refused", duplicate_blocked)
        check("population still 1,000 after refusal",
              population_count() == 1000)

        # --- reproducibility ------------------------------------------------
        dbmod.DATABASE_PATH = db_b
        initialize_clock()
        generate_population(seed=12345)
        check("same seed produces the same population",
              rows(db_b) == rows(db_a))

        dbmod.DATABASE_PATH = db_c
        initialize_clock()
        generate_population(seed=54321)
        check("different seed produces a different population",
              rows(db_c) != rows(db_a))

        # --- in-place migration from the old empty table --------------------
        dbmod.DATABASE_PATH = temp_db("old")
        legacy = sqlite3.connect(dbmod.DATABASE_PATH)
        legacy.executescript("""
            CREATE TABLE citizens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                birth_date TEXT NOT NULL,
                party_id INTEGER,
                is_alive INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO citizens (first_name, last_name, birth_date)
            VALUES ('Old', 'Row', '0001-01-01');
        """)
        legacy.close()
        try:
            initialize_database()
            migrated_with_data = True
        except RuntimeError:
            migrated_with_data = False
        check("migration refuses to silently alter a populated old table",
              not migrated_with_data)

        dbmod.DATABASE_PATH.unlink()
        legacy = sqlite3.connect(dbmod.DATABASE_PATH)
        legacy.executescript("""
            CREATE TABLE citizens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                birth_date TEXT NOT NULL,
                party_id INTEGER,
                is_alive INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)
        legacy.close()
        initialize_database()
        with connection() as db:
            columns = {row["name"] for row in db.execute(
                "PRAGMA table_info(citizens)")}
            check("empty old citizens table is upgraded in place",
                  {"gender", "occupation", "education", "monthly_income",
                   "wealth", "happiness"} <= columns)

    finally:
        dbmod.DATABASE_PATH = original_path
        for path in (db_a, db_b, db_c):
            if path.exists():
                try:
                    path.unlink()
                except PermissionError:
                    pass
        old = Path(tempfile.gettempdir()) / "mccntry-test-old.db"
        if old.exists():
            try:
                old.unlink()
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
