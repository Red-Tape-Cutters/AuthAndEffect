# AuthAndEffect
Our goal is to make the prior authorization data that insurers are now required to publish easier to compare and analyze.

## Project Objective
In January 2024, the Centers for Medicare & Medicaid Services (CMS) released the Interoperability and Prior Authorization final rule (CMS-0057-F). Part of this rule requires certain payers to post prior authorization (PA) metrics on their public websites every year. These payers include Medicare Advantage (MA) organizations, state Medicaid and Children's Health Insurance Program (CHIP) programs, Medicaid managed care plans, CHIP managed care entities, and insurers offering Qualified Health Plans (QHPs) on the federally facilitated exchanges. The first reports, covering calendar year 2025, were due by March 31, 2026.
The rule is meant to increase transparency, but in practice the data is hard to use. There is no central place to find these reports, and each payer publishes them differently. Most are PDFs buried several clicks deep on the insurer's website, and the format, definitions, and level of detail change from one payer to the next. Comparing payers means tracking down each report and cleaning it up by hand.
We built AuthAndEffect to make this data easier to collect, standardize, visualize, and analyze.
A note about us: none of the three of us are experts in health insurance or prior authorization. We picked this project because it's a real problem and a great learning opportunity. If you spot something we got wrong, please open an issue.

## Use Cases



## Team Members
- **[Xiangyuan Su]**
- **[Sharareh Koufigar]**
- **[Ruihan Qin]**


## Use of AI Tools
We used Anthropic's Claude (through Claude Code and the Claude app) throughout this project. Since none of us came in with strong software development experience, Claude wrote most of the code, and working alongside it was a big part of how we learned.

What was ours:
- The project idea, the choice of data sources, the user stories, and the use cases
- The overall package design and the functions

What we used Claude for:
- Writing most of the package code
- Researching PDF-parsing libraries for our technology review