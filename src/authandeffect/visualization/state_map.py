"""
Draw a US map of Medicaid / CHIP prior authorization metrics by state.


Rates and times are reported by all three insurers for ``standard`` and
``expedited`` requests, but not for ``total`` rows (only UnitedHealthcare fills
those), so the default request type is ``"standard"``.

Typical use::

    import pandas as pd
    from authandeffect.visualization import state_map

    df = pd.read_csv("results/medicaid_pa_2025.csv")
    fig = state_map.plot_state_map(df, metric="denied_pct")
    fig.write_html("results/state_map_denied_pct.html")
"""

import numpy as np
import pandas as pd

METRICS = {
    "denied_pct": "Denial rate (%)",
    "approved_pct": "Approval rate (%)",
    "approved_after_appeal_pct": "Approved after appeal (%)",
    "upheld_pct": "Denials upheld (%)",
    "mean_days": "Mean days to decision",
    "median_days": "Median days to decision",
}
"""dict: Metrics that can be mapped, and the label shown on the map."""

REQUEST_TYPES = ("standard", "expedited", "total")

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana",
    "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}

# One blue, light (low) to dark (high). States without data stay gray.
COLORSCALE = [
    [0.0, "#cce3fd"],
    [0.25, "#84b9f3"],
    [0.5, "#338ced"],
    [0.75, "#1b64be"],
    [1.0, "#0e3d7e"],
]
NO_DATA_COLOR = "#f2f2f2"

SUMMARY_COLUMNS = [
    "state", "state_name", "value", "n_plans", "min", "max", "insurers", "plans",
]

MAX_PLANS_IN_HOVER = 8


def _as_list(value):
    """
    Turn a filter argument into a list, so one name or several both work.

    Lets callers write ``insurers="UnitedHealthcare"`` as well as
    ``insurers=["UnitedHealthcare", "Elevance Health"]``. A plain string has
    to be wrapped rather than passed to ``list()``, which would split it into
    single letters.

    Parameters
    ----------
    value : str, list of str, other iterable of str, or None
        The filter as the caller gave it.

    Returns
    -------
    list of str or None
        ``[value]`` for a single string, a list of the items for any other
        iterable, and ``None`` when ``value`` is ``None`` (meaning "no
        filter").

    Examples
    --------
    >>> _as_list("CHIP")
    ['CHIP']
    >>> _as_list(("Medicaid", "CHIP"))
    ['Medicaid', 'CHIP']
    >>> _as_list(None) is None
    True
    """
    if value is None:
        return None
    return [value] if isinstance(value, str) else list(value)


def state_summary(
    df,
    metric="denied_pct",
    request_type="standard",
    insurers=None,
    lobs=None,
    weighted=False,
):
    """
    Combine all plans in each state into one value of a metric.

    A state usually has several Medicaid / CHIP plans, often from different
    insurers (Texas has seven). This function keeps the rows for one request
    type, applies the optional insurer and line-of-business filters, drops
    plans that don't report the metric, and then reduces each state's plans
    to a single number. That number is what the map colours.

    Parameters
    ----------
    df : pandas.DataFrame
        The long table made by
        :func:`authandeffect.parser.medicaid.to_dataframe`, or read back from
        ``results/medicaid_pa_2025.csv``: one row per (insurer, plan,
        request type). Must contain the columns ``state`` (two-letter code,
        e.g. ``"TX"``), ``insurer``, ``plan_name``, ``lob``,
        ``request_type``, ``total_requests`` and the column named by
        ``metric``. Missing values must be ``NaN``. 
    metric : str, default "denied_pct"
        The column to summarise. One of the keys of :data:`METRICS`:
        ``"denied_pct"``, ``"approved_pct"``, ``"approved_after_appeal_pct"``,
        ``"upheld_pct"``, ``"mean_days"`` or ``"median_days"``.
    request_type : str, default "standard"
        Which rows to use: ``"standard"``, ``"expedited"`` or ``"total"``.
        Only UnitedHealthcare reports rates on its ``"total"`` rows and no
        insurer reports times there, so ``"total"`` maps show UHC only.
    insurers : str or list of str, optional
        Keep only plans from these insurers, using the names in the
        ``insurer`` column: ``"UnitedHealthcare"``, ``"Elevance Health"`` or
        ``"CVS Health (Aetna)"``. ``None`` (default) keeps all insurers.
    lobs : str or list of str, optional
        Keep only these lines of business, using the values in the ``lob``
        column, e.g. ``"Medicaid"``, ``"CHIP"`` or ``"Medicaid & CHIP"``.
        ``None`` (default) keeps all.
    weighted : bool, default False
        How plans in the same state are combined.

        * ``False``: plain average; every plan counts equally. Works for all
          insurers.
        * ``True``: average weighted by each plan's ``total_requests``, so
          large plans count more. Plans without a request count (most
          Elevance plans) are left out.

    Returns
    -------
    pandas.DataFrame
        One row per state that has at least one matching plan, sorted by
        state code, with the columns of :data:`SUMMARY_COLUMNS`:

        * ``state`` (str): two-letter code, e.g. ``"TX"``.
        * ``state_name`` (str): full name, e.g. ``"Texas"``.
        * ``value`` (float): the combined value of ``metric``.
        * ``n_plans`` (int): how many plans went into ``value``.
        * ``min``, ``max`` (float): the lowest and highest plan value, which
          shows how much the plans in the state disagree.
        * ``insurers`` (str): the insurers of those plans, comma-separated.
        * ``plans`` (str): one line per plan, ``"insurer – plan: value"``,
          highest value first and at most :data:`MAX_PLANS_IN_HOVER` lines,
          joined with ``<br>`` for the map's hover text.

    Examples
    --------
    >>> import pandas as pd
    >>> df = pd.read_csv("results/medicaid_pa_2025.csv")
    >>> summary = state_summary(df, metric="denied_pct")

    """
    rows = df[df["request_type"] == request_type]
    insurers, lobs = _as_list(insurers), _as_list(lobs)
    if insurers is not None:
        rows = rows[rows["insurer"].isin(insurers)]
    if lobs is not None:
        rows = rows[rows["lob"].isin(lobs)]
    rows = rows.dropna(subset=["state", metric])
    if weighted:
        rows = rows[rows["total_requests"] > 0]  # NaN compares False, so it is dropped

    summary = []
    for state, plans in rows.groupby("state", sort=True):
        values = plans[metric]
        if weighted:
            value = np.average(values, weights=plans["total_requests"])
        else:
            value = values.mean()
        plans = plans.sort_values(metric, ascending=False)
        lines = [
            f"{p.insurer} – {p.plan_name}: {getattr(p, metric):g}"
            for p in plans.itertuples()
        ]
        if len(lines) > MAX_PLANS_IN_HOVER:
            extra = len(lines) - MAX_PLANS_IN_HOVER
            lines = lines[:MAX_PLANS_IN_HOVER] + [f"… and {extra} more"]
        summary.append({
            "state": state,
            "state_name": STATE_NAMES.get(state, state),
            "value": float(value),
            "n_plans": len(plans),
            "min": float(values.min()),
            "max": float(values.max()),
            "insurers": ", ".join(sorted(plans["insurer"].unique())),
            "plans": "<br>".join(lines),
        })
    return pd.DataFrame(summary, columns=SUMMARY_COLUMNS)


def plot_state_map(
    df,
    metric="denied_pct",
    request_type="standard",
    insurers=None,
    lobs=None,
    weighted=False,
    title=None,
    color_max=None,
):
    """
    Draw an interactive US map that colours each state by one metric.

    Calls :func:`state_summary` to get one value per state, then draws a
    choropleth map with Plotly: light blue for low values, dark blue for
    high values, and light gray for states where no matching plan reports
    the metric. Hovering over a state shows its full name, its value, how
    many plans it combines, their range, and the value of each plan. The
    title and subtitle state the metric, the request type, how plans were
    combined, and any filters.

    Parameters
    ----------
    df : pandas.DataFrame
        The long Medicaid table.
    metric : str, default "denied_pct"
        The metric to map, one of the keys of :data:`METRICS`. 
    request_type : str, default "standard"
        ``"standard"``, ``"expedited"`` or ``"total"``.
    insurers : str or list of str, optional
        Map only these insurers. Shown in the subtitle.
    lobs : str or list of str, optional
        Map only these lines of business. Shown in the subtitle.
    weighted : bool, default False
        Plain average of plans (``False``) or average weighted by number of
        requests (``True``).
    title : str, optional
        Replaces the default title,
        ``"Medicaid / CHIP prior authorization: <metric label>"``. 
    color_max : float, optional
        Top of the colour scale. States above it get the darkest colour, but
        their hover text still shows their real value, and the colour bar
        title says the scale is capped. Use it when one outlier would leave
        every other state pale.

    Returns
    -------
    plotly.graph_objects.Figure
        The map. Nothing is shown or saved by this function: call
        ``fig.show()`` to open it, or ``fig.write_html("map.html")`` to save
        an interactive page. 

    Raises
    ------
    ValueError
        If no plan in ``df`` matches the request type and filters (there
        would be nothing to draw).

    Notes
    -----
    Displaying the map needs an internet connection, because Plotly loads
    the US state outlines online.

    Examples
    --------
    >>> import pandas as pd
    >>> df = pd.read_csv("results/medicaid_pa_2025.csv")
    >>> fig = plot_state_map(df, metric="median_days", color_max=15)
    >>> fig.write_html("results/state_map_median_days.html",
    ...                include_plotlyjs="cdn")  
    """
    import plotly.graph_objects as go  # only needed for drawing

    summary = state_summary(df, metric, request_type, insurers, lobs, weighted)
    if summary.empty:
        raise ValueError(
            f"no plans report {metric!r} for request_type={request_type!r} "
            "with these filters"
        )

    label = METRICS[metric]
    how = "weighted by number of requests" if weighted else "average of plans"
    unit = "" if metric.endswith("days") else "%"
    colorbar_title = label
    if color_max is not None and summary["value"].max() > color_max:
        colorbar_title += f"<br>(scale capped at {color_max:g})"
    customdata = summary[["state_name", "n_plans", "min", "max", "plans"]]

    fig = go.Figure(go.Choropleth(
        locations=summary["state"],
        z=summary["value"],
        locationmode="USA-states",
        colorscale=COLORSCALE,
        zmin=summary["value"].min() if color_max is not None else None,
        zmax=color_max,
        marker_line_color="white",
        marker_line_width=1,
        colorbar_title_text=colorbar_title,
        customdata=customdata,
        hovertemplate=(
            "<b>%{customdata[0]}</b><br>"
            f"{label}: %{{z:.1f}}{unit} ({how})<br>"
            "%{customdata[1]} plan(s), range %{customdata[2]:g}–%{customdata[3]:g}"
            "<br><br>%{customdata[4]}<extra></extra>"
        ),
    ))

    filters = []
    if insurers is not None:
        filters.append(", ".join(_as_list(insurers)))
    if lobs is not None:
        filters.append(", ".join(_as_list(lobs)))
    subtitle = f"{request_type.capitalize()} requests, {how}"
    if filters:
        subtitle += " · " + " · ".join(filters)

    fig.update_layout(
        title={
            "text": title or f"Medicaid / CHIP prior authorization: {label}",
            "subtitle": {"text": subtitle + " · gray = no data"},
        },
        geo={
            "scope": "usa",
            "projection_type": "albers usa",
            "showlakes": False,
            "landcolor": NO_DATA_COLOR,
            "subunitcolor": "white",
            "bgcolor": "white",
        },
        paper_bgcolor="white",
        font={"family": "Arial, sans-serif", "color": "#333333"},
        margin={"l": 10, "r": 10, "t": 80, "b": 10},
    )
    return fig
