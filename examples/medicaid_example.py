"""
Example: build one Medicaid prior authorization table from UHC, Elevance and Aetna PDFs.

Before running, download the PDFs listed in ``design/medicaid_data_sources.md``
into ``data/medicaid/`` (subfolders such as ``CVS_by_state/`` are fine). Then run::

    python examples/medicaid_example.py

The script prints the combined table's size, the standard-request denial rate
of every plan, and writes the table to ``data/medicaid_pa_2025.csv``.
"""
from pathlib import Path

from authandeffect.parser import medicaid

DATA = Path("data")


def main():
    """
    Parse every PDF under ``data/medicaid`` and save one CSV.
    Reads the PDFs, prints to the console and writes
    ``data/medicaid_pa_2025.csv``.
    """
    df = medicaid.to_dataframe(medicaid.parse_folder(DATA / "medicaid"))
    print(f"{len(df)} rows from {df['source_file'].nunique()} files")
    print(df.drop_duplicates("plan_name").groupby(["insurer", "lob"]).size())

    standard = df[df["request_type"] == "standard"]
    summary = (
        standard[["insurer", "state", "plan_name", "denied_pct", "median_days"]]
        .sort_values("denied_pct", ascending=False)
    )
    print(summary.to_string(index=False))

    out = Path("results") / "medicaid_pa_2025.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"saved {out}")


if __name__ == "__main__":
    main()