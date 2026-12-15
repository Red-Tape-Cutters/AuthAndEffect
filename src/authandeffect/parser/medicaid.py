"""
Parse Medicaid / CHIP prior authorization reports from three insurers into one table.

The CMS Interoperability and Prior Authorization final rule (CMS-0057-F) makes
Medicaid managed care plans publish prior authorization metrics every year, but
each insurer picks its own layout. This module reads three of them:

* UnitedHealthcare publishes one multi-page PDF
  (``CMS-Interoperability-Medicaid-2025.pdf``). Every state plan gets three
  table rows (Expedited, Standard, Total) holding counts and percentages.
* Elevance Health (Wellpoint, Anthem, Healthy Blue, Amerigroup, Simply,
  ...) publishes one "Scorecard" PDF per state (Indiana: per program), made of
  numbered items holding percentages, days and sometimes counts. The numbering
  differs between states (Wisconsin's 5a/5b are not Indiana's 5a/5b), so items
  are recognised by their wording, not their number.
* CVS Health (Aetna Better Health) publishes one 2-4 page report per state
  (``2025_ABH<ST>_CMS_Web_Metrics-Provider.pdf``) with small tables of
  "How many times this happened / Out of total / Percentage" for standard and
  expedited requests, followed by a mean / median time table. Ohio's two
  reports (OhioRISE and the Medicare-Medicaid plan H7172) use other layouts;
  the same row reader handles all of them.

All three layouts are turned into the same long-format table: one row per
(insurer, plan, request type), where request type is ``"standard"``,
``"expedited"`` or ``"total"``. The columns are listed in :data:`COLUMNS`.
A value an insurer does not report is ``None`` (``NaN`` in the DataFrame); it
is never computed or guessed.

Typical use::

    from authandeffect.parser import medicaid

    records = medicaid.parse_folder("data/medicaid")
    df = medicaid.to_dataframe(records)
"""

import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pdfplumber

COLUMNS = [
    "insurer",
    "state",
    "plan_name",
    "lob",
    "request_type",
    "total_requests",
    "approved",
    "approved_pct",
    "denied",
    "denied_pct",
    "approved_after_appeal",
    "approved_after_appeal_pct",
    "appealed",
    "upheld",
    "upheld_pct",
    "extended_approved",
    "extended_base",
    "extended_approved_pct",
    "mean_days",
    "median_days",
    "period_start",
    "period_end",
    "source_file",
]
"""list of str: Column order of the combined output table.

``lob`` is one of "Medicaid", "CHIP", "Medicaid & CHIP", "Medicare-Medicaid
(MMP)" or "Essential Plan (BHP)", the same values for every insurer.
``appealed`` is the number of appeals. ``extended_approved`` is the number of
requests approved after the review time was extended, and ``extended_base`` is
the "out of" number the insurer divided by to get ``extended_approved_pct``.
Insurers use different bases (Aetna Texas: extended requests; Aetna
Pennsylvania CHIP: all requests), so the counts are kept to let users recompute
the rate one way for everyone.
"""

REQUEST_TYPES = ("standard", "expedited", "total")
"""tuple of str: Allowed values of the ``request_type`` column."""

MISSING = {"", "N/A", "NA", "NaN", "-", "--"}
"""set of str: Cell texts that mean "not reported"."""

UHC = "UnitedHealthcare"
ELEVANCE = "Elevance Health"
AETNA = "CVS Health (Aetna)"


class NotMedicaidError(ValueError):
    """Raised for a report that is valid but not about Medicaid (e.g. Medicare Advantage)."""

# ---------------------------------------------------------------------------
# UnitedHealthcare table layout
# ---------------------------------------------------------------------------

UHC_ROW_TYPES = {"Expedited": "expedited", "Standard": "standard", "Total": "total"}

# the 11 number cells to the right of the "Type" cell, in table order
UHC_VALUE_KEYS = [
    "total_requests",
    "approved",
    "approved_pct",
    "denied",
    "denied_pct",
    "approved_after_appeal",
    "approved_after_appeal_pct",
    "upheld",
    "upheld_pct",
    "mean_days",
    "median_days",
]

UHC_PERIOD = re.compile(
    r"from\s+(?P<start>[A-Z][a-z]+\s+\d{1,2},\s*\d{4})\s+to\s+"
    r"(?P<end>[A-Z][a-z]+\s+\d{1,2},\s*\d{4})"
)

# ---------------------------------------------------------------------------
# Elevance scorecard layout
# ---------------------------------------------------------------------------

# Item numbers are NOT used to decide what an item means: Wisconsin uses 5a/5b
# for "standard/expedited extended %" while Indiana uses 5a/5b for "number
# extended / total requests". Each item is classified by its wording instead
# (see classify_elevance_item).

# a scorecard must give these (request type, column) pairs to be usable
ELEVANCE_REQUIRED = (
    ("standard", "approved_pct"),
    ("standard", "denied_pct"),
    ("expedited", "approved_pct"),
    ("expedited", "denied_pct"),
)

# "2.", "8a.", "10." and Indiana's "4.a."
ITEM_START = re.compile(r"^\s*(\d{1,2})(?:\.?([ab]))?\.\s", re.MULTILINE)
ITEM_VALUE = re.compile(r"(?<![\w.,/])(N/A|\d[\d,]*(?:\.\d+)?\s*%?)(?![\w/])")


def _loose(label):
    """
    Build a regex for a header label that allows spaces anywhere inside it.

    Parameters
    ----------
    label : str
        Label as it should read, e.g. ``"Market States"``.

    Returns
    -------
    str
        Regex source that also matches split forms such as
        ``"MarketS tates"`` or ``"Marke tS tates"``.

    Notes
    -----
    No side effects. Used only to build :data:`ELEVANCE_HEADER`.
    """
    return r"\s*".join(re.escape(ch) for ch in label if not ch.isspace())


