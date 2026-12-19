# AuthAndEffect
This is the course project for our CSE 583 class at UW! None of the three of us are experts in prior authorization or health insurance, but we found this real world problem an interesting one to solve :)

Our goal is to make the prior authorization data that insurers are now required to publish easier to compare and analyze.

## Project Objective
In January 2024, the Centers for Medicare & Medicaid Services (CMS) released the Interoperability and Prior Authorization Final Rule [(CMS-0057-F)](https://www.cms.gov/initiatives/burden-reduction/overview/interoperability/policies-regulations/cms-interoperability-prior-authorization-final-rule-cms-0057-f). The rule requires impacted payers, including Medicare Advantage (MA) organizations and state Medicaid and Children's Health Insurance Program (CHIP) programs, to publicly post prior authorization metrics such as approvals, denials, and decision times. Some states have their own reporting requirements, but this project focuses only on the CMS requirements. The first reports, covering calendar year 2025, were due by March 31, 2026.

CMS provides an [overview and template document](https://www.cms.gov/files/document/prior-authorization-metrics-reporting-overview-template.pdf-1) that describes the "encouraged" reporting level and format, but in reality every insurer posts their reports in vastly different layouts and that makes the comparison challenging and overwhelming! 

The rule is meant to increase transparency, but in practice the data is hard to use. There is currently no central place to find these reports, and each payer publishes theirs in a different layout, somewhere on its website. Most are PDFs buried several clicks deep, and the format, definitions, and level of detail vary from one payer to the next. Comparing payers means tracking down each report and cleaning it up by hand.

We built AuthAndEffect to make this data easier to collect, standardize, visualize, and analyze.

Automating the search and download of these reports turned out not to be practical. Some sites block automated downloads, so a script couldn't reliably fetch the files, and we had no way to verify that we'd found every report. Instead, we focused on three large private insurance companies that offer Medicaid plans and built a parser for their Medicaid reports.

Finding these reports on insurers' websites was confusing enough that we created a [navigation guide](https://github.com/Red-Tape-Cutters/AuthAndEffect/blob/main/doc/PA_Medicaid_CHIP_links.md) showing the path to each one. So much for "transparency": it takes several clicks and a lot of scrolling just to reach a single report. For example: uhc.com → scroll to the footer → Legal → CMS Interoperability & Prior Authorization → scroll to the bottom → pick one of four plan types → a page with an embedded PDF.

## Installing the package

## Example
All of the PDF reports are included in the `data/medicaid` folder, so you don't need to download them by hand. They cover the 2025 data published by the three insurance companies with Medicaid plans: UnitedHealth Group (UnitedHealthcare), Elevance Health (Anthem), and CVS Health (Aetna).

## For Our Graders
Our HW3 tests were based on two separate parsers we built for UnitedHealthcare's and Elevance's Medicare Advantage reports. While working on them, we realized Medicare Advantage plans had some nuances that made them harder to handle, so we switched our focus to Medicaid plans.
That's why the parser source code includes `elevance.py` and `uhc.py` (used for HW3) alongside `medicaid.py`, which is our final parser.

## Intended Audience
We derived several [use cases](https://github.com/Red-Tape-Cutters/AuthAndEffect/blob/main/design/use_cases.md) from our [user stories](https://github.com/Red-Tape-Cutters/AuthAndEffect/blob/main/design/user_stories.md). Because of time constraints, we picked two use cases, identified their components, and built the two components we considered most important. With this package, you can compare the prior authorization metrics reported for 2025 in your state by hovering over it on the generated map and choosing the metrics you want to compare. The results table, exported as a CSV, lets you take a deeper dive into the data.

We focused only on these three major health insurance companies and on the reports covering 2025, which should be the first ones available.

## Team Members
- Xiangyuan (Sean) Su: final parser
- Sharareh Koufigar: documentation
- Ruihan Qin: visualization

## Use of GenAI
We used Anthropic's Claude (through Claude Code and the Claude app) throughout this project. Since none of us came in with strong software development experience, Claude wrote most of the code, and working alongside it was a big part of how we learned.

What was ours:
 The project idea, the choice of data sources, the user stories, and the use cases
The overall package design and the functions
What we used Claude for:
 Writing most of the package code
 Researching PDF-parsing libraries for our technology review