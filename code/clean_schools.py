"""Build the list of US public high schools from the NCES school directory.

Input:  raw/schools/ccd_sch_029_2425_w_1a_073025.zip
        (NCES Common Core of Data, school directory, 2024-25, version 1a; one row per public school)
Output: clean/schools.csv                one row per school kept
        clean/schools_steps.txt          how many schools were left after each filter
        clean/schools_dropped_names.csv  schools removed by filter 8, with the reason

Run from the project folder:
    python3 -I code/clean_schools.py

Filters, in order. A school is kept only if it passes all of them.
  1. It is in one of the 50 states or DC.
  2. It is operating this school year (see OPERATING below).
  3. NCES calls it a "Regular School" (not special education, vocational or alternative).
  4. It is not a charter school.
  5. The highest grade it offers is grade 12.
  6. Its name marks it as a high school, in any letter case: it contains "High School",
     "Senior High" or "Sr High", or it ends in "High" or "HS". It must not contain
     "Junior High", "Jr High" or "Middle".
  7. No other school in the whole file has the same name. A name such as "Lincoln High School"
     belongs to many schools, so a model's answer about it could not be scored against one school.
  8. Its name can be written out for a question with confidence (see doubt() below).

Two name columns are written. "nces_name" is the spelling in the NCES file. "name" is the
spelling used in questions: normal capitalisation, with a short ending written out
("OWENSVILLE HIGH" -> "Owensville High School").

The column meanings come from the NCES companion file saved next to the zip
(raw/schools/SY_2024-25_SCH_Directory_Companion_2026-005d.xlsx).
"""

import csv
import io
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # so "import common" works under -I
from common import CLEAN, RAW, STATES, check_hash, finish, norm, squeeze

ZIP = RAW / "schools" / "ccd_sch_029_2425_w_1a_073025.zip"
SHA256 = "39326da788aa322353d20ceaf8ad4baed26272502cd05b066cf6c594988b21ab"

# The towns register is read only as a spelling list for town names (see read_town_names).
TOWNS_ZIP = RAW / "towns" / "2024_Gaz_place_national.zip"
TOWNS_SHA256 = "cf262fc92b2326f7a8c62a89d156a60eb17d64d6d35f7a62310c43bb08972c06"

# SY_STATUS is the school's status at the start of the school year. These codes all mean the
# school is running: 1 open, 3 new, 4 added to the file, 5 moved to another district, 8 reopened.
# Left out: 2 closed, 6 inactive, 7 planned for a future year.
OPERATING = {"1", "3", "4", "5", "8"}

# Names that say "High School" but are not high schools: "Junior High School", "Jr. High School",
# "Middle/High School". The match ignores upper and lower case.
NOT_HIGH = re.compile(r"Junior High|Jr\.? High|Middle", re.IGNORECASE)

# Ways a high school's name is written in the file, in any letter case:
#   "Lincoln High School", "Lincoln Senior High", "Lincoln Sr. High",
#   a name ending in "High" ("Lincoln High"), or ending in "HS" or "H.S." ("Lincoln HS").
IS_HIGH = re.compile(r"\bhigh school\b|\bsenior high\b|\bsr\.? high\b|\bhigh$|\bh\.?s\.?$",
                     re.IGNORECASE)


# ---------------------------------------------------------------------------------------------
# Step A. Remove filing conventions that some states add to a name.
# ---------------------------------------------------------------------------------------------

def tidy(name):
    """Undo three filing conventions. The result is still NCES's own wording.

    "Winner High School - 01"         -> "Winner High School"        (a building number)
    "High School for X (The)"         -> "The High School for X"
    "Gahr (Richard) High School"      -> "Richard Gahr High School"  (surname filed first)
    """
    name = squeeze(name)
    name = re.sub(r"\s+-\s+\d+$", "", name)
    m = re.match(r"^(.+) \(The\)$", name, re.IGNORECASE)
    if m:
        name = "The " + m.group(1)
    m = re.match(r"^(\S+) \(([^()]+)\) (.+)$", name)
    if m:
        name = f"{m.group(2)} {m.group(1)} {m.group(3)}"
    return name