# Field labels are used as separators because values may contain commas
# (e.g. "G0606 Anthem HP, LLC"), some scorecards drop the comma before
# "Contracts", and pdfplumber sometimes splits a label ("MarketS tates").
ELEVANCE_HEADER = re.compile(
    rf"{_loose('Scorecard')}\s*:\s*(?P<period_start>\d{{1,2}}/\d{{1,2}}/\d{{4}})\s*to\s*"
    rf"(?P<period_end>\d{{1,2}}/\d{{1,2}}/\d{{4}})\s*,?\s*"
    rf"{_loose('LOB')}\s*:\s*(?P<lob>.*?)\s*,?\s*"
    rf"{_loose('Plan Name')}\s*:\s*(?P<plan>.*?)\s*,?\s*"
    rf"{_loose('Market States')}\s*:\s*(?P<state>.*?)\s*,?\s*"
    rf"{_loose('Issuer Name')}\s*:\s*(?P<issuer>.*?)\s*,?\s*"
    rf"{_loose('Contracts')}\s*:\s*(?P<contracts>\S.*?)\s*$"
)

SPANISH_SUFFIXES = ("_sp", "_es", "-sp", "-es")

# ---------------------------------------------------------------------------
# State names (used to read the state out of UHC plan names)
# ---------------------------------------------------------------------------

STATE_CODES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR",
    "California": "CA", "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE",
    "District of Columbia": "DC", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN",
    "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA",
    "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA", "Michigan": "MI",
    "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH",
    "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY",
    "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH",
    "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA",
    "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD",
    "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT",
    "Virginia": "VA", "Washington": "WA", "West Virginia": "WV",
    "Wisconsin": "WI", "Wyoming": "WY",
}
"""dict: Full US state name -> two-letter postal code."""

# plan names in the UHC report that do not contain a state name
PLAN_STATE_OVERRIDES = {
    re.compile(r"Wellness\s*4\s*Me", re.IGNORECASE): "NY",
}

