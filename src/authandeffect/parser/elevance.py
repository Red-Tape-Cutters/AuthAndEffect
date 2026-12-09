"""
Parse Elevance Health's CMS prior authorization scorecards (one PDF per contract)
"""

import re
from pathlib import Path

INFO_KEYS = [
    "contract", "lob", "market_states", "issuer",
    "period_start", "period_end",
]

# scorecard item number -> column name
ITEMS = {
    "2": "standard_approved_pct",
    "3": "standard_denied_pct",
    "4": "standard_approved_after_appeal_pct",
    "5": "extended_approved_pct",
    "6": "expedited_approved_pct",
    "7": "expedited_denied_pct",
    "8a": "standard_mean_days",
    "8b": "standard_median_days",
    "9a": "expedited_mean_days",
    "9b": "expedited_median_days",
}

COLUMNS = INFO_KEYS + list(ITEMS.values()) + ["source_file"]

ITEM_START = re.compile(r"^\s*(\d{1,2}[ab]?)\.\s", re.MULTILINE)
VALUE = re.compile(r"(?<![\w.,/])(N/A|\d[\d,]*(?:\.\d+)?\s*%?)(?![\w/])")
HEADER = re.compile(
    r"Scorecard\s*:\s*(?P<period_start>\S+)\s*to\s*(?P<period_end>[^,\s]+)\s*,\s*"
    r"LOB\s*:\s*(?P<lob>.*?)\s*,\s*"
    r"Plan\s*Name\s*:\s*.*?\s*,\s*"
    r"Market\s*States\s*:\s*(?P<market_states>.*?)\s*,\s*"
    r"Issuer\s*Name\s*:\s*(?P<issuer>.*?)\s*,\s*"
    r"Contracts\s*:\s*(?P<contract>\S.*?)\s*$"
)


def to_number(value):
    """
    Turn a value like "96.9%", "2" or "N/A" into a float (None for N/A).
    """
    value = value.replace(",", "").rstrip("%").strip()
    if value == "N/A":
        return None
    return float(value)


def parse_header(text):
    """
    Read the "Scorecard: ..." header above the numbered items into a dict.

    Field labels are used as separators, since the issuer name can contain
    a comma (e.g. "G0606 Anthem HP, LLC").
    """
    first = ITEM_START.search(text)
    head = " ".join(text[:first.start() if first else None].split())
    match = HEADER.search(head)
    if match is None:
        raise ValueError(f"no scorecard header found: {head[:100]}")
    return match.groupdict()


def parse_items(text):
    """
    Return {column name: value} for the numbered items 2 to 9b.

    The value may be on the item's first line or on its own line.
    """
    text = re.split(r"\n\s*\*", text)[0]  # drop the footnote
    starts = list(ITEM_START.finditer(text))
    values = {}
    for i, start in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        found = VALUE.search(text, start.end(), end)
        values[start.group(1)] = to_number(found.group(1)) if found else None

    missing = [item for item in ITEMS if item not in values]
    if missing:
        raise ValueError(f"scorecard is missing items {missing}")
    return {column: values[item] for item, column in ITEMS.items()}


def parse_text(text):
    """
    Turn the text of one scorecard into one dict keyed by COLUMNS.
    """
    record = dict.fromkeys(COLUMNS)
    record.update(parse_header(text))
    record.update(parse_items(text))
    return record


def parse_pdf(path):
    """
    Read one scorecard PDF and return its dict.
    """
    import pdfplumber  # imported here so the rest of the module works without it

    with pdfplumber.open(path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    record = parse_text(text)
    record["source_file"] = Path(path).name
    return record


def parse_folder(folder):
    """
    Read every scorecard PDF in a folder, skipping Spanish copies (*-es.pdf).
    """
    return [
        parse_pdf(path)
        for path in sorted(Path(folder).glob("*.pdf"))
        if not path.name.endswith("-es.pdf")
    ]


def to_dataframe(records):
    """Convert a list of scorecard dicts to a pandas DataFrame."""
    import pandas as pd

    df = pd.DataFrame(records, columns=COLUMNS)
    return df
