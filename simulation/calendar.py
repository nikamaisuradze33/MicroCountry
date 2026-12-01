"""Proleptic Gregorian date helpers for the Microcountry simulation.

The simulation starts in year 1, so citizens can be born in year 0 or in
negative years. Python's datetime cannot represent those years, so birth
dates are stored as ISO 8601 text with signed expanded years and all age
math is done here on day numbers.
"""

import re

_DATE_PATTERN = re.compile(
    r"^(?P<year>[+-]?\d{4,6})-(?P<month>\d{2})-(?P<day>\d{2})$"
)


def format_date(year, month, day):
    """Format a calendar date as ISO 8601 text with signed expanded years."""
    if year < 0:
        return f"-{abs(year):04d}-{month:02d}-{day:02d}"
    if year > 9999:
        return f"+{year:06d}-{month:02d}-{day:02d}"
    return f"{year:04d}-{month:02d}-{day:02d}"


def parse_date(text):
    """Parse a date produced by format_date() into (year, month, day)."""
    match = _DATE_PATTERN.match(text)
    if match is None:
        raise ValueError(f"Invalid Microcountry date: {text!r}")

    return (
        int(match.group("year")),
        int(match.group("month")),
        int(match.group("day")),
    )


def days_from_civil(year, month, day):
    """Days since 1970-01-01 in the proleptic Gregorian calendar."""
    year -= month <= 2
    era = year // 400
    yoe = year - era * 400
    doy = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def civil_from_days(z):
    """Inverse of days_from_civil()."""
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    year = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day = doy - (153 * mp + 2) // 5 + 1
    month = mp + (3 if mp < 10 else -9)
    year += month <= 2
    return year, month, day


def age_on(birth_date, reference_date):
    """Completed years between birth_date text and a reference datetime/date."""
    birth_year, birth_month, birth_day = parse_date(birth_date)

    reference_year = reference_date.year
    reference_month = reference_date.month
    reference_day = reference_date.day

    age = reference_year - birth_year
    if (reference_month, reference_day) < (birth_month, birth_day):
        age -= 1

    return age
