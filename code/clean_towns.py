"""Build the list of US towns from the Census Gazetteer places file.

Input:  raw/towns/2024_Gaz_place_national.zip
        (Census Bureau 2024 Gazetteer, "places": cities, towns, villages and census-designated
        places, one row per place)
Output: clean/towns.csv        one row per distinct "Town, State" string
        clean/towns_steps.txt  how many were left after each step

Run from the project folder:
    python3 -I code/clean_towns.py

Steps, in order.
  1. Keep places in the 50 states and DC (Puerto Rico is in the file and is left out).
  2. Remove the place-type words the Census adds to the end of every name:
     "Fresno city" -> "Fresno", "Abanda CDP" -> "Abanda".
  3. Write each place as "Fresno, California".
  4. Keep each distinct string once. Two places in one state can share a base name (for example a
     city and a census-designated place); they become one row, and n_places records how many.
"""

import csv
import io
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # so "import common" works under -I
from common import RAW, STATES, check_hash, finish

ZIP = RAW / "towns" / "2024_Gaz_place_national.zip"
SHA256 = "cf262fc92b2326f7a8c62a89d156a60eb17d64d6d35f7a62310c43bb08972c06"

# The Census writes NAME as the base name followed by place-type words. Those words are either
# all lower case ("city", "town", "village", "city and borough", "consolidated government"),
# or "CDP" (census-designated place), or "(balance)". Real names start with a capital letter, so
# removing trailing words of these three kinds leaves the base name.
TYPE_WORDS = re.compile(r"(\s+(?:[a-z]+|CDP|\(balance\)))+$")


def main():
    check_hash(ZIP, SHA256)
    with zipfile.ZipFile(ZIP) as z:
        text = z.read(z.namelist()[0]).decode("utf-8")
    reader = csv.reader(io.StringIO(text), delimiter="\t")
    header = [h.strip() for h in next(reader)]      # the last column name is padded with spaces
    rows = [dict(zip(header, (v.strip() for v in line))) for line in reader if line]

    steps = [("rows in the Gazetteer places file", len(rows))]

    keep = [r for r in rows if r["USPS"] in STATES]
    steps.append(("in the 50 states or DC", len(keep)))

    geoids = defaultdict(list)                      # "Town, State" -> Census IDs of its places
    for r in keep:
        base = TYPE_WORDS.sub("", r["NAME"])
        geoids[f"{base}, {STATES[r['USPS']]}"].append(r["GEOID"])
    steps.append(('distinct "Town, State" strings', len(geoids)))
    steps.append(("  of which stand for more than one place",
                  sum(1 for g in geoids.values() if len(g) > 1)))

    out = []
    for string in sorted(geoids):
        town, state_name = string.rsplit(", ", 1)
        ids = sorted(geoids[string])
        out.append((string, town, state_name, len(ids), ";".join(ids)))
    finish("towns", ["name", "town", "state_name", "n_places", "geoids"], out, steps)


if __name__ == "__main__":
    main()
