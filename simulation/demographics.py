"""Demographic report for Microcountry, computed from database records."""

from datetime import datetime

from database.database import connection
from simulation import config
from simulation.calendar import age_on, days_from_civil
from simulation.citizens import NON_WORKING_OCCUPATIONS
from simulation.clock import peek_simulation_date
from simulation.engine import (
    LIFE_STAGE_LABELS,
    LIFE_STAGE_ORDER,
    life_stage_for_age,
)

AGE_REPORT_BANDS = (
    ("0-15", 0, 15),
    ("16-17", 16, 17),
    ("18-24", 18, 24),
    ("25-34", 25, 34),
    ("35-44", 35, 44),
    ("45-54", 45, 54),
    ("55-64", 55, 64),
    ("65-74", 65, 74),
    ("75-84", 75, 84),
    ("85+", 85, 200),
)

EDUCATION_ORDER = ("none", "primary", "secondary", "vocational", "tertiary")

# Monthly income bands: (label, minimum, maximum). None = no upper bound.
INCOME_BINS = (
    ("0", 0, 0),
    ("1-999", 1, 999),
    ("1,000-1,999", 1000, 1999),
    ("2,000-2,999", 2000, 2999),
    ("3,000-3,999", 3000, 3999),
    ("4,000-4,999", 4000, 4999),
    ("5,000+", 5000, None),
)


def _median(values):
    if not values:
        return None

    ordered = sorted(values)
    middle = len(ordered) // 2

    if len(ordered) % 2:
        return float(ordered[middle])

    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _income_bin(income):
    for label, minimum, maximum in INCOME_BINS:
        if maximum is None:
            if income >= minimum:
                return label
        elif minimum <= income <= maximum:
            return label

    return INCOME_BINS[-1][0]


def collect_statistics():
    """Read all report values from SQLite; nothing comes from the generator."""
    simulation_date = peek_simulation_date()

    with connection() as db:
        total = db.execute(
            "SELECT COUNT(*) FROM citizens WHERE is_alive = 1"
        ).fetchone()[0]

        gender_rows = db.execute("""
            SELECT gender, COUNT(*) AS count
            FROM citizens
            WHERE is_alive = 1
            GROUP BY gender
            ORDER BY count DESC
        """).fetchall()

        occupation_rows = db.execute("""
            SELECT occupation, COUNT(*) AS count
            FROM citizens
            WHERE is_alive = 1
            GROUP BY occupation
            ORDER BY count DESC, occupation
        """).fetchall()

        education_rows = db.execute("""
            SELECT education, COUNT(*) AS count
            FROM citizens
            WHERE is_alive = 1
            GROUP BY education
        """).fetchall()

        averages = db.execute("""
            SELECT
                AVG(monthly_income) AS avg_income,
                AVG(wealth) AS avg_wealth,
                AVG(happiness) AS avg_happiness
            FROM citizens
            WHERE is_alive = 1
        """).fetchone()

        citizens = db.execute("""
            SELECT birth_date, monthly_income, wealth
            FROM citizens
            WHERE is_alive = 1
        """).fetchall()

        historical_total = db.execute(
            "SELECT COUNT(*) FROM citizens"
        ).fetchone()[0]

        death_rows = db.execute("""
            SELECT death_date
            FROM citizens
            WHERE is_alive = 0 AND death_date IS NOT NULL
        """).fetchall()

        birth_rows = db.execute(
            "SELECT simulation_date FROM births"
        ).fetchall()

    deaths_total = historical_total - total
    births_total = len(birth_rows)

    period_start_day = (
        days_from_civil(
            simulation_date.year,
            simulation_date.month,
            simulation_date.day,
        )
        - config.RATE_WINDOW_DAYS
    )

    def in_window(value):
        if value is None:
            return False
        moment = datetime.fromisoformat(value)
        return days_from_civil(
            moment.year, moment.month, moment.day
        ) > period_start_day

    recent_births = sum(
        1 for row in birth_rows if in_window(row["simulation_date"])
    )
    recent_deaths = sum(
        1 for row in death_rows if in_window(row["death_date"])
    )

    annual_factor = 365.0 / config.RATE_WINDOW_DAYS
    birth_rate = (
        recent_births / total * 1000.0 * annual_factor if total else 0.0
    )
    death_rate = (
        recent_deaths / total * 1000.0 * annual_factor if total else 0.0
    )

    capacity = config.POPULATION_CAPACITY
    remaining_capacity = max(0, capacity - total)
    incomes = [row["monthly_income"] for row in citizens]
    wealth_values = [row["wealth"] for row in citizens]

    age_counts = {label: 0 for label, _, _ in AGE_REPORT_BANDS}
    life_stage_counts = {key: 0 for key in LIFE_STAGE_ORDER}
    for row in citizens:
        age = age_on(row["birth_date"], simulation_date)
        life_stage_counts[life_stage_for_age(age)] += 1
        for label, minimum, maximum in AGE_REPORT_BANDS:
            if minimum <= age <= maximum:
                age_counts[label] += 1
                break

    education_counts = {level: 0 for level in EDUCATION_ORDER}
    for row in education_rows:
        education_counts[row["education"]] = row["count"]

    income_counts = {label: 0 for label, _, _ in INCOME_BINS}
    for income in incomes:
        income_counts[_income_bin(income)] += 1

    occupation_counts = {
        row["occupation"]: row["count"] for row in occupation_rows
    }
    unemployed = occupation_counts.get("unemployed", 0)
    employed = sum(
        count
        for occupation, count in occupation_counts.items()
        if occupation not in NON_WORKING_OCCUPATIONS
    )
    labor_force = employed + unemployed
    unemployment_rate = (
        unemployed / labor_force * 100.0 if labor_force else 0.0
    )

    return {
        "simulation_date": simulation_date,
        "total": total,
        "historical_total": historical_total,
        "births": births_total,
        "deaths": deaths_total,
        "recent_births": recent_births,
        "recent_deaths": recent_deaths,
        "birth_rate": birth_rate,
        "death_rate": death_rate,
        "capacity": capacity,
        "remaining_capacity": remaining_capacity,
        "genders": [(row["gender"], row["count"]) for row in gender_rows],
        "ages": age_counts,
        "life_stages": [
            (LIFE_STAGE_LABELS[key], life_stage_counts[key])
            for key in LIFE_STAGE_ORDER
        ],
        "occupations": [
            (row["occupation"], row["count"]) for row in occupation_rows
        ],
        "education": [
            (level, education_counts[level]) for level in EDUCATION_ORDER
        ],
        "income_distribution": income_counts,
        "avg_income": averages["avg_income"],
        "median_income": _median(incomes),
        "avg_wealth": averages["avg_wealth"],
        "median_wealth": _median(wealth_values),
        "avg_happiness": averages["avg_happiness"],
        "unemployment_rate": unemployment_rate,
    }


