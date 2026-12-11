"""Shared helpers for the four register-cleaning scripts.

Nothing here reads the internet or changes anything in raw/. Only the Python standard library
is used, so the scripts run the same way on any machine with Python 3.9 or newer.
"""

import csv
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent   # the project folder
RAW = ROOT / "raw"                               # downloads, never edited
CLEAN = ROOT / "clean"                           # what these scripts write

# The 50 states and the District of Columbia. Territories (Puerto Rico, Guam, ...) are left out.
STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
assert len(STATES) == 51


def check_hash(path, expected):
    """Stop if the raw file is not the exact copy recorded in notebook entry 000.

    SHA-256 is a fingerprint of a file's bytes: if even one byte differs, the fingerprint differs.
    """
    got = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if got != expected:
        raise SystemExit(f"{path}: SHA-256 is {got}, but notebook entry 000 records {expected}. Stopping.")


def norm(s):
    """A comparison key for a name: lower case, punctuation turned into spaces, single spaces.

    Used only to decide whether two names are "the same name". It is never written to the output.
    Example: norm("St. Mary's  High School") == "st mary s high school".
    """
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(s).lower()).split())


def squeeze(s):
    """Trim the ends of a string and collapse runs of spaces or tabs into one space."""
    return " ".join(str(s).split())


def finish(domain, header, rows, steps):
    """Write clean/<domain>.csv and clean/<domain>_steps.txt, and print the steps.

    `steps` is a list of (description, count) pairs, one per filter, in the order applied, so the
    path from the raw file to the final list can be read line by line.
    """
    CLEAN.mkdir(exist_ok=True)
    with open(CLEAN / f"{domain}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    lines = [f"{count:>9,}  {text}" for text, count in steps]
    (CLEAN / f"{domain}_steps.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote clean/{domain}.csv ({len(rows):,} rows) and clean/{domain}_steps.txt")