# longest names first, so "West Virginia" wins over "Virginia"
STATE_PATTERN = re.compile(
    r"\b("
    + "|".join(re.escape(n) for n in sorted(STATE_CODES, key=len, reverse=True))
    + r")",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# small helpers shared by both formats
# ---------------------------------------------------------------------------


def parse_number(cell):
    """
    Turn one cell or item value into a float.

    Commas, a trailing percent sign and surrounding spaces are removed, so
    ``"1,325"`` becomes ``1325.0`` and ``"93.0%"`` becomes ``93.0``.

    Parameters
    ----------
    cell : str or None
        Text of one table cell or scorecard value.

    Returns
    -------
    float or None
        The number, or ``None`` when the cell is empty or one of the
        "not reported" markers in :data:`MISSING`.

    Raises
    ------
    ValueError
        If the cell holds text that is neither a number nor a missing marker
        (for example a footnote mark), so a bad value is never stored silently.

    Notes
    -----
    No side effects.
    """
    if cell is None:
        return None
    text = " ".join(str(cell).split())
    text = text.replace(",", "").rstrip("%").strip()
    if text in MISSING:
        return None
    return float(text)


def to_iso_date(text):
    """
    Convert a report date to ISO format (``YYYY-MM-DD``).

    Parameters
    ----------
    text : str or None
        A date written as ``"1/1/2025"`` (Elevance) or ``"January 1, 2025"``
        (UHC).

    Returns
    -------
    str or None
        The date as ``"2025-01-01"``, or ``None`` if ``text`` is ``None``.

    Raises
    ------
    ValueError
        If ``text`` matches neither date format.

    Notes
    -----
    No side effects.
    """
    if text is None:
        return None
    text = " ".join(text.split())
    for fmt in ("%m/%d/%Y", "%B %d, %Y", "%B %d,%Y"):
        try:
            parsed = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            return parsed.date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date: {text!r}")


def state_from_plan_name(name):
    """
    Find the two-letter state code in a UHC plan name.

    Parameters
    ----------
    name : str or None
        Plan name as printed in the report, e.g. ``"Kansas KanCare"`` or
        ``"District of Columbia Dual Choice Program"``.

    Returns
    -------
    str or None
        Postal code such as ``"KS"`` or ``"DC"``, or ``None`` when the name
        contains no state name and is not in :data:`PLAN_STATE_OVERRIDES`.

    Notes
    -----
    No side effects. The match only checks the start of a word, so
    ``"MississippiCAN"`` gives ``"MS"`` but ``"Arkansas"`` never gives
    ``"KS"``. A name that starts with a postal code (``"TX Star Kids"``) is
    also understood.
    """
    if not name:
        return None
    for pattern, code in PLAN_STATE_OVERRIDES.items():
        if pattern.search(name):
            return code
    match = STATE_PATTERN.search(name)
    if match is None:
        code = re.match(r"([A-Z]{2})\b", name)
        if code and code.group(1) in STATE_CODES.values():
            return code.group(1)
        return None
    lookup = {k.lower(): v for k, v in STATE_CODES.items()}
    return lookup[match.group(1).lower()]


# plan-name patterns -> line of business, checked in order (first match wins)
LOB_PATTERNS = [
    (re.compile(r"\bCHIP\b|Child Health Plus", re.IGNORECASE), "CHIP"),
    (re.compile(r"\bMMP\b|Medicare[- ]Medicaid", re.IGNORECASE), "Medicare-Medicaid (MMP)"),
    (re.compile(r"Essential Plan", re.IGNORECASE), "Essential Plan (BHP)"),
]


def lob_from_plan_name(name):
    """
    Decide a plan's line of business from its name.

    Parameters
    ----------
    name : str
        Plan name, e.g. ``"New York Child Health Plus"`` or ``"Texas MMP"``.

    Returns
    -------
    str
        ``"CHIP"``, ``"Medicare-Medicaid (MMP)"``, ``"Essential Plan (BHP)"``
        (New York's Basic Health Program) or, when no pattern in
        :data:`LOB_PATTERNS` matches, ``"Medicaid"``.

    Notes
    -----
    No side effects. UHC lists all of these in its one "Medicaid" report, so
    the column lets users keep only Medicaid rows if they want.
    """
    for pattern, lob in LOB_PATTERNS:
        if pattern.search(name):
            return lob
    return "Medicaid"


def normalize_lob(raw):
    """
    Map an insurer's own line-of-business text to the standard values.

    Parameters
    ----------
    raw : str
        LOB text as printed, e.g. ``"Medicaid & Medicaid - CHIP"``,
        ``"Medicaid-SSI"`` or ``"CHIP"``.

    Returns
    -------
    str
        ``"Medicare"`` for Medicare-only text (e.g. "Medicare Advantage"),
        ``"Medicaid & CHIP"`` when both Medicaid and CHIP are named,
        ``"CHIP"`` when only CHIP is, otherwise :func:`lob_from_plan_name` of
        the text (usually ``"Medicaid"``).

    Notes
    -----
    No side effects. Program details such as "SSI" or "BadgerCare" are
    dropped here; Elevance keeps them in ``plan_name``.
    """
    has_chip = re.search(r"\bCHIP\b", raw, re.IGNORECASE) is not None
    has_medicaid = "medicaid" in raw.lower()
    if "medicare" in raw.lower() and not has_medicaid:
        return "Medicare"
    if has_chip and has_medicaid:
        return "Medicaid & CHIP"
    if has_chip:
        return "CHIP"
    return lob_from_plan_name(raw)


def empty_record(**fields):
    """
    Make one output row with every column set to ``None``.

    Parameters
    ----------
    **fields
        Column values to fill in. Every key must be a name in
        :data:`COLUMNS`.

    Returns
    -------
    dict
        Mapping of every name in :data:`COLUMNS` to its value.

    Raises
    ------
    KeyError
        If a keyword is not a known column (catches typos in column names).

    Notes
    -----
    No side effects.
    """
    unknown = set(fields) - set(COLUMNS)
    if unknown:
        raise KeyError(f"unknown columns: {sorted(unknown)}")
    record = dict.fromkeys(COLUMNS)
    record.update(fields)
    return record


def detect_insurer(text):
    """
    Decide which insurer's layout a report's text belongs to.

    Parameters
    ----------
    text : str
        Text of the report (all pages joined, or at least the first page).

    Returns
    -------
    str
        :data:`ELEVANCE` if the text has a ``Scorecard:`` header,
        :data:`AETNA` if it is an Aetna Better Health report, otherwise
        :data:`UHC` if it mentions UnitedHealthcare.

    Raises
    ------
    ValueError
        If neither layout is recognised (for example a Spanish scorecard,
        whose header reads "Ficha de puntuación").

    Notes
    -----
    No side effects.
    """
    if re.search(r"Scorecard\s*:", text):
        return ELEVANCE
    if re.search(r"Aetna\s*Better\s*Health", text, re.IGNORECASE):
        return AETNA
    if re.search(r"United\s*Healthcare", text, re.IGNORECASE):
        return UHC
    raise ValueError("not a UnitedHealthcare, Elevance or Aetna report")


# ---------------------------------------------------------------------------
# UnitedHealthcare
# ---------------------------------------------------------------------------


def split_uhc_row(cells):
    """
    Split one raw UHC table row into its name part, type and values.

    pdfplumber returns a merged "Health Plan" cell only on the first row it
    covers and ``None`` on the rows below, and may add ``None`` cells under
    the grouped headers. This function therefore finds the "Type" cell by its
    text instead of by its position.

    Parameters
    ----------
    cells : list of str or None
        One row as returned by ``pdfplumber.Page.extract_tables``.

    Returns
    -------
    tuple of (str, str, list of str) or None
        ``(name_part, request_type, values)`` where ``name_part`` is the plan
        name text in this row (``""`` if none), ``request_type`` is one of
        :data:`REQUEST_TYPES` and ``values`` are the 11 number cells. ``None``
        if the row is not a data row (a header or a note).

    Raises
    ------
    ValueError
        If a data row does not have exactly 11 number cells, which means
        pdfplumber split or merged a column.

    Notes
    -----
    No side effects.
    """
    cells = [None if c is None else " ".join(str(c).split()) for c in cells]
    for type_index, cell in enumerate(cells):
        if cell is not None and cell in UHC_ROW_TYPES:
            request_type = UHC_ROW_TYPES[cell]
            break
    else:
        return None
    name_part = " ".join(c for c in cells[:type_index] if c)
    values = [c for c in cells[type_index + 1:] if c is not None]
    if len(values) != len(UHC_VALUE_KEYS):
        raise ValueError(
            f"expected {len(UHC_VALUE_KEYS)} values after the type cell, "
            f"got {len(values)}: {cells}"
        )
    return name_part, request_type, values


def parse_uhc_rows(rows, period=(None, None), source_file=None):
    """
    Turn raw UHC table rows into output records.

    Rows are read in order and grouped into blocks that end with a "Total"
    row. The plan name is joined from every name fragment found inside the
    block, so it does not matter which row of the block pdfplumber put the
    name in, or whether a long name was split across rows or pages.

    Parameters
    ----------
    rows : iterable of list
        Raw table rows from every table on every page, in page order.
    period : tuple of (str or None, str or None), optional
        ISO start and end dates of the reporting period.
    source_file : str, optional
        File name stored in the ``source_file`` column.

    Returns
    -------
    list of dict
        Records keyed by :data:`COLUMNS`, three per plan (standard, expedited,
        total), in the order they appear in the report.

    Raises
    ------
    ValueError
        If a block ends without any plan name, or a data row is malformed
        (see :func:`split_uhc_row`).

    Notes
    -----
    No side effects. UHC states that it does not extend review timeframes, so
    ``extended_approved_pct`` is left as ``None`` (not reported).
    """
    records = []
    pending = []
    name_parts = []
    for cells in rows:
        split = split_uhc_row(cells)
        if split is None:
            continue
        name_part, request_type, values = split
        if name_part:
            name_parts.append(name_part)
        row: dict[str, float | str | None] = {
            key: parse_number(v) for key, v in zip(UHC_VALUE_KEYS, values)
        }
        row["request_type"] = request_type
        pending.append(row)
        if request_type != "total":
            continue

        plan_name = " ".join(name_parts)
        if not plan_name:
            raise ValueError(f"no plan name found for block ending in {cells}")
        lob = lob_from_plan_name(plan_name)
        for item in pending:
            records.append(
                empty_record(
                    insurer=UHC,
                    state=state_from_plan_name(plan_name),
                    plan_name=plan_name,
                    lob=lob,
                    period_start=period[0],
                    period_end=period[1],
                    source_file=source_file,
                    **item,
                )
            )
        pending, name_parts = [], []
    return records


def parse_uhc_pdf(path):
    """
    Read the UnitedHealthcare Medicaid/CHIP report PDF.

    Parameters
    ----------
    path : str or pathlib.Path
        Path to ``CMS-Interoperability-Medicaid-<year>.pdf``.

    Returns
    -------
    list of dict
        Records keyed by :data:`COLUMNS` (see :func:`parse_uhc_rows`).

    Raises
    ------
    FileNotFoundError
        If ``path`` does not exist.
    NotMedicaidError
        If the report is for another line of business (its intro says
        "members enrolled in UnitedHealthcare Medicare Advantage ...").
    ValueError
        If no plan rows are found or a row is malformed.

    Notes
    -----
    Side effect: opens and reads the PDF file. Takes a few seconds because
    every page's tables are extracted.
    """
    rows = []
    text_parts = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text_parts.append(page.extract_text() or "")
            for table in page.extract_tables():
                rows.extend(table)

    flat = " ".join(" ".join(text_parts).split())
    enrolled = re.search(r"enrolled in UnitedHealthcare (.{0,40})", flat)
    if enrolled and "Medicaid" not in enrolled.group(1):
        raise NotMedicaidError(f"report covers {enrolled.group(1)!r}, not Medicaid")
    match = UHC_PERIOD.search(flat)
    period = (
        (to_iso_date(match["start"]), to_iso_date(match["end"]))
        if match
        else (None, None)
    )
    records = parse_uhc_rows(rows, period=period, source_file=Path(path).name)
    if not records:
        raise ValueError(f"no plan rows found in {path}")
    return records


# ---------------------------------------------------------------------------
# Elevance Health
# ---------------------------------------------------------------------------


def parse_elevance_header(text):
    """
    Read the ``Scorecard: ...`` header of an Elevance scorecard.

    Parameters
    ----------
    text : str
        Text of the whole scorecard.

    Returns
    -------
    dict
        Keys ``period_start`` and ``period_end`` (ISO dates), ``lob``,
        ``plan``, ``state``, ``issuer`` and ``contracts`` (all str).

    Raises
    ------
    ValueError
        If the text has no scorecard header.

    Notes
    -----
    No side effects. Line breaks inside the header are removed first, since
    the header usually wraps onto a second line.
    """
    first_item = ITEM_START.search(text)
    head = text[: first_item.start()] if first_item else text
    head = " ".join(head.split())
    match = ELEVANCE_HEADER.search(head)
    if match is None:
        raise ValueError(f"no scorecard header found: {head[:120]!r}")
    header = match.groupdict()
    header["period_start"] = to_iso_date(header["period_start"])
    header["period_end"] = to_iso_date(header["period_end"])
    return header


def classify_elevance_item(description):
    """
    Decide which output cell a scorecard item belongs to, from its wording.

    Parameters
    ----------
    description : str
        The item's text after its number, e.g. "The percentage of expedited
        prior authorization requests that were denied, aggregated for all
        items and services".

    Returns
    -------
    tuple of (str, str) or None
        ``(request_type, column)``, e.g. ``("expedited", "denied_pct")``, or
        ``None`` for an item whose wording matches no column in
        :data:`COLUMNS`.

    Notes
    -----
    No side effects. The item's own value is removed (it can sit in the
    middle of a phrase, as in "approved 27.9% after appeal"), then all
    whitespace is removed before matching, so words that
    pdfplumber splits apart (``"ap proved"``) are still recognised. The checks
    run from most to least specific: "extended ... and the request was
    approved" must not count as "approved", and "approved after appeal" must
    not count as "approved".
    """
    words = re.sub(r"\s+", "", ITEM_VALUE.sub("", description)).lower()
    if "standard" in words:
        request_type = "standard"
    elif "expedited" in words:
        request_type = "expedited"
    else:
        request_type = "total"
    is_pct = "percentage" in words

    if "averagetime" in words:
        return request_type, "mean_days"
    if "mediantime" in words:
        return request_type, "median_days"
    if "extended" in words:
        return request_type, "extended_approved_pct" if is_pct else "extended_approved"
    if "appeal" in words:
        if "approvedafterappeal" in words:
            return request_type, "approved_after_appeal_pct" if is_pct else "approved_after_appeal"
        return (request_type, "appealed") if "wereappealed" in words else None
    if "denied" in words:
        return request_type, "denied_pct" if is_pct else "denied"
    if "approved" in words:
        return request_type, "approved_pct" if is_pct else "approved"
    if "totalnumber" in words:
        return request_type, "total_requests"
    return None


def parse_elevance_items(text):
    """
    Read the numbered items of an Elevance scorecard.

    The text is cut into items at each item number ("2.", "8a.", "4.a.",
    "10."). Each item's value is the first number (or ``N/A``) inside it,
    whether on the item's first line or a line of its own. If an item has no
    number of its own but the item before it has two, the second one is moved
    to it, because pdfplumber can place a value on the line above its item
    number. Each item is then labelled by :func:`classify_elevance_item`.

    Parameters
    ----------
    text : str
        Text of the whole scorecard.

    Returns
    -------
    dict
        ``(request_type, column)`` -> float or ``None``. When two items map to
        the same cell (Indiana repeats the standard total in 2b and 3b) the
        first one is kept.

    Raises
    ------
    ValueError
        If any pair in :data:`ELEVANCE_REQUIRED` is missing.

    Notes
    -----
    No side effects. Everything after the first footnote line (a line that
    starts with ``*``) is ignored.
    """
    text = re.split(r"\n\s*\*", text)[0]
    starts = list(ITEM_START.finditer(text))
    items = []  # [description, list of value strings]
    for i, start in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        description = text[start.end():end]
        items.append([description, [m.group(1) for m in ITEM_VALUE.finditer(description)]])

    for i in range(1, len(items)):
        previous = items[i - 1][1]
        if not items[i][1] and len(previous) > 1:
            items[i][1].append(previous.pop())

    values = {}
    for description, cells in items:
        cell = classify_elevance_item(description)
        if cell is not None and cell not in values:
            values[cell] = parse_number(cells[0]) if cells else None

    missing = [cell for cell in ELEVANCE_REQUIRED if cell not in values]
    if missing:
        raise ValueError(f"scorecard is missing items {missing}")
    return values


def parse_elevance_text(text, source_file=None):
    """
    Turn the text of one Elevance scorecard into output records.

    Parameters
    ----------
    text : str
        Text of the scorecard (all pages joined).
    source_file : str, optional
        File name stored in the ``source_file`` column.

    Returns
    -------
    list of dict
        Three records keyed by :data:`COLUMNS`: ``standard``, ``expedited``
        and ``total``. ``total_requests`` on the ``total`` row is taken from
        the scorecard when it reports it (Indiana), otherwise it is standard
        + expedited when both are reported. The ``total`` row also holds the
        combined ``extended_approved_pct`` when the scorecard reports one.

    Raises
    ------
    NotMedicaidError
        If the scorecard's LOB is Medicare only (e.g. Medicare Advantage).
    ValueError
        If the header or a required item is missing.

    Notes
    -----
    No side effects. Most scorecards give only percentages and days, so the
    count columns stay ``None``; Indiana's scorecards also give counts.
    """
    header = parse_elevance_header(text)
    if normalize_lob(header["lob"]) == "Medicare":
        raise NotMedicaidError(f"scorecard is for {header['lob']}, not Medicaid")
    values = parse_elevance_items(text)

    plan_name = f"{header['state']} {header['lob']}"
    for extra in (header["plan"], header["issuer"], header["contracts"]):
        if extra and extra != "All":
            plan_name += f" ({extra})"

    rows = {
        request_type: empty_record(
            insurer=ELEVANCE,
            state=header["state"],
            plan_name=plan_name,
            lob=normalize_lob(header["lob"]),
            request_type=request_type,
            period_start=header["period_start"],
            period_end=header["period_end"],
            source_file=source_file,
        )
        for request_type in REQUEST_TYPES
    }
    for (request_type, column), value in values.items():
        rows[request_type][column] = value

    standard = rows["standard"]["total_requests"]
    expedited = rows["expedited"]["total_requests"]
    if rows["total"]["total_requests"] is None and standard is not None and expedited is not None:
        rows["total"]["total_requests"] = standard + expedited
    return [rows[t] for t in REQUEST_TYPES]


def parse_elevance_pdf(path):
    """
    Read one Elevance Medicaid/CHIP scorecard PDF.

    Parameters
    ----------
    path : str or pathlib.Path
        Path to a file such as ``wa_medicaid_chip_priorauthsmetrics.pdf``.

    Returns
    -------
    list of dict
        Records keyed by :data:`COLUMNS` (see :func:`parse_elevance_text`).

    Raises
    ------
    FileNotFoundError
        If ``path`` does not exist.
    ValueError
        If the PDF is not a readable English scorecard.

    Notes
    -----
    Side effect: opens and reads the PDF file.
    """
    with pdfplumber.open(path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    return parse_elevance_text(text, source_file=Path(path).name)


# ---------------------------------------------------------------------------
# CVS Health (Aetna Better Health)
# ---------------------------------------------------------------------------
#
# Aetna reports come in three variants, all handled by the same row reader:
#
# * the standard state template (TX, FL, KY, MD, MI, OK, PA CHIP, WV, VA):
#   "Request approved 38,229 41,416 92.30%" under "Standard (non-urgent) /
#   Expedited (urgent) Prior Authorization Requests" headings;
# * OhioRISE (Ohio's children's behavioral health program): headings like
#   "Prior Authorization: Standard (non-urgent)" and "Appeals: Expedited
#   (urgent)", label words after the numbers ("159 309 51% Only After
#   Appeal"), and a time table "Expedited 1 1 / Standard 4 3" in days;
# * the Ohio Medicare-Medicaid plan (MMP, contract H7172): percentages only,
#   and "none" for the extension metric.

NUMBER = r"\d[\d,]*(?:\.\d+)?"

# a section heading; the plain "Standard (non-urgent)" text only counts as a
# heading when "Prior Authorization Requests" follows or a prefix comes before
AETNA_HEADING = re.compile(
    r"(?P<prefix>Appeals: |Prior Authorization: )?"
    r"(?P<type>Standard \(non-urgent\)|Expedited \(urgent\))"
    r" ?(?P<suffix>Prior Authorization Requests)?"
    r"|(?P<combined>Prior Authorizations Extended and Approved)"
)

AETNA_ROW_START = re.compile(r"Request (approved|denied)", re.IGNORECASE)

# "count out_of pct%" (counts may carry a stray "%": OhioRISE prints "0% 0% 0%")
AETNA_THREE_VALUES = re.compile(
    rf"(?P<count>{NUMBER}) ?%? (?P<out_of>{NUMBER}) ?%? (?P<pct>{NUMBER}) ?%"
)
AETNA_PCT_ONLY = re.compile(rf"(?P<pct>{NUMBER}) ?%")

# header words that end a row's label (the next table's column headers)
AETNA_LABEL_STOP = re.compile(
    r"How many|Type of decision|Out of total|No extended|Percentage|\*|\b\d\b"
)

AETNA_TIME_UNITS = re.compile(
    rf"(?P<mean>{NUMBER}) ?(?P<mean_unit>days?|hours?)"
    rf" (?P<median>{NUMBER}) ?(?P<median_unit>days?|hours?)",
    re.IGNORECASE,
)

AETNA_PLAN = re.compile(
    r"(Aetna Better Health(?: of)? [A-Z][A-Za-z ]*?(?: \([^)]*\))?)"
    r" (?:is required|wants|must)"
)

AETNA_PERIOD = re.compile(
    r"Reporting (?:Period|Year): (?:(?P<start>[A-Z][a-z]+ \d{1,2}, ?\d{4}),? to "
    r"(?P<end>[A-Z][a-z]+ \d{1,2}, ?\d{4})|(?P<year>\d{4}))"
    r"|\bIn (?P<in_year>\d{4}), we received"
)

AETNA_TOTAL = re.compile(rf"Total Prior Authorizations Processed: ?({NUMBER})")

# Programs whose report does not name the plan in its text:
# lower-case key found in the file name or text -> (plan name, state)
AETNA_PROGRAMS = {
    "ohiorise": ("Aetna Better Health of Ohio - OhioRISE", "OH"),
}

# (row kind, decision) -> (count column, "out of" column, percent column);
# None means the row has no column in COLUMNS (denied after extension)
AETNA_COLUMNS = {
    ("plain", "approved"): ("approved", "total_requests", "approved_pct"),
    ("plain", "denied"): ("denied", "total_requests", "denied_pct"),
    ("extended", "approved"): ("extended_approved", "extended_base", "extended_approved_pct"),
    ("extended", "denied"): None,
    ("appeal", "approved"): ("approved_after_appeal", "appealed", "approved_after_appeal_pct"),
    ("appeal", "denied"): ("upheld", "appealed", "upheld_pct"),
}


def join_split_thousands(text):
    """
    Re-join numbers that pdfplumber split inside a thousands group.

    Parameters
    ----------
    text : str
        Flattened report text.

    Returns
    -------
    str
        The text with ``"146,4 01"`` turned back into ``"146,401"``. A split
        is only joined when the two pieces after the comma add up to exactly
        three digits, so two separate numbers are left alone.

    Notes
    -----
    No side effects.
    """
    def join(match):
        """
        Join one split number if its pieces make three digits.

        Parameters
        ----------
        match : re.Match
            Match with groups (digit before comma, first piece, second piece).

        Returns
        -------
        str
            The joined number, or the original text unchanged.

        Notes
        -----
        No side effects.
        """
        if len(match.group(2)) + len(match.group(3)) == 3:
            return f"{match.group(1)},{match.group(2)}{match.group(3)}"
        return match.group(0)

    return re.sub(r"(\d),(\d{1,2}) (\d{1,2})\b", join, text)


def to_days(value, unit):
    """
    Convert a time value to days.

    Parameters
    ----------
    value : str
        The number as printed, e.g. ``"3.40"``.
    unit : str
        ``"day"``, ``"days"``, ``"hour"`` or ``"hours"`` (any case).

    Returns
    -------
    float or None
        The time in days (hours are divided by 24), or ``None`` if the value
        is a "not reported" marker such as ``"N/A"``.

    Notes
    -----
    No side effects.
    """
    number = parse_number(value)
    if number is None:
        return None
    return number / 24 if unit.lower().startswith("hour") else number


def aetna_row_kind(label, in_appeals_section):
    """
    Name the kind of an Aetna table row from its wording.

    Parameters
    ----------
    label : str
        All words of the row except its numbers, e.g. "Request Approved Only
        After Time for Review was Extended".
    in_appeals_section : bool
        ``True`` when the row sits under an "Appeals:" heading (OhioRISE).

    Returns
    -------
    str
        ``"extended"``, ``"appeal"`` or ``"plain"``.

    Notes
    -----
    No side effects. "Extended" is checked first, because an appeal row never
    mentions an extension but a long row label could run into the word
    "appeals" of the next table's header.
    """
    label = label.lower()
    if "extend" in label or "extension" in label or "time for review" in label:
        return "extended"
    if "appeal" in label or in_appeals_section:
        return "appeal"
    return "plain"


def aetna_plan_and_state(flat, source_file):
    """
    Find the plan name and state of an Aetna Better Health report.

    Parameters
    ----------
    flat : str
        Report text flattened to one line, with "®" removed.
    source_file : str or None
        File name, e.g. ``"2025_ABHPA CHIP_CMS_Web_Metrics-Provider.pdf"``;
        used when the text does not name the plan or the state.

    Returns
    -------
    tuple of (str, str or None)
        Plan name (e.g. ``"Aetna Better Health of Texas"``) and two-letter
        state code (``None`` if no source gives one).

    Notes
    -----
    No side effects. Order: known programs in :data:`AETNA_PROGRAMS`, then
    the plan sentence in the text, then the ``ABH<ST>`` code in the file name.
    """
    haystack = f"{source_file or ''} {flat}".lower()
    for key, (plan_name, state) in AETNA_PROGRAMS.items():
        if key in haystack:
            return plan_name, state

    match = AETNA_PLAN.search(flat)
    plan_name = match.group(1) if match else "Aetna Better Health"
    state = state_from_plan_name(plan_name)
    if state is None and source_file:
        code = re.search(r"ABH([A-Z]{2})", source_file, re.IGNORECASE)
        if code and code.group(1).upper() in STATE_CODES.values():
            state = code.group(1).upper()
    return plan_name, state


def aetna_lob(text, plan_name, source_file):
    """
    Decide the line of business of an Aetna Better Health report.

    Parameters
    ----------
    text : str
        Text of the report, line breaks kept.
    plan_name : str
        Plan name from :func:`aetna_plan_and_state`.
    source_file : str or None
        File name of the report.

    Returns
    -------
    str
        ``"CHIP"`` if the file name says CHIP; ``"Medicare-Medicaid (MMP)"``
        if the report says "Medicare Medicaid Plan"; otherwise the result of
        :func:`lob_from_plan_name`, upgraded to ``"Medicaid & CHIP"`` when the
        report has its own "CHIP" heading line (as Texas does).

    Notes
    -----
    No side effects.
    """
    if source_file and re.search(r"CHIP", source_file, re.IGNORECASE):
        return "CHIP"
    if re.search(r"Medicare Medicaid Plan", text):
        return "Medicare-Medicaid (MMP)"
    lob = lob_from_plan_name(plan_name)
    if lob == "Medicaid" and re.search(r"^\s*CHIP\s*$", text, re.MULTILINE):
        return "Medicaid & CHIP"
    return lob


def aetna_period(flat):
    """
    Read the reporting period of an Aetna Better Health report.

    Parameters
    ----------
    flat : str
        Report text flattened to one line.

    Returns
    -------
    tuple of (str or None, str or None)
        ISO start and end dates. "Reporting Period: 2025", "Reporting Year:
        2025" and OhioRISE's "In 2025, we received" all give the full calendar
        year; ``(None, None)`` if no period is found.

    Notes
    -----
    No side effects.
    """
    match = AETNA_PERIOD.search(flat)
    if match is None:
        return None, None
    year = match["year"] or match["in_year"]
    if year:
        return f"{year}-01-01", f"{year}-12-31"
    return to_iso_date(match["start"]), to_iso_date(match["end"])


def aetna_rows(metrics):
    """
    Read every "Request approved / denied" row of the metrics part of a report.

    Parameters
    ----------
    metrics : str
        Flattened report text up to (not including) the time table.

    Returns
    -------
    list of tuple
        ``(request_type, kind, decision, count, out_of, pct)`` per row, where
        ``request_type`` is ``"standard"``, ``"expedited"`` or ``"total"``,
        ``kind`` comes from :func:`aetna_row_kind`, ``decision`` is
        ``"approved"`` or ``"denied"``, and the three numbers are floats or
        ``None`` (``pct`` is ``None`` for a "none" value).

    Notes
    -----
    No side effects. A row's request type is the one of the last heading
    above it. A table whose column header says "standard and expedited
    requests" (Virginia's extension table) or that sits under "Prior
    Authorizations Extended and Approved" (Ohio MMP) is a ``"total"`` row.
    A row's text runs until the next row or heading; its label is the words
    before its numbers plus the words right after them (OhioRISE puts
    "Only After Appeal" after the numbers).
    """
    headings = [
        h for h in AETNA_HEADING.finditer(metrics)
        if h["combined"] or h["prefix"] or h["suffix"]
    ]
    starts = list(AETNA_ROW_START.finditer(metrics))
    boundaries = sorted([h.start() for h in headings] + [s.start() for s in starts])

    rows = []
    previous_end = 0
    for start in starts:
        end = next((b for b in boundaries if b > start.start()), len(metrics))
        heading = next((h for h in reversed(headings) if h.start() < start.start()), None)
        if heading is None:
            previous_end = end
            continue
        if heading["combined"]:
            request_type = "total"
        else:
            request_type = "standard" if heading["type"].startswith("Standard") else "expedited"
        preamble = metrics[max(previous_end, heading.end()):start.start()].lower()
        if "standard and" in preamble and "expedited" in preamble:
            request_type = "total"

        row = metrics[start.start():end]
        values = AETNA_THREE_VALUES.search(row) or AETNA_PCT_ONLY.search(row)
        if values is None:
            before, after, numbers = row, "", {}
        else:
            before, after, numbers = row[:values.start()], row[values.end():], values.groupdict()
        stop = AETNA_LABEL_STOP.search(after)
        label = before + " " + (after[:stop.start()] if stop else after)

        kind = aetna_row_kind(label, bool(heading["prefix"] and "Appeals" in heading["prefix"]))
        rows.append((
            request_type,
            kind,
            start.group(1).lower(),
            parse_number(numbers.get("count")),
            parse_number(numbers.get("out_of")),
            parse_number(numbers.get("pct")),
        ))
        previous_end = start.start() + (values.end() if values else len(row))
    return rows


def aetna_times(segment):
    """
    Read mean and median days from the time table of an Aetna report.

    Parameters
    ----------
    segment : str
        Flattened report text from the "Time Between Receiving" heading on.

    Returns
    -------
    dict
        ``{"standard": (mean, median), "expedited": (mean, median)}`` in days;
        a request type is left out if its row is not found.

    Notes
    -----
    No side effects. Two layouts are read: numbers with units right after the
    row name ("Standard ... 3.40 days 3.0 days", "Expedited PA Requests TAT -
    hours 28.92 hours 23.0 hours"), and OhioRISE's bare numbers under
    "(Days)" column headers ("Expedited 1 1 Standard 4 3"). Hours become days.
    """
    times = {}
    bare_unit = "hours" if re.search(r"\(Hours\)", segment, re.IGNORECASE) else "days"
    for request_type, word in (("standard", "Standard"), ("expedited", "Expedited")):
        position = segment.find(word)
        if position < 0:
            continue
        window = segment[position:position + 250]
        with_units = AETNA_TIME_UNITS.search(window)
        bare = re.match(rf"{word} ({NUMBER}) ({NUMBER})(?! ?%)", window)
        if bare:
            times[request_type] = (to_days(bare.group(1), bare_unit),
                                   to_days(bare.group(2), bare_unit))
        elif with_units:
            times[request_type] = (to_days(with_units["mean"], with_units["mean_unit"]),
                                   to_days(with_units["median"], with_units["median_unit"]))
    return times


def parse_aetna_text(text, source_file=None):
    """
    Turn the text of one Aetna Better Health report into output records.

    Parameters
    ----------
    text : str
        Text of the report (all pages joined).
    source_file : str, optional
        File name, stored in ``source_file`` and also used to find the plan,
        state and line of business when the text does not say.

    Returns
    -------
    list of dict
        Three records keyed by :data:`COLUMNS`: ``standard``, ``expedited``
        and ``total``. The ``total`` row holds ``total_requests`` (from "Total
        Prior Authorizations Processed" when printed, otherwise standard +
        expedited) and any extension metric reported for all requests
        together.

    Raises
    ------
    ValueError
        If the standard or expedited approved / denied percentages are
        missing.

    Notes
    -----
    No side effects. Times in hours are converted to days. When a value is
    reported twice for the same cell, the first one is kept.
    """
    flat = join_split_thousands(" ".join(text.replace("®", " ").split()))
    plan_name, state = aetna_plan_and_state(flat, source_file)
    period = aetna_period(flat)

    records = {
        request_type: empty_record(
            insurer=AETNA,
            state=state,
            plan_name=plan_name,
            lob=aetna_lob(text, plan_name, source_file),
            request_type=request_type,
            period_start=period[0],
            period_end=period[1],
            source_file=source_file,
        )
        for request_type in REQUEST_TYPES
    }

    time_heading = re.search(r"Time Between Receiving", flat, re.IGNORECASE)
    metrics = flat[:time_heading.start()] if time_heading else flat

    for request_type, kind, decision, count, out_of, pct in aetna_rows(metrics):
        columns = AETNA_COLUMNS[(kind, decision)]
        if columns is None:
            continue
        record = records[request_type]
        for column, value in zip(columns, (count, out_of, pct)):
            if record[column] is None:
                record[column] = value

    if time_heading:
        for request_type, (mean, median) in aetna_times(flat[time_heading.start():]).items():
            records[request_type]["mean_days"] = mean
            records[request_type]["median_days"] = median

    for request_type in ("standard", "expedited"):
        for column in ("approved_pct", "denied_pct"):
            if records[request_type][column] is None:
                raise ValueError(f"Aetna report is missing {request_type} {column}")

    total = AETNA_TOTAL.search(flat)
    standard = records["standard"]["total_requests"]
    expedited = records["expedited"]["total_requests"]
    if total:
        records["total"]["total_requests"] = parse_number(total.group(1))
    elif standard is not None and expedited is not None:
        records["total"]["total_requests"] = standard + expedited
    return [records[t] for t in REQUEST_TYPES]


def parse_aetna_pdf(path):
    """
    Read one Aetna Better Health Medicaid/CHIP report PDF.

    Parameters
    ----------
    path : str or pathlib.Path
        Path to a file such as ``2025_ABHTX_CMS_Web_Metrics-Provider.pdf``.

    Returns
    -------
    list of dict
        Records keyed by :data:`COLUMNS` (see :func:`parse_aetna_text`).

    Raises
    ------
    FileNotFoundError
        If ``path`` does not exist.
    ValueError
        If the PDF is not a readable Aetna Better Health report.

    Notes
    -----
    Side effect: opens and reads the PDF file.
    """
    with pdfplumber.open(path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    return parse_aetna_text(text, source_file=Path(path).name)


# ---------------------------------------------------------------------------
# one entry point for all insurers
# ---------------------------------------------------------------------------


def parse_pdf(path):
    """
    Read one Medicaid report PDF from any of the supported insurers.

    The first page's text decides the layout (see :func:`detect_insurer`), so
    the caller does not need to say which insurer a file came from.

    Parameters
    ----------
    path : str or pathlib.Path
        Path to a UHC report, an Elevance scorecard or an Aetna Better
        Health report.

    Returns
    -------
    list of dict
        Records keyed by :data:`COLUMNS`.

    Raises
    ------
    FileNotFoundError
        If ``path`` does not exist.
    ValueError
        If the layout is not recognised or the file cannot be parsed.

    Notes
    -----
    Side effect: opens and reads the PDF file (twice for UHC files: once to
    detect the layout, once to parse it).
    """
    with pdfplumber.open(path) as pdf:
        first_page = (pdf.pages[0].extract_text() or "") if pdf.pages else ""
    insurer = detect_insurer(first_page)
    if insurer == ELEVANCE:
        return parse_elevance_pdf(path)
    if insurer == AETNA:
        return parse_aetna_pdf(path)
    return parse_uhc_pdf(path)


def is_spanish_copy(path):
    """
    Tell whether a file name marks a Spanish-language copy of a report.

    Parameters
    ----------
    path : str or pathlib.Path
        File path or name.

    Returns
    -------
    bool
        ``True`` for names like ``ny_medicaid_priorauthsmetrics_SP.pdf`` or
        ``report-es.pdf``.

    Notes
    -----
    No side effects.
    """
    return Path(path).stem.lower().endswith(SPANISH_SUFFIXES)


def parse_files(paths):
    """
    Read several report PDFs (from any insurer) into one list of records.

    Parameters
    ----------
    paths : iterable of str or pathlib.Path
        PDF files to read. Spanish copies and reports that are not about
        Medicaid (e.g. a Medicare Advantage scorecard) are skipped.

    Returns
    -------
    list of dict
        All records, keyed by :data:`COLUMNS`, in the order of ``paths``.

    Raises
    ------
    ValueError
        If any file cannot be parsed; the message names the file.

    Notes
    -----
    Side effect: opens and reads every file.
    """
    records = []
    for path in paths:
        if is_spanish_copy(path):
            continue
        try:
            records.extend(parse_pdf(path))
        except NotMedicaidError:
            continue
        except ValueError as err:
            raise ValueError(f"{Path(path).name}: {err}") from err
    return records


def parse_folder(folder):
    """
    Read every PDF in a folder and its subfolders into one list of records.

    Parameters
    ----------
    folder : str or pathlib.Path
        Folder holding UHC, Elevance and/or Aetna Medicaid report PDFs, e.g.
        a folder with ``CVS_by_state/`` and ``Elevance_by_state/`` inside.

    Returns
    -------
    list of dict
        All records, keyed by :data:`COLUMNS`, files read in path order.

    Raises
    ------
    FileNotFoundError
        If ``folder`` does not exist.
    ValueError
        If any file cannot be parsed.

    Notes
    -----
    Side effect: walks the folder tree and reads every ``*.pdf`` file in it
    (see :func:`parse_files` for which files are skipped). Files are only
    read, never changed.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(folder)
    return parse_files(sorted(folder.rglob("*.pdf")))


def to_dataframe(records):
    """
    Put records into one pandas DataFrame with a fixed column order.

    Parameters
    ----------
    records : list of dict
        Records from any of the parse functions in this module.

    Returns
    -------
    pandas.DataFrame
        One row per (insurer, plan, request type), columns in the order of
        :data:`COLUMNS`. Number columns are floats; missing values are
        ``NaN``.

    Notes
    -----
    No side effects (the input list is not changed).
    """
    df = pd.DataFrame(records, columns=COLUMNS)
    numeric = COLUMNS[COLUMNS.index("total_requests"):COLUMNS.index("period_start")]
    df[numeric] = df[numeric].astype(float)
    return df