def name_key(name):
    """The key used to decide whether two schools have the same name.

    It is norm(name) with a short ending written out, so that "Lincoln HS", "Lincoln High" and
    "LINCOLN HIGH SCHOOL" all give "lincoln high school" and count as one name.
    """
    key = norm(name)
    key = re.sub(r" h s$| hs$", " high school", key)   # norm() turns "H.S." into "h s"
    key = re.sub(r" high sch$", " high school", key)
    key = re.sub(r" high$", " high school", key)
    key = re.sub(r"\bsr high\b", "senior high", key)   # "Kirkwood Sr. High" = "Kirkwood Senior High"
    return key


# ---------------------------------------------------------------------------------------------
# Step B. Write the name the way a question will spell it.
# ---------------------------------------------------------------------------------------------

# Short words that stay lower case inside a name ("School of the Arts").
SMALL_WORDS = {"of", "the", "and", "at", "for", "in", "on"}

# A word's capitals are trusted only if the word was seen at least MIN_SEEN times in names that
# NCES gives in mixed case, and at least MIN_SHARE of those times with the same capitals.
MIN_SEEN = 3
MIN_SHARE = 0.9


def read_town_names():
    """Base names of every place in the Census Gazetteer ("Bentonville", "Boca Raton").

    Schools are very often named after their town, and the Census writes town names in mixed
    case, so the towns register doubles as a spelling list. Type words are removed the same way
    as in clean_towns.py.
    """
    check_hash(TOWNS_ZIP, TOWNS_SHA256)
    with zipfile.ZipFile(TOWNS_ZIP) as z:
        text = z.read(z.namelist()[0]).decode("utf-8")
    reader = csv.reader(io.StringIO(text), delimiter="\t")
    next(reader)                                                # the header line
    return [re.sub(r"(\s+(?:[a-z]+|CDP|\(balance\)))+$", "", line[3].strip())
            for line in reader if line]


def build_vocab(school_names, town_names):
    """Learn how each word is capitalised, from names that are written in mixed case.

    Some states report names in capitals only ("MCCLINTOCK HIGH SCHOOL"), and capitals do not say
    whether the word is "Mcclintock" or "McClintock". Other states report mixed case, so the
    file itself shows how the word is normally written. The result is a dictionary from the
    lower-case word to its usual spelling: {"mcclintock": "McClintock", "del": "del", ...}.

    Two sources are used. A school name counts only if it has more lower-case than upper-case
    letters; this leaves out names that are capitals apart from a stray "(The)". A word in a
    Census town name is trusted from a single entry, so each one is counted MIN_SEEN times.
    """
    forms = defaultdict(Counter)
    for name in school_names:
        if sum(c.islower() for c in name) > sum(c.isupper() for c in name):
            for word in re.findall(r"[A-Za-z]+", name):
                forms[word.lower()][word] += 1
    for name in town_names:
        for word in re.findall(r"[A-Za-z]+", name):
            forms[word.lower()][word] += MIN_SEEN
    vocab = {}
    for key, counts in forms.items():
        spelling, top = counts.most_common(1)[0]
        total = sum(counts.values())
        if total >= MIN_SEEN and top / total >= MIN_SHARE:
            vocab[key] = spelling
    return vocab


def caps_to_mixed(name, vocab):
    """Rewrite a capitals-only name in mixed case, one word at a time.

    Returns the new name and the list of words whose capitals could not be looked up in `vocab`.
    A school with any such word is dropped later, because its spelling would be a guess.
    """
    unknown = []

    def one_word(m):
        word, key = m.group(0), m.group(0).lower()
        if key == "s" and m.start() > 0 and name[m.start() - 1] == "'":
            return "s"                                           # "MARY'S" -> "Mary's"
        if len(word) == 1:
            return word                                          # an initial stays a capital
        if key in SMALL_WORDS:
            return key if m.start() > 0 else key.capitalize()
        if key in vocab:
            return vocab[key]
        unknown.append(word)
        return word.capitalize()

    return re.sub(r"[A-Za-z]+", one_word, name), unknown


