"""
Parse UnitedHealthcare's CMS prior authorization report
"""

ROW_KEYS = [
    "contract", "type", "total_cases",
    "approved", "approved_pct",
    "not_approved", "not_approved_pct",
    "appeals_approved", "appeals_approved_pct",
    "upheld", "upheld_pct",
    "mean_days", "median_days",
]

ROW_TYPES = {"Expedited", "Standard", "Total"}
MISSING = {"", "N/A", "NaN"}


def parse_number(cell):
    """
    Turn one table cell into a float.
    """
    if cell is None:
        return None
    text = cell.strip().replace(",", "").rstrip("%").strip()
    if text in MISSING:
        return None
    return float(text)


def parse_row(cells):
    """
    Turn the 13 text cells of one table row into a dict keyed by ROW_KEYS.

    The first two cells (contract and type) stay as text; the rest become
    numbers via parse_number.
    """
    if len(cells) != len(ROW_KEYS):
        raise ValueError(f"expected {len(ROW_KEYS)} cells, got {len(cells)}: {cells}")

    row = {"contract": cells[0], "type": cells[1]}
    for key, cell in zip(ROW_KEYS[2:], cells[2:]):
        row[key] = parse_number(cell)
    return row



def parse_pdf(path):
    """
    Read every table in the PDF and return a list of row dicts.
    """
    import pdfplumber  # imported here so the rest of the module works without it

    rows = []
    current_contract = None
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for cells in table:
                    if len(cells) != len(ROW_KEYS) or cells[1] not in ROW_TYPES:
                        continue  # header rows, or a table we don't recognise
                    if cells[0]:
                        current_contract = cells[0].strip()
                    rows.append(parse_row([current_contract] + cells[1:]))
    return rows


def to_dataframe(rows):
    """Convert parsed rows to a pandas DataFrame."""
    import pandas as pd

    df = pd.DataFrame(rows, columns=ROW_KEYS)
    return df
