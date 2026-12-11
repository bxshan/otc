"""Build the list of brand-name drugs from the Drugs@FDA data files.

Input:  raw/drugs/drugsatfda.zip  (Drugs@FDA; the files inside are dated 2026-11-16)
        Products.txt      one row per product: application number, drug name, active ingredient
        Applications.txt  one row per application: application number and its type
Output: clean/drugs.csv        one row per brand name kept
        clean/drugs_steps.txt  how many names were left after each step

drugs.csv has three columns. "name" is the brand name used in questions. "fda_name" is every
spelling in Products.txt that gave that name, sorted and joined with " | " ("ADDERALL 10 |
ADDERALL 12.5 | ..."); not ";", because some FDA spellings contain ";" themselves
("PREMPRO (PREMARIN;CYCRIN)"). "nda_numbers" is every NDA application number behind those spellings,
sorted and joined with ";".

Run from the project folder:
    python3 -I code/clean_drugs.py

Background. An NDA ("new drug application") is how a company gets a new drug approved, and the
drug is usually sold under a brand name ("LIPITOR"). An ANDA is the application for a generic
copy, and a BLA is for a biologic such as a vaccine. A drug's active ingredient is its chemical
name ("ATORVASTATIN CALCIUM"); when the drug name equals the active ingredient, the product is
sold under its generic name and has no brand name.

Steps, in order.
  1. Keep products whose application type is NDA.
  2. Make a base name for every product by removing a strength or form from the end of its drug
     name (see base_name() below): "ADDERALL 12.5" -> "ADDERALL", "PAXLOVID (COPACKAGED)" ->
     "PAXLOVID", "DURAGESIC-12" -> "DURAGESIC". The FDA lists many brands only with a strength or form attached ("ADDERALL 10",
     "ADDERALL 15", ...), but people write the brand alone, and the exact-string counts need
     the brand as people write it. A product whose base name is empty is skipped.
  3. Group products by base name, compared with norm() so that spacing and punctuation
     differences do not make two entries.
  4. Drop a base name that equals the active ingredient of any product in Products.txt, of any
     application type, either as written or with its own strength removed by base_name().
     Such a name is a generic name, not a brand ("FENTANYL", and "DEXTROSE 50%" -> "DEXTROSE").
     Removing the strength from the ingredient too catches radioactive drugs named after their
     isotope: "AMMONIA N 13" -> "AMMONIA N" matches the ingredient "AMMONIA N-13" -> "AMMONIA N".
  5. Keep base names of one or two words.
  6. Keep base names made only of letters, spaces, apostrophes and hyphens ("Children's Advil",
     "K-Tab"). This drops names that removing a strength could not clean, such as "E.E.S." or
     "8-MOP". The same kind of rule drops school names with digits or symbols (clean_schools.py).
  7. The FDA writes names in capitals. Write them with a capital first letter ("Lipitor").
"""

import csv
import io
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # so "import common" works under -I
from common import RAW, check_hash, finish, norm, squeeze

ZIP = RAW / "drugs" / "drugsatfda.zip"
SHA256 = "ec95509e1f09a056ae510cbe3d007bb6b08adcbf7fac222e93af6582e0f94032"


def read_table(z, name):
    """Read one tab-separated file from the zip as a list of dictionaries.

    The files are not valid UTF-8 everywhere, so they are read as Latin-1, which accepts any byte.
    QUOTE_NONE tells the reader that a quotation mark inside a field is an ordinary character.
    """
    text = z.read(name).decode("latin-1")
    return list(csv.DictReader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE))


def title_word(word):
    """Capital first letter, the rest lower case; letters after an apostrophe stay lower case.

    "LIPITOR" -> "Lipitor", "CHILDREN'S" -> "Children's", "K-DUR" -> "K-Dur".
    """
    return re.sub(r"[A-Za-z]+('[A-Za-z]+)?",
                  lambda m: m.group(0)[0].upper() + m.group(0)[1:].lower(), word)