def _percent(count, total):
    return f"{(count / total * 100):5.1f}%" if total else "  0.0%"


def format_report(stats):
    total = stats["total"]

    lines = [
        "================================",
        "       POPULATION STATISTICS",
        "================================",
        f"Simulation date: {stats['simulation_date'].strftime('%d %B %Y')}",
        f"Living population: {total:,}",
        f"Total citizens (historical): {stats['historical_total']:,}",
        f"Births recorded: {stats['births']:,}",
        f"Deaths recorded: {stats['deaths']:,}",
        (
            f"Births (last {config.RATE_WINDOW_DAYS} days): "
            f"{stats['recent_births']:,}"
        ),
        (
            f"Birth rate: {stats['birth_rate']:.1f} per 1,000 living/year "
            f"(last {config.RATE_WINDOW_DAYS} days)"
        ),
        (
            f"Deaths (last {config.RATE_WINDOW_DAYS} days): "
            f"{stats['recent_deaths']:,}"
        ),
        (
            f"Death rate: {stats['death_rate']:.1f} per 1,000 living/year "
            f"(last {config.RATE_WINDOW_DAYS} days)"
        ),
        f"Population capacity: {stats['capacity']:,}",
        f"Remaining capacity: {stats['remaining_capacity']:,}",
        "",
        "Gender",
    ]
    for gender, count in stats["genders"]:
        lines.append(f"  {gender:<8} {count:>6,}  {_percent(count, total)}")

    lines += ["", "Age distribution"]
    for label, _, _ in AGE_REPORT_BANDS:
        count = stats["ages"][label]
        lines.append(f"  {label:<8} {count:>6,}  {_percent(count, total)}")

    lines += ["", "Life stage distribution"]
    for label, count in stats["life_stages"]:
        lines.append(f"  {label:<12} {count:>6,}  {_percent(count, total)}")

    lines += ["", "Occupation distribution"]
    for occupation, count in stats["occupations"]:
        lines.append(f"  {occupation:<22} {count:>6,}  {_percent(count, total)}")

    lines += ["", "Education distribution (highest level)"]
    for education, count in stats["education"]:
        lines.append(f"  {education:<12} {count:>6,}  {_percent(count, total)}")

    lines += ["", "Income distribution (monthly)"]
    for label, _, _ in INCOME_BINS:
        count = stats["income_distribution"][label]
        lines.append(f"  {label:<14} {count:>6,}  {_percent(count, total)}")

    lines += [""]
    if total:
        lines.append(f"Average monthly income:  {stats['avg_income']:,.0f}")
        lines.append(f"Median monthly income:   {stats['median_income']:,.0f}")
        lines.append(f"Average personal wealth: {stats['avg_wealth']:,.0f}")
        lines.append(f"Median personal wealth:  {stats['median_wealth']:,.0f}")
        lines.append(f"Average happiness:       {stats['avg_happiness']:.1f}")
        lines.append(
            f"Unemployment rate:       "
            f"{stats['unemployment_rate']:.1f}% of labor force"
        )
    else:
        lines.append("No citizens in the database yet.")

    return "\n".join(lines)


def print_report():
    print(format_report(collect_statistics()))
