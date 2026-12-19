
AuthAndEffect is our course project for CSE 583 at the University of Washington. Our goal is to make the prior authorization data that insurers are now required to publish easier to compare and analyze.


**Disclosure:** None of the three of us are experts in this specific topic, and this was our first software engineering project. We found this real world problem interesting to solve, and we are very proud of the result!


# Project Overview
In January 2024, the Centers for Medicare & Medicaid Services (CMS) released the Interoperability and Prior Authorization Final Rule [(CMS-0057-F)](https://www.cms.gov/initiatives/burden-reduction/overview/interoperability/policies-regulations/cms-interoperability-prior-authorization-final-rule-cms-0057-f). The rule requires impacted payers, including Medicare Advantage organizations and state Medicaid and Children's Health Insurance Program (CHIP) programs, to publicly post prior authorization metrics such as approvals, denials, and decision times. The first reports, covering calendar year 2025, were due by March 31, 2026. Some states have their own reporting requirements, but this project covers only the CMS requirements.

The rule is meant to increase transparency, but in practice the data is hard to use.
CMS provides an [overview and template document](https://www.cms.gov/files/document/prior-authorization-metrics-reporting-overview-template.pdf-1) that describes the "encouraged" level of detail and format, but there is no central place to find the reports, and each payer publishes its own layout somewhere on its website. Most are PDFs buried several clicks deep, and the format, definitions, and level of detail vary from one payer to the next. Comparing payers means tracking down each report and cleaning it up by hand.

We built AuthAndEffect to make this data easier to collect, standardize, visualize, and analyze.

# Intended Audience
 
We derived several [use cases](design/use_cases.md) from our [user stories](design/user_stories.md). We picked two of them and identified the components:
- Someone who wants a quick visual comparisonof prior authorization metrics in the state they live in [(Issue#25)](https://github.com/Red-Tape-Cutters/AuthAndEffect/issues/25).
- A researcher or journalist who wants to dig deeper into the publicly available data and run their own statistics [(Issue#27)](https://github.com/Red-Tape-Cutters/AuthAndEffect/issues/27).

We built the two that we considered most important: the PDF parser [(Issue #23)](https://github.com/Red-Tape-Cutters/AuthAndEffect/issues/23) and the visualization [(Issues #10)](https://github.com/Red-Tape-Cutters/AuthAndEffect/issues/10).
 
With this package, you can compare the 2025 prior authorization metrics for your state by choosing a metric and hovering over the state on the map. For a deeper dive, the full results table is also exported as a CSV.
## Data
We focused on three large private insurance companies that offer Medicaid plans: UnitedHealth Group (UnitedHealthcare), Elevance Health (Anthem), and CVS Health (Aetna). We chose them because their report layouts are so different from one another.

We first tried to automate finding and downloading the reports, but it looks like some sites block automated downloads.Therefore, we collected the reports by hand and built a parser for each company's Medicaid layout.

To help you find these reports, we list them on [this page](doc/PA_Medicaid_CHIP_links.md), along with the path to each one. Just to show the inconvenience (so much for "transparency"), here is what it takes to reach a single UnitedHealthcare report: uhc.com → scroll to the footer → Legal → CMS Interoperability & Prior Authorization → scroll to the bottom → pick one of four plan types → a page with an embedded PDF.

All of the 2025 reports are already included in the `data/medicaid` folder, so you can run the examples without downloading anything.

> **Note:** This version has been tested only on the 2025 Medicaid/CHIP reports from UnitedHealthcare, Elevance Health, and CVS Health (Aetna Better Health). Reports from other insurers, or from later years whose layouts may change, have not been tested yet.


# How to install and use the package
Install the package directly from GitHub:
```bash
pip install git+https://github.com/Red-Tape-Cutters/AuthAndEffect.git
```

or 

clone the repository (needed to run the examples)
```bash
git clone https://github.com/Red-Tape-Cutters/AuthAndEffect.git
cd AuthAndEffect
pip install -e .
```
## Getting started
### 1. Download the reports
Use the reports already in `data/medicaid`, or download the ones you want from [`doc/PA_Medicaid_CHIP_links.md`](doc/PA_Medicaid_CHIP_links.md) and put them in one folder. Subfolders are fine, and you can mix insurers in the same folder: each file's insurer is detected automatically. 


### 2. Parse the PDFs into one table
In the examples, the reports are saved in `data/medicaid`
```python
from authandeffect.parser import medicaid

df = medicaid.to_dataframe(medicaid.parse_folder("data/medicaid"))
df.to_csv("results/medicaid_pa_2025.csv", index=False)
```
This gives one row per insurer, plan and request type (standard expedited, total).

### 3. Visualization - Show a metric on the map
You can select the metric that you want to use for your visualization on your map
```python
from authandeffect.visualization import state_map

fig = state_map.plot_state_map(df, metric="denied_pct")
fig.write_html("results/state_map_denied_pct.html")
```
Open the HTML file in a browser and hover over a state to see the plans behind its value.
By default the map uses standard requests. Pass `request_type="expedited"` to map expedited requests instead.

### Full examples
The [`examples/`](examples/) folder has two complete, runnable scripts (make sure to clone the repo and run them from its root folder):
 - [`examples/medicaid_example.py`](examples/medicaid_example.py) parses every PDF in `data/medicaid/` and saves `results/medicaid_pa_2025.csv`.
- [`examples/state_map_example.py`](examples/state_map_example.py) reads that CSV and saves interactive maps of denial rates and decision times.
 
```bash
python examples/medicaid_example.py
python examples/state_map_example.py
```
# Team Members and Contributions

This was a very collaborative project, and we all started with about the same level of software development experience, which made the experience more fun. Everyone contributed to the design and to decisions about the final result. In the end, each of us focused on one part of the project:
- **Xiangyuan (Sean) Su** built the final PDF parser that turns the three insurers' reports into one table.
- **Ruihan Qin** built the interactive state map visualization.
- **Sharareh Koufigar** led the documentation and testing.

# Use of GenAI
We used Anthropic's Claude (through Claude Code and the Claude app) throughout this project. Since none of us came in with strong software development experience, Claude wrote most of the code, and working alongside it was a big part of how we learned.
 
**What was ours:**
- The project idea, the choice of data sources, the user stories, and the use cases
- The overall package design and its functions
- Tests and verifications 
 
**What we used Claude for:**
- Writing most of the package code
- Researching PDF-parsing libraries for our technology review
- Checking the grammar and flow of this README
 ## For Our Graders
Our HW3 tests were based on two separate parsers we built for UnitedHealthcare's and Elevance's Medicare Advantage reports. While working on them, we realized that Medicare Advantage reports had nuances that made them harder to handle, so we switched our focus to Medicaid plans. That's why the parser source code includes `elevance.py` and `uhc.py` (used for HW3) alongside `medicaid.py`, our final parser.

Thank you for such a fun and informative class! Learned a ton (heart emoji)