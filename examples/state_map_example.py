"""
Example: draw US maps of Medicaid / CHIP prior authorization metrics by state.

Reads the table made by ``examples/medicaid_example.py``
(``results/medicaid_pa_2025.csv``), so run that first if the CSV is missing.
Then run::

    python examples/state_map_example.py
    open results/state_map_denied_pct.html
    open results/state_map_median_days.html

The script prints the per-state numbers behind each map and saves one
interactive HTML map per metric in ``results/``. Open them in a browser and
hover over a state to see the plans behind its value.
"""
from pathlib import Path

import pandas as pd

from authandeffect.visualization import state_map

RESULTS = Path("results")


def main():
    """
    Make a denial-rate map and a median-decision-time map of standard requests.

    For each of the two metrics, prints the per-state table from
    :func:`authandeffect.visualization.state_map.state_summary` and saves the map from
    :func:`authandeffect.visualization.state_map.plot_state_map` as an interactive HTML
    page.

    Input
    -----
    ``results/medicaid_pa_2025.csv``. It is made by ``examples/medicaid_example.py``.

    Output
    ------
    Prints the two tables to the console and writes
    ``results/state_map_denied_pct.html`` and
    ``results/state_map_median_days.html``, overwriting older copies.
    Returns ``None``.
    """
    df = pd.read_csv(RESULTS / "medicaid_pa_2025.csv")

    # Idaho's single plan reports a 144-day median (as printed in UHC's PDF),
    # so the median-days colours are capped at 15 days to keep other states readable.
    for metric, color_max in (("denied_pct", None), ("median_days", 15)):
        summary = state_map.state_summary(df, metric=metric)
        print(f"\n{state_map.METRICS[metric]} (standard requests, average of plans)")
        print(summary.drop(columns="plans").to_string(index=False))

        fig = state_map.plot_state_map(df, metric=metric, color_max=color_max)
        out = RESULTS / f"state_map_{metric}.html"
        fig.write_html(out, include_plotlyjs="cdn")  # small file; loads Plotly online
        print(f"saved {out}")


if __name__ == "__main__":
    main()
