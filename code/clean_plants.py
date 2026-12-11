"""Build the list of plant species names from the USDA PLANTS checklist.

Input:  raw/plants/plantlst.txt
        (USDA PLANTS complete checklist, Wayback Machine capture of 2025-02-20)
Output: clean/plants.csv        one row per species kept
        clean/plants_steps.txt  how many names were left after each step

Run from the project folder:
    python3 -I code/clean_plants.py

Background. A scientific name is a "binomial": the genus, capitalised, then the species word in
lower case, as in "Abutilon abutiloides". The checklist adds the name of the person who named the
plant ("Abutilon abutiloides (Jacq.) Garcke ex Hochr."); that part is called the author.
Each row is either an accepted name (the column "Synonym Symbol" is empty) or an older, replaced
name, called a synonym, listed under the accepted name it now belongs to.

Steps, in order.
  1. Keep accepted names only (empty "Synonym Symbol").
  2. Drop hybrids (marked with the sign "×" or a lone "x").
  3. Drop rows that are not a species: a genus alone, or a name whose first two words do not
     look like "Genus species".
  4. Drop names below species level (subspecies "ssp.", variety "var.", form "f.").
  5. Keep the first two words (the binomial) and drop the author. Keep each binomial once.
"""

import csv
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # so "import common" works under -I
from common import RAW, check_hash, finish, squeeze

FILE = RAW / "plants" / "plantlst.txt"
SHA256 = "2a08310dfc2fd33dd441e935ed169ab680bcea367e7bb5fb6c11d450d0c0d0bf"

GENUS = re.compile(r"[A-Z][a-z]+")             # one capitalised word
EPITHET = re.compile(r"[a-z][a-z-]*[a-z]")     # the species word: lower case, hyphens allowed
# A rank word followed by a lower-case word, as in "Acer rubrum L. var. drummondii". The check
# "(?!ex\b)" stops an author such as "Hook. f. ex Benth." (f. = "son of") from being read as a form.
BELOW_SPECIES = re.compile(r"\s(ssp|subsp|var|f)\.\s+(?!ex\b)[a-z]")


def classify(full_name):
    """Return (reason_dropped, None) or (None, binomial) for one accepted name."""
    if "×" in full_name or re.search(r"(^|\s)x\s", full_name):
        return "hybrid", None
    words = full_name.split()
    if len(words) < 2 or not GENUS.fullmatch(words[0]) or not EPITHET.fullmatch(words[1]):
        return "not a species", None
    if BELOW_SPECIES.search(full_name):
        return "below species level", None
    return None, f"{words[0]} {words[1]}"


def main():
    check_hash(FILE, SHA256)
    with open(FILE, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    steps = [("rows in the PLANTS checklist", len(rows))]

    accepted = [r for r in rows if r["Synonym Symbol"].strip() == ""]
    steps.append(("accepted names (empty Synonym Symbol)", len(accepted)))

    dropped = Counter()
    species = {}                                # binomial -> the first accepted row that gave it
    for r in accepted:
        reason, binomial = classify(squeeze(r["Scientific Name with Author"]))
        if reason:
            dropped[reason] += 1
        elif binomial not in species:
            species[binomial] = r
    for reason in ("hybrid", "not a species", "below species level"):
        steps.append((f"  dropped: {reason}", dropped[reason]))
    steps.append(("distinct species binomials kept", len(species)))

    out = [(b, r["Symbol"], squeeze(r["Common Name"]), squeeze(r["Family"]))
           for b, r in sorted(species.items())]
    finish("plants", ["name", "usda_symbol", "common_name", "family"], out, steps)


if __name__ == "__main__":
    main()
