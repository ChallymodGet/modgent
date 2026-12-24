"""Matching a job's location against the places the user wants to work."""
import pytest

from src.Agent.places import adzuna_countries, location_fits, split_places


@pytest.mark.parametrize("location, places, fits", [
    ("Toronto, Ontario, Canada", ["Canada"], True),
    ("Toronto, ON", ["Canada"], True),              # a province code after a comma
    ("San Francisco, CA", ["Canada"], False),       # CA is California here, not Canada
    ("San Francisco, CA", ["United States"], True),
    ("Austin, TX", ["USA"], True),                  # any name for the country works
    ("London", ["UK"], True),
    ("Berlin", ["Germany"], True),
    ("Toronto, ON", ["Toronto"], True),             # a city matches by name
    ("Vancouver, BC", ["Toronto"], False),          # ...and doesn't widen to its country
    ("Lagos, Nigeria", ["Canada", "Remote"], False),
    ("Remote", ["Canada", "Remote"], True),
    ("Worldwide", ["Remote"], True),
    ("Anywhere (100% remote)", ["Remote"], True),
    ("Remote - US", ["Canada", "Remote"], False),   # remote, but only in a place not listed
    ("Remote (Europe)", ["Remote"], False),
    ("Remote, Canada", ["Canada"], True),           # remote within a listed country
    ("Remote", ["Canada"], False),                  # remote jobs need "Remote" listed
    ("Not listed", ["UK"], True),                   # unknown locations are kept
    ("Anywhere at all", [], True),                  # no places: everything fits
])
def test_location_fits(location, places, fits):
    assert location_fits(location, places) is fits


def test_split_places():
    assert split_places(" Canada, Remote;UK ,, ") == ["Canada", "Remote", "UK"]


def test_adzuna_countries():
    assert adzuna_countries(["Canada", "Remote", "UK", "Toronto"]) == ["ca", "gb"]
    assert adzuna_countries(["Remote"], fallback="United States") == ["us"]
    assert adzuna_countries(["Nigeria"], fallback="Nigeria") == []  # Adzuna doesn't cover it