def question_name(name, vocab):
    """The spelling used when a question asks about the school, plus any unknown words.

    1. A short ending is written out: "HS", "H.S.", "High Sch" and "High" at the end of a name
       all become "High School". "Sr" or "Sr." before "High" becomes "Senior".
    2. A name NCES gives in capitals only is rewritten in mixed case with caps_to_mixed().
       A name NCES already gives in mixed case keeps its capitals.
    """
    capitals_only = name == name.upper()
    q = re.sub(r"\bH\.?S\.?$", "High School", name, flags=re.IGNORECASE)
    q = re.sub(r"\bHigh Sch\.?$", "High School", q, flags=re.IGNORECASE)
    q = re.sub(r"\bHigh$", "High School", q, flags=re.IGNORECASE)
    q = re.sub(r"\bSr\b\.?(?= High)", "Senior", q, flags=re.IGNORECASE)
    q = re.sub(r"\bhigh school\b", "High School", q, flags=re.IGNORECASE)
    unknown = []
    if capitals_only:
        q, unknown = caps_to_mixed(q, vocab)
    return q, unknown


# ---------------------------------------------------------------------------------------------
# Step C. Decide whether the written-out name can be trusted.
# ---------------------------------------------------------------------------------------------

# A school that also teaches the lower grades: "Jr/Sr High School", "Junior-Senior High School",
# "MS/HS", "K-12", "Elementary".
COMBINED = re.compile(r"\b(jr|junior|jrsr|ms|elem\w*|k-?12|prek|pk)\b", re.IGNORECASE)

# Shortened words that text would normally write in full ("Co" = County, "Comm" = Community).
ABBREVIATIONS = {"Co", "Comm", "Acad", "Sch", "Voc", "Vo", "Reg", "Mem", "Int", "Intl", "Dist",
                 "Cons", "Sci", "Ag", "Agri", "Educ", "Alt", "Gen", "Cmty", "Engr", "Sec", "Spec",
                 "Prog", "Univ", "Inst", "Vly", "Twp", "Sr", "Il"}
# A capitalised word with no vowel anywhere (y counts as a vowel) is also a shortened word:
# "Twp", "Cnty", "Ctr", "Hts", "Mt". "St" and "Dr" are left alone because text writes them that
# way ("St. Charles", "Dr. King").
NO_VOWEL = re.compile(r"\b[B-DF-HJ-NP-TV-XZ][b-df-hj-np-tv-xz]+\b")
ORDINARY_SHORT_FORMS = {"St", "Dr"}

# Roman numerals are not acronyms ("John Smith III High School").
ROMAN = {"II", "III", "IV", "VI", "VII", "VIII"}


def doubt(q, unknown):
    """Return the reason this question name cannot be trusted, or None if it can."""
    if unknown:
        return "capitals-only name with a word whose capitals are not known"
    if COMBINED.search(q):
        return "combined school (junior/senior, middle/high, K-12)"
    if re.search(r"[0-9()\[\]/&@+]", q):
        return "has a digit, bracket, slash or symbol"
    words = re.findall(r"[A-Za-z]+", q)
    if any(w in ABBREVIATIONS for w in words) or any(
            m.group(0) not in ORDINARY_SHORT_FORMS for m in NO_VOWEL.finditer(q)):
        return "has a shortened word (Co, Twp, Mt, ...)"
    if any(len(w) >= 2 and w == w.upper() and w not in ROMAN for w in words):
        return "has a word in capitals (an acronym or a shortened word)"
    if re.search(r"(?<!')\b[A-Z]\b(?![.'])", q):
        return "has an initial without a full stop"
    if "High School" not in q:
        return 'does not contain "High School"'
    return None


REASONS = [
    "capitals-only name with a word whose capitals are not known",
    "combined school (junior/senior, middle/high, K-12)",
    "has a digit, bracket, slash or symbol",
    "has a shortened word (Co, Twp, Mt, ...)",
    "has a word in capitals (an acronym or a shortened word)",
    "has an initial without a full stop",
    'does not contain "High School"',
    "written-out name is the same as another school's",
]


