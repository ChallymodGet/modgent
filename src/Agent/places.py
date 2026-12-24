"""
Where a job is, compared with where the user wants to work.

The user lists places, e.g. "Canada, Remote". A job fits when its location
names one of them, under any common spelling ("UK" for "United Kingdom",
"Toronto, ON" for Canada). "Remote" lets in remote jobs open to anyone;
a remote job limited to a region fits only if that region is listed too.
Jobs whose location isn't given are kept, so nothing is lost to a missing field.
"""
import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

from src.Agent.job_scorer import contains_term


@dataclass(frozen=True)
class Country:
    name: str
    # Other names for the whole country: listing one of these means the whole country.
    synonyms: Tuple[str, ...] = ()
    # Parts of it (states, provinces, nations, big cities): a job there is in the country.
    regions: Tuple[str, ...] = ()
    # Region codes as they appear after a comma, e.g. "Austin, TX". Matched in upper case only.
    codes: Tuple[str, ...] = ()
    # The country's code on Adzuna, if Adzuna covers it.
    adzuna: str = ""


_US_STATES = (
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida",
    "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine",
    "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska",
    "Nevada", "New Hampshire", "New Jersey", "New Mexico", "North Carolina", "North Dakota", "Ohio", "Oklahoma",
    "Oregon", "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah",
    "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming", "District of Columbia",
)
_US_CODES = (
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA",
    "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC",
)

COUNTRIES: Tuple[Country, ...] = (
    Country("United States", ("USA", "US", "U.S.", "U.S.A.", "United States of America"),
            ("New York City", *_US_STATES), _US_CODES, "us"),
    Country("United Kingdom", ("UK", "U.K.", "Great Britain", "Britain", "GB"),
            ("England", "Scotland", "Wales", "Northern Ireland", "London", "Manchester", "Edinburgh", "Glasgow"),
            (), "gb"),
    Country("Canada", (), ("Ontario", "Quebec", "British Columbia", "Alberta", "Manitoba", "Saskatchewan",
                           "Nova Scotia", "New Brunswick", "Newfoundland", "Prince Edward Island", "Toronto",
                           "Montreal", "Vancouver", "Calgary", "Ottawa"),
            ("ON", "QC", "BC", "AB", "MB", "SK", "NS", "NB", "NL", "PE"), "ca"),
    Country("Australia", (), ("Sydney", "Melbourne", "Brisbane", "Perth", "New South Wales", "Queensland"),
            ("NSW", "VIC", "QLD"), "au"),
    Country("Germany", ("Deutschland",), ("Berlin", "Munich", "München", "Hamburg", "Frankfurt"), (), "de"),
    Country("France", (), ("Paris",), (), "fr"),
    Country("Netherlands", ("The Netherlands", "Holland"), ("Amsterdam", "Rotterdam"), (), "nl"),
    Country("Ireland", (), ("Dublin",)),
    Country("Spain", ("España",), ("Madrid", "Barcelona"), (), "es"),
    Country("Italy", ("Italia",), ("Milan", "Rome"), (), "it"),
    Country("India", (), ("Bangalore", "Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"), (), "in"),
    Country("Nigeria", (), ("Lagos", "Abuja")),
    Country("South Africa", (), ("Cape Town", "Johannesburg"), (), "za"),
    Country("Singapore", adzuna="sg"),
    Country("New Zealand", (), ("Auckland", "Wellington"), (), "nz"),
    Country("Poland", (), ("Warsaw", "Kraków", "Krakow"), (), "pl"),
    Country("Brazil", ("Brasil",), ("São Paulo", "Sao Paulo"), (), "br"),
    Country("Mexico", ("México",), ("Mexico City",), (), "mx"),
    Country("Switzerland", (), ("Zurich", "Zürich", "Geneva"), (), "ch"),
    Country("Austria", (), ("Vienna", "Wien"), (), "at"),
    Country("Belgium", (), ("Brussels",), (), "be"),
)

REMOTE = "remote"
_REMOTE_WORDS = ("remote", "anywhere", "worldwide", "global", "work from home", "wfh", "distributed", "fully remote")
_UNKNOWN = ("", "not listed", "not specified", "unknown")


def split_places(text: str) -> List[str]:
    """ "Canada, Remote" -> ["Canada", "Remote"]. Semicolons work too."""
    return [part.strip() for part in re.split(r"[,;]", text or "") if part.strip()]


def country_of(place: str) -> Optional[Country]:
    """The country a place names in full ("Canada", "UK"), else None. A city or state is not a country."""
    wanted = place.strip().lower()
    for country in COUNTRIES:
        if wanted in (name.lower() for name in (country.name, *country.synonyms)):
            return country
    return None


def _names(place: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """(words to look for, region codes) for a place the user listed."""
    country = country_of(place)
    if country:
        return (country.name, *country.synonyms, *country.regions), country.codes
    return (place,), ()


def _names_place(location: str, place: str) -> bool:
    words, codes = _names(place)
    if any(contains_term(location, word) for word in words):
        return True
    # A region code right after a separator: "Austin, TX", "Toronto (ON)".
    return any(re.search(rf"[,(/\-]\s*{code}\b", location) for code in codes)


def _is_remote(location: str) -> bool:
    return any(contains_term(location, word) for word in _REMOTE_WORDS)


def _remote_anywhere(location: str) -> bool:
    """A remote job with no region attached: "Remote", "Worldwide", "Anywhere (100% remote)"."""
    rest = location.lower()
    for word in (*_REMOTE_WORDS, "100%", "only", "first", "friendly", "team", "position"):
        rest = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", " ", rest)
    return not re.sub(r"[\W_]+", "", rest)


def location_fits(location: str, places: Iterable[str]) -> bool:
    """True when the job's location is one of the user's places, or no places are set."""
    places = [p for p in places if p.strip()]
    location = (location or "").strip()
    if not places or location.lower() in _UNKNOWN:
        return True
    if any(_names_place(location, place) for place in places if place.strip().lower() != REMOTE):
        return True
    wants_remote = any(place.strip().lower() == REMOTE for place in places)
    return wants_remote and _is_remote(location) and _remote_anywhere(location)


def adzuna_countries(places: Iterable[str], fallback: str = "") -> List[str]:
    """Adzuna's country codes for the user's places; the fallback country when none of them is covered."""
    codes: Dict[str, None] = {}
    for place in places:
        country = country_of(place)
        if country and country.adzuna:
            codes[country.adzuna] = None
    if not codes:
        country = country_of(fallback) if fallback else None
        if country and country.adzuna:
            codes[country.adzuna] = None
    return list(codes)
