"""Initial citizen population generation for Microcountry v0.1.

Generates a statistically plausible small society and stores it in the
shared SQLite database. This module only creates the starting population;
it does not age, marry, employ or kill anyone.
"""

import json
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from math import log

from database.database import connection, transaction
from simulation.calendar import (
    age_on,
    civil_from_days,
    days_from_civil,
    format_date,
)
from simulation.clock import peek_simulation_date
from simulation.names import random_first_name, random_last_name

POPULATION_SIZE = 1000

# Age bands: (minimum age, maximum age, weight). 0-15 children,
# 16-17 teenagers, 18-64 working age, 65+ retirement age.
AGE_BANDS = (
    (0, 15, 17.0),
    (16, 17, 3.0),
    (18, 24, 10.0),
    (25, 34, 14.0),
    (35, 44, 13.0),
    (45, 54, 13.0),
    (55, 64, 12.0),
    (65, 74, 10.0),
    (75, 84, 6.5),
    (85, 100, 1.5),
)

GENDERS = (("female", 51.0), ("male", 49.0))

RETIREMENT_AGE = 65
RETIREMENT_PROBABILITY = 0.85

EDUCATION_RANK = {
    "none": 0,
    "primary": 1,
    "secondary": 2,
    "vocational": 3,
    "tertiary": 4,
}

EDUCATION_INCOME_FACTOR = {
    "none": 0.80,
    "primary": 0.90,
    "secondary": 1.00,
    "vocational": 1.08,
    "tertiary": 1.25,
}

NON_WORKING_OCCUPATIONS = {
    "child",
    "student",
    "unemployed",
    "homemaker",
    "retired",
}


@dataclass(frozen=True)
class Occupation:
    name: str
    weight: float
    min_education: str
    base_income: int


OCCUPATIONS = (
    Occupation("farmer", 10.0, "none", 1800),
    Occupation("factory worker", 9.0, "none", 2200),
    Occupation("shopkeeper", 8.0, "secondary", 2000),
    Occupation("office clerk", 8.0, "secondary", 2400),
    Occupation("construction worker", 6.0, "none", 2600),
    Occupation("transport worker", 5.0, "none", 2500),
    Occupation("food service worker", 5.0, "none", 1900),
    Occupation("teacher", 5.0, "tertiary", 3200),
    Occupation("nurse", 5.0, "vocational", 3000),
    Occupation("civil servant", 5.0, "secondary", 2900),
    Occupation("engineer", 4.0, "tertiary", 5200),
    Occupation("software developer", 4.0, "tertiary", 4800),
    Occupation("entrepreneur", 4.0, "secondary", 4500),
    Occupation("accountant", 3.0, "tertiary", 3800),
    Occupation("homemaker", 3.5, "none", 0),
    Occupation("police officer", 2.0, "secondary", 3000),
    Occupation("doctor", 2.0, "tertiary", 6500),
    Occupation("lawyer", 2.0, "tertiary", 6000),
    Occupation("artist", 2.0, "none", 1800),
    Occupation("soldier", 1.5, "secondary", 2800),
)

OCCUPATION_BASE_INCOME = {job.name: job.base_income for job in OCCUPATIONS}

# Jobs a 16-17 year old may hold.
TEEN_JOBS = {
    "farmer",
    "factory worker",
    "shopkeeper",
    "construction worker",
    "transport worker",
    "food service worker",
    "artist",
}

UNEMPLOYED_WEIGHT = 4.0


class PopulationExistsError(RuntimeError):
    """Raised when generation is attempted with citizens already present."""


def population_count():
    with connection() as db:
        return db.execute("SELECT COUNT(*) FROM citizens").fetchone()[0]


def _pick(rng, entries):
    values = [value for value, _ in entries]
    weights = [weight for _, weight in entries]
    return rng.choices(values, weights=weights, k=1)[0]