def main():
    check_hash(ZIP, SHA256)
    with zipfile.ZipFile(ZIP) as z:
        csv_name = [n for n in z.namelist() if n.endswith(".csv")][0]
        text = z.read(csv_name).decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(text)))
    for r in rows:
        r["nces_name"] = squeeze(r["SCH_NAME"])
        r["name"] = tidy(r["SCH_NAME"])

    # How many schools in the WHOLE file share each name (see name_key above).
    name_count = Counter(name_key(r["name"]) for r in rows)
    # How words are capitalised, learned from every mixed-case name in the whole file.
    vocab = build_vocab((r["name"] for r in rows), read_town_names())

    steps = [("rows in the NCES file (every public school record)", len(rows))]

    keep = [r for r in rows if r["ST"] in STATES]
    steps.append(("in the 50 states or DC", len(keep)))

    keep = [r for r in keep if r["SY_STATUS"] in OPERATING]
    steps.append(("operating in 2024-25 (status 1, 3, 4, 5 or 8)", len(keep)))

    keep = [r for r in keep if r["SCH_TYPE"] == "1"]
    steps.append(("school type is Regular School", len(keep)))

    keep = [r for r in keep if r["CHARTER_TEXT"] != "Yes"]
    steps.append(("not a charter school", len(keep)))

    keep = [r for r in keep if r["GSHI"] == "12"]
    steps.append(("highest grade offered is 12", len(keep)))

    keep = [r for r in keep if IS_HIGH.search(r["name"]) and not NOT_HIGH.search(r["name"])]
    steps.append(('name says High School, Senior High, or ends in High or HS, in any letter '
                  "case (not Junior High / Jr High / Middle)", len(keep)))

    keep = [r for r in keep if name_count[name_key(r["name"])] == 1]
    steps.append(("name is unique in the whole NCES file", len(keep)))

    # Filter 8: write each name out, and drop the school if the result cannot be trusted.
    dropped = []
    trusted = []
    for r in keep:
        r["question_name"], unknown = question_name(r["name"], vocab)
        r["reason"] = doubt(r["question_name"], unknown)
        r["unknown"] = " ".join(unknown)
        (dropped if r["reason"] else trusted).append(r)
    # Safety check: writing names out can make two different NCES names equal. Drop both.
    written = Counter(r["question_name"].lower() for r in trusted)
    for r in trusted:
        if written[r["question_name"].lower()] > 1:
            r["reason"] = REASONS[-1]
    dropped += [r for r in trusted if r["reason"]]
    trusted = [r for r in trusted if not r["reason"]]
    for reason in REASONS:
        steps.append((f"  dropped: {reason}", sum(1 for r in dropped if r["reason"] == reason)))
    steps.append(("name can be written out with confidence", len(trusted)))

    trusted.sort(key=lambda r: (r["question_name"], r["ST"]))
    out = [(r["question_name"], r["nces_name"], r["ST"], STATES[r["ST"]], r["LCITY"],
            r["NCESSCH"], r["GSLO"], r["GSHI"]) for r in trusted]
    finish("schools", ["name", "nces_name", "state", "state_name", "city", "ncessch",
                       "lowest_grade", "highest_grade"], out, steps)

    dropped.sort(key=lambda r: (r["reason"], r["question_name"]))
    with open(CLEAN / "schools_dropped_names.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["reason", "name_attempted", "nces_name", "unknown_words", "state", "ncessch"])
        w.writerows((r["reason"], r["question_name"], r["nces_name"], r["unknown"], r["ST"],
                     r["NCESSCH"]) for r in dropped)

    rewritten = sum(1 for r in trusted if r["question_name"] != r["nces_name"])
    from_capitals = sum(1 for r in trusted if r["nces_name"] == r["nces_name"].upper())
    repeats = len(trusted) - len({r["question_name"].lower() for r in trusted})
    print(f"wrote clean/schools_dropped_names.csv ({len(dropped):,} rows)")
    print(f"note: {rewritten:,} kept names were rewritten for questions, {from_capitals:,} of "
          f"them from capitals only; {repeats:,} question names occur more than once "
          "(this should be 0).")


if __name__ == "__main__":
    main()
