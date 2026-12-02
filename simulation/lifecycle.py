"""Life stages derived from a citizen's birth date and the simulation clock.

Age and life stage are never stored. They are computed on demand from the
permanent birth_date and the current simulation date, so they always match
the clock and survive restarts without a migration.
"""

from database.database import connection
from simulation.calendar import age_on
from simulation.clock import peek_simulation_date

# (key, label, minimum age, maximum age)
LIFE_STAGES = (
    ("child", "Child", 0, 12),
    ("teen", "Teen", 13, 17),
    ("adult", "Adult", 18, 39),
    ("middle_aged", "Middle-aged", 40, 59),
    ("senior", "Senior", 60, 74),
    ("old", "Old", 75, 200),
)

LIFE_STAGE_ORDER = tuple(key for key, _, _, _ in LIFE_STAGES)

LIFE_STAGE_LABELS = {
    key: label for key, label, _, _ in LIFE_STAGES
}


def life_stage_for_age(age):
    """Return the life-stage key for a completed age in years."""
    if age < 0:
        raise ValueError("Age cannot be negative")

    for key, _, minimum, maximum in LIFE_STAGES:
        if minimum <= age <= maximum:
            return key

    return "old"


def citizen_age(birth_date, simulation_date=None):
    """Current age of a citizen on the simulation date."""
    if simulation_date is None:
        simulation_date = peek_simulation_date()

    return age_on(birth_date, simulation_date)


def citizen_life_stage(birth_date, simulation_date=None):
    """Current life stage of a citizen on the simulation date."""
    return life_stage_for_age(
        citizen_age(birth_date, simulation_date)
    )


def life_stage_distribution(simulation_date=None, alive_only=True):
    """Count living citizens per life stage, straight from the database."""
    if simulation_date is None:
        simulation_date = peek_simulation_date()

    query = "SELECT birth_date FROM citizens"
    if alive_only:
        query += " WHERE is_alive = 1"

    with connection() as db:
        birth_dates = [row["birth_date"] for row in db.execute(query)]

    counts = {key: 0 for key in LIFE_STAGE_ORDER}
    for birth_date in birth_dates:
        age = age_on(birth_date, simulation_date)
        counts[life_stage_for_age(age)] += 1

    return counts


def annual_to_monthly(annual_rate):
    """Convert an annual probability into the equivalent monthly one."""
    if annual_rate <= 0.0:
        return 0.0
    if annual_rate >= 1.0:
        return 1.0

    return 1.0 - (1.0 - annual_rate) ** (1.0 / 12.0)
