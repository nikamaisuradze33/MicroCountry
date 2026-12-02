"""Age-dependent probabilistic mortality for Microcountry.

The engine calls process_month() once per simulated month. Citizens are only
ever moved from is_alive = 1 to is_alive = 0; their rows are kept forever and
death_date records when they died.
"""

from simulation import config
from simulation.calendar import age_on
from simulation.lifecycle import annual_to_monthly


def annual_mortality(age):
    """Annual death probability for a completed age."""
    if age < 0:
        age = 0

    rate = config.MORTALITY_ANNUAL[0][1]
    for minimum_age, candidate in config.MORTALITY_ANNUAL:
        if age >= minimum_age:
            rate = candidate
        else:
            break

    return rate


def process_month(db, when, rng):
    """Apply one month of mortality at the given simulation date.

    Returns the number of citizens who died. The caller owns the
    transaction, so a month either commits completely or not at all.
    """
    citizens = db.execute("""
        SELECT id, birth_date
        FROM citizens
        WHERE is_alive = 1
    """).fetchall()

    monthly_rates = {}
    deaths = []

    for citizen in citizens:
        age = max(0, age_on(citizen["birth_date"], when))
        if age not in monthly_rates:
            monthly_rates[age] = annual_to_monthly(annual_mortality(age))

        if rng.random() < monthly_rates[age]:
            deaths.append(citizen["id"])

    for citizen_id in deaths:
        db.execute("""
            UPDATE citizens
            SET is_alive = 0, death_date = ?
            WHERE id = ? AND is_alive = 1
        """, (when.isoformat(), citizen_id))

    return len(deaths)