# A trailing group in brackets, such as " (COPACKAGED)", " (LIPOSOMAL)" or " (PREMARIN;CYCRIN)".
TRAILING_FORM = re.compile(r" \([^()]*\)$")
# A trailing strength: a last word made only of digits and . , / % -, sometimes in single quotes,
# such as " 10", " 12.5", " 5-25%", " 14/14" or " '250'". Only a whole word after a space
# counts here; a strength joined by a hyphen is handled by TRAILING_JOINED below.
TRAILING_STRENGTH = re.compile(r" (?:'[0-9.,/%-]+'|[0-9.,/%-]+)$")
# A strength joined to the last word by a hyphen, such as "DURAGESIC-12", "ISOVUE-370" or
# "EUTHROID-0.5". The word must start with a letter and have a letter just before the hyphen,
# so "8-MOP" is left as it is. Group 1 is what is kept.
TRAILING_JOINED = re.compile(r"((?:^| )[A-Za-z](?:[^ ]*[A-Za-z])?)-[0-9]+(?:\.[0-9]+)?$")


def base_name(name):
    """The drug name with every trailing strength and form removed.

    The three kinds are removed in turn until none is left at the end, because some names carry
    more than one: "AMINOSYN 10% (PH6)" -> "AMINOSYN 10%" -> "AMINOSYN".
    """
    while True:
        shorter = TRAILING_FORM.sub("", name)
        shorter = TRAILING_STRENGTH.sub("", shorter)
        shorter = TRAILING_JOINED.sub(r"\1", shorter)
        if shorter == name:
            return name
        name = shorter


def main():
    check_hash(ZIP, SHA256)
    with zipfile.ZipFile(ZIP) as z:
        all_products = read_table(z, "Products.txt")
        applications = read_table(z, "Applications.txt")
    steps = [("rows in Products.txt", len(all_products))]

    nda = {a["ApplNo"] for a in applications if a["ApplType"] == "NDA"}
    products = [p for p in all_products if p["ApplNo"] in nda]
    steps.append(("products under an NDA (ANDA and BLA left out)", len(products)))

    steps.append(("distinct drug names as the FDA wrote them",
                  len({norm(p["DrugName"]) for p in products if squeeze(p["DrugName"])})))

    # One entry per distinct base name, compared with norm(). Each entry keeps the base name as
    # first written, and every FDA spelling and application number that led to it, so each name
    # can be traced back to the FDA record.
    bases = {}
    for p in products:
        name = squeeze(p["DrugName"])
        base = base_name(name)
        if base:
            entry = bases.setdefault(norm(base), (base, set(), set()))
            entry[1].add(name)
            entry[2].add(p["ApplNo"])
    steps.append(("distinct base names after removing a trailing strength or form "
                  '("ADDERALL 12.5" -> "ADDERALL")', len(bases)))

    # Active ingredients are taken from every product, not only NDA ones, so that a generic name
    # sold under some other application ("FENTANYL", "LEVOFLOXACIN") is still recognised. Each
    # ingredient is also put through base_name(), as the drug names were, so that an isotope name
    # ("AMMONIA N-13" -> "AMMONIA N") is compared on the same footing.
    generic = set()
    for p in all_products:
        ingredient = squeeze(p["ActiveIngredient"])
        generic.add(norm(ingredient))
        generic.add(norm(base_name(ingredient)))
    bases = {key: e for key, e in bases.items() if key not in generic}
    steps.append(("not equal to the active ingredient of any product (any application type)",
                  len(bases)))

    bases = {key: e for key, e in bases.items() if 1 <= len(e[0].split()) <= 2}
    steps.append(("one or two words", len(bases)))

    bases = {key: e for key, e in bases.items() if re.fullmatch(r"[A-Za-z '-]+", e[0])}
    steps.append(("only letters, spaces, apostrophes and hyphens (no digits or symbols)",
                  len(bases)))

    # Two base names that differ only in punctuation could be written the same way here, so their
    # spellings and application numbers are pooled under the one shown name.
    out = {}
    for base, spellings, appl in bases.values():
        shown = " ".join(title_word(w) for w in base.split())
        pooled = out.setdefault(shown, (set(), set()))
        pooled[0].update(spellings)
        pooled[1].update(appl)
    steps.append(("distinct names after re-capitalising", len(out)))

    rows = [(shown, " | ".join(sorted(out[shown][0])), ";".join(sorted(out[shown][1])))
            for shown in sorted(out)]
    finish("drugs", ["name", "fda_name", "nda_numbers"], rows, steps)


if __name__ == "__main__":
    main()
