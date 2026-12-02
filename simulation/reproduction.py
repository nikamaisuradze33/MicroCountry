"""Probability-based citizen reproduction for Microcountry.

Reproduction is processed once per simulated month by the engine. A birth
requires one living fertile male and one living fertile female; the mother's
fertility depends on her life stage. Birth records and unique constraints
prevent duplicate births for the same mother in the same simulated month.
"""

from datetime import datetime

from simulation import config
from simulation.calendar import age_on, format_date
from simulation.citizens import GENDERS
from simulation.lifecycle import (
    annual_to_monthly,
    life_stage_for_age,
)
from simulation.names import random_first_name, random_last_name


def fertility_annual(age):
    """Annual probability of a birth for a citizen of this age."""
    if age < 0:
        return 0.0

    stage = life_stage_for_age(age)
    return config.FERTILITY_ANNUAL.get(stage, 0.0)


def is_fertile(age):
    return fertility_annual(age) > 0.0


def _last_birth_dates(db):
    rows = db.execute("""
        SELECT mother_id, MAX(simulation_date) AS last_birth
        FROM births
        WHERE mother_id IS NOT NULL
        GROUP BY mother_id
    """).fetchall()

    return {
        row["mother_id"]: datetime.fromisoformat(row["last_birth"])
        for row in rows
    }


def _spacing_allows(last_birth, when):
    if last_birth is None:
        return True

    return (when - last_birth).days >= config.BIRTH_SPACING_DAYS


def _newborn_gender(rng):
    return rng.choices(
        [gender for gender, _ in GENDERS],
        weights=[weight for _, weight in GENDERS],
        k=1,
    )[0]


def _insert_newborn(db, when, mother, father, rng):
    gender = _newborn_gender(rng)
    first_name = random_first_name(rng, gender)
    last_name = random_last_name(rng)
    happiness = max(0, min(100, int(round(rng.gauss(65.0, 8.0)))))

    cursor = db.execute("""
        INSERT INTO citizens (
            first_name, last_name, birth_date, gender, occupation,
            education, monthly_income, wealth, happiness, party_id,
            is_alive, mother_id, father_id
        ) VALUES (?, ?, ?, ?, 'child', 'none', 0, 0, ?, NULL, 1, ?, ?)
    """, (
        first_name,
        last_name,
        format_date(when.year, when.month, when.day),
        gender,
        happiness,
        mother["id"],
        father["id"],
    ))

    child_id = cursor.lastrowid

    db.execute("""
        INSERT INTO births (
            child_id, mother_id, father_id, simulation_date
        ) VALUES (?, ?, ?, ?)
    """, (
        child_id,
        mother["id"],
        father["id"],
        when.isoformat(),
    ))

    return child_id


def process_month(db, when, rng):
    """Apply one month of reproduction at the given simulation date.

    Returns the number of births. The caller owns the transaction, and the
    population capacity is checked against living citizens only.
    """
    living = db.execute("""
        SELECT id, gender, birth_date
        FROM citizens
        WHERE is_alive = 1
    """).fetchall()

    living_count = len(living)
    if living_count >= config.POPULATION_CAPACITY:
        return 0

    mothers = []
    fathers = []

    for citizen in living:
        age = max(0, age_on(citizen["birth_date"], when))
        rate = fertility_annual(age)
        if rate <= 0.0:
            continue

        if citizen["gender"] == "female":
            mothers.append((citizen, rate))
        elif citizen["gender"] == "male":
            fathers.append(citizen)

    if not mothers or not fathers:
        return 0

    last_births = _last_birth_dates(db)
    births = 0

    for mother, annual_rate in mothers:
        if living_count >= config.POPULATION_CAPACITY:
            break

        if not _spacing_allows(last_births.get(mother["id"]), when):
            continue

        if rng.random() >= annual_to_monthly(annual_rate):
            continue

        father = rng.choice(fathers)
        _insert_newborn(db, when, mother, father, rng)

        living_count += 1
        births += 1
        last_births[mother["id"]] = when

    return births
