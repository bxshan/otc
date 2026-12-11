"""Build the list of brand-name drugs from the Drugs@FDA data files.

Input:  raw/drugs/drugsatfda.zip  (Drugs@FDA; the files inside are dated 2026-11-16)
        Products.txt      one row per product: application number, drug name, active ingredient
        Applications.txt  one row per application: application number and its type
Output: clean/drugs.csv        one row per brand name kept
        clean/drugs_steps.txt  how many names were left after each step

Run from the project folder:
    python3 -I code/clean_drugs.py

Background. An NDA ("new drug application") is how a company gets a new drug approved, and the
drug is usually sold under a brand name ("LIPITOR"). An ANDA is the application for a generic
copy, and a BLA is for a biologic such as a vaccine. A drug's active ingredient is its chemical
name ("ATORVASTATIN CALCIUM"); when the drug name equals the active ingredient, the product is
sold under its generic name and has no brand name.

Steps, in order.
  1. Keep products whose application type is NDA.
  2. Drop every drug name that equals its active ingredient on at least one product.
  3. Keep names of one or two words.
  4. The FDA writes names in capitals. Write them with a capital first letter ("Lipitor").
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


def main():
    check_hash(ZIP, SHA256)
    with zipfile.ZipFile(ZIP) as z:
        products = read_table(z, "Products.txt")
        applications = read_table(z, "Applications.txt")
    steps = [("rows in Products.txt", len(products))]

    nda = {a["ApplNo"] for a in applications if a["ApplType"] == "NDA"}
    products = [p for p in products if p["ApplNo"] in nda]
    steps.append(("products under an NDA (ANDA and BLA left out)", len(products)))

    # One entry per distinct drug name, compared with norm() so that spacing and punctuation
    # differences do not make two entries. The value is the name as the FDA wrote it.
    names = {}
    for p in products:
        name = squeeze(p["DrugName"])
        if name:
            names.setdefault(norm(name), name)
    steps.append(("distinct drug names", len(names)))

    generic = {norm(p["DrugName"]) for p in products
               if norm(p["DrugName"]) == norm(p["ActiveIngredient"])}
    brands = {key: name for key, name in names.items() if key not in generic}
    steps.append(("not equal to the active ingredient on any product", len(brands)))

    short = {key: name for key, name in brands.items() if 1 <= len(name.split()) <= 2}
    steps.append(("one or two words", len(short)))

    # Application numbers are kept so each name can be traced back to the FDA record.
    appl = {}
    for p in products:
        appl.setdefault(norm(p["DrugName"]), set()).add(p["ApplNo"])

    out = {}
    for key, name in short.items():
        shown = " ".join(title_word(w) for w in name.split())
        out.setdefault(shown, (shown, name, ";".join(sorted(appl[key]))))
    steps.append(("distinct names after re-capitalising", len(out)))

    finish("drugs", ["name", "fda_name", "nda_numbers"], [out[k] for k in sorted(out)], steps)


if __name__ == "__main__":
    main()