def _random_birth_date(rng, simulation_date):
    """Return (birth_date_text, age) for an age drawn from AGE_BANDS."""
    band = rng.choices(AGE_BANDS, weights=[w for _, _, w in AGE_BANDS], k=1)[0]
    min_age, max_age = band[0], band[1]

    simulation_day = days_from_civil(
        simulation_date.year, simulation_date.month, simulation_date.day
    )

    for _ in range(100):
        target_age = rng.randint(min_age, max_age)
        days_before = int(target_age * 365.2425) + rng.randrange(0, 365)

        year, month, day = civil_from_days(simulation_day - days_before)
        birth_date = format_date(year, month, day)
        age = age_on(birth_date, simulation_date)

        if min_age <= age <= max_age:
            return birth_date, age

    # Extremely unlikely fallback: a date exactly at the band minimum.
    birth_date = format_date(*civil_from_days(
        simulation_day - int(min_age * 365.2425) - 1
    ))
    return birth_date, age_on(birth_date, simulation_date)


def _education_for_age(rng, age):
    if age < 6:
        return "none"
    if age < 16:
        return "primary"
    if age < 18:
        return "secondary"

    if age < 25:
        entries = (
            ("none", 2.0), ("primary", 8.0), ("secondary", 40.0),
            ("vocational", 25.0), ("tertiary", 25.0),
        )
    elif age < 45:
        entries = (
            ("none", 3.0), ("primary", 10.0), ("secondary", 32.0),
            ("vocational", 20.0), ("tertiary", 35.0),
        )
    elif age < 65:
        entries = (
            ("none", 8.0), ("primary", 20.0), ("secondary", 34.0),
            ("vocational", 20.0), ("tertiary", 18.0),
        )
    else:
        entries = (
            ("none", 15.0), ("primary", 32.0), ("secondary", 33.0),
            ("vocational", 12.0), ("tertiary", 8.0),
        )

    return _pick(rng, entries)


def _choose_worker(rng, age, education):
    eligible = [
        job for job in OCCUPATIONS
        if EDUCATION_RANK[job.min_education] <= EDUCATION_RANK[education]
    ]

    if age < 18:
        eligible = [job for job in eligible if job.name in TEEN_JOBS]

    if not eligible:
        return "unemployed"

    choice = rng.choices(
        eligible + [None],
        weights=[job.weight for job in eligible] + [UNEMPLOYED_WEIGHT],
        k=1,
    )[0]

    return choice.name if choice is not None else "unemployed"


def _occupation_for_age(rng, age, education):
    if age < 16:
        return "child"

    if age < 18:
        if rng.random() < 0.85:
            return "student"
        return _choose_worker(rng, age, education)

    if age < 25:
        if education in ("secondary", "vocational", "tertiary"):
            if rng.random() < 0.45:
                return "student"
        elif rng.random() < 0.10:
            return "student"

    if age >= RETIREMENT_AGE and rng.random() < RETIREMENT_PROBABILITY:
        return "retired"

    return _choose_worker(rng, age, education)


def _pension(rng):
    value = rng.lognormvariate(log(800.0), 0.25)
    value = min(2500.0, max(400.0, value))
    return int(round(value / 10.0)) * 10


def _monthly_income(rng, occupation, education, age):
    if occupation == "retired":
        return _pension(rng)

    if occupation in NON_WORKING_OCCUPATIONS:
        return 0

    base = OCCUPATION_BASE_INCOME[occupation]

    if age < 25:
        age_factor = 0.65
    elif age < 35:
        age_factor = 0.95
    elif age < 50:
        age_factor = 1.15
    elif age < RETIREMENT_AGE:
        age_factor = 1.10
    else:
        age_factor = 0.55  # working beyond retirement age

    sigma = 0.45 if occupation == "entrepreneur" else 0.18
    value = (
        base
        * EDUCATION_INCOME_FACTOR[education]
        * age_factor
        * rng.lognormvariate(0.0, sigma)
    )

    return max(0, int(round(value / 10.0)) * 10)


def _wealth(rng, age, occupation, income):
    if age < 18:
        return 0

    savings_base = income if income > 0 else 500

    if age < 25:
        multiplier = 2
    elif age < 35:
        multiplier = 8
    elif age < 50:
        multiplier = 18
    elif age < RETIREMENT_AGE:
        multiplier = 25
    else:
        multiplier = 22

    median = max(savings_base, 400) * multiplier
    value = rng.lognormvariate(log(median), 0.9)

    # A small wealthy elite, as in most real societies.
    if rng.random() < 0.02:
        value *= rng.uniform(5.0, 20.0)

    return int(round(value / 100.0)) * 100


def _happiness(rng, occupation, income):
    value = rng.gauss(63.0, 13.0)

    if occupation == "unemployed":
        value -= 9.0
    elif occupation == "retired":
        value += 3.0
    elif occupation == "child":
        value += 6.0
    elif occupation == "student":
        value += 3.0
    elif occupation == "homemaker":
        value += 1.0

    value += min(8.0, income / 1500.0)

    return max(0, min(100, int(round(value))))


def _make_citizen(rng, simulation_date):
    gender = _pick(rng, GENDERS)
    birth_date, age = _random_birth_date(rng, simulation_date)
    education = _education_for_age(rng, age)
    occupation = _occupation_for_age(rng, age, education)
    income = _monthly_income(rng, occupation, education, age)
    wealth = _wealth(rng, age, occupation, income)
    happiness = _happiness(rng, occupation, income)

    return (
        random_first_name(rng, gender),
        random_last_name(rng),
        birth_date,
        gender,
        occupation,
        education,
        income,
        wealth,
        happiness,
        None,  # party_id: no parties exist yet
        1,     # is_alive
    )


CITIZEN_INSERT_SQL = """
    INSERT INTO citizens (
        first_name, last_name, birth_date, gender, occupation,
        education, monthly_income, wealth, happiness, party_id,
        is_alive
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def build_population(seed=None, count=POPULATION_SIZE, simulation_date=None):
    """Build citizen rows without touching the database.

    Returns (rows, seed). Shared by initial generation and full
    civilization regeneration so both produce identical records.
    """
    if count <= 0:
        raise ValueError("Population size must be positive")

    if simulation_date is None:
        simulation_date = peek_simulation_date()

    if seed is None:
        seed = random.SystemRandom().randrange(1, 2**31)
    else:
        seed = int(seed)

    rng = random.Random(seed)
    rows = [_make_citizen(rng, simulation_date) for _ in range(count)]

    return rows, seed


def insert_population_rows(db, rows):
    db.executemany(CITIZEN_INSERT_SQL, rows)


def generate_population(seed=None, count=POPULATION_SIZE):
    """Generate and store a new population. Refuses if citizens exist.

    Returns {"count": ..., "seed": ...}. The seed is recorded in the events
    table so the exact population can be reproduced.
    """
    simulation_date = peek_simulation_date()
    rows, seed = build_population(seed, count, simulation_date)

    real_timestamp = datetime.now(timezone.utc).isoformat()
    description = f"Generated initial population of {count} citizens"
    data_json = json.dumps(
        {"seed": seed, "count": count, "version": "0.1"},
        ensure_ascii=False,
    )

    with transaction() as db:
        existing = db.execute("SELECT COUNT(*) FROM citizens").fetchone()[0]
        if existing:
            raise PopulationExistsError(
                f"Population already exists ({existing} citizens); "
                "refusing to generate another one."
            )

        insert_population_rows(db, rows)

        db.execute("""
            INSERT INTO events (
                event_type, description, simulation_date,
                real_timestamp, data_json
            ) VALUES (?, ?, ?, ?, ?)
        """, (
            "population_generated",
            description,
            simulation_date.isoformat(),
            real_timestamp,
            data_json,
        ))

    return {"count": count, "seed": seed}


def ensure_population(seed=None):
    """Generate the initial population only if the database has none."""
    if population_count() == 0:
        return generate_population(seed=seed)
    return None
