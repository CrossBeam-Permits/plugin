# Laguna Beach — document / forms index

Every City document link is `https://www.lagunabeachcity.net/home/showpublisheddocument/{id}/{ticks}`.
The **ticks** segment is a version stamp: if a document is republished, the ticks
change while the id stays the same. That is our free PDF change-detection signal —
the City source document (not included in this plugin) records `{id: {ticks, title, url}}`
for all **138** document links found across the Community Development section.

**When giving a resident a link, give the id-and-ticks URL from this file.** A
bare the `id` skills in this plugin (no ticks) also resolves but won't tell you
whether the document has been revised.

All entries below are `as of 2026-08-09` (the extraction date); the page each was
found on carries its own `lastmod` in `baseline.json`.

## The one everyone asks for

| Document | id / ticks | URL |
|---|---|---|
| **Master Fee Schedule** (the PDF's own footer says "Update: May 12, 2026") | 26193 / 639184240951470000 | https://www.lagunabeachcity.net/home/showpublisheddocument/26193/639184240951470000 |

## Applications and submittal guides

| Document | id / ticks |
|---|---|
| Planning Application (form + checklist) | 23183 / 639053636283370000 |
| Public Permit Portal registration guide (CivicAccessRegistrationGuide.pdf) | 20625 / 638678768735230000 |
| Public Permit Portal registration guide — Real Property variant | 22619 / 638858590567600000 |
| Real Property Report submittal guide (RPRSubmittalGuide.pdf) | 22621 / 638858614092300000 |
| ADU/JADU Frequently Asked Questions | 20356 / 638651045595800000 |
| ADU/JADU Application Process Flowchart | 20358 / 638651045605800000 |

The 25 planning **application** forms (ADU, CDP, CUP, Design Review, Lot Line
Adjustment, Reasonable Accommodation, Revocable Encroachment, SB 9, SB 330,
Short-Term Lodging AUP, Sign Permit, Temporary Use Permit, Tentative Parcel/Tract
Map, Variance, Zone Clearance, Floodplain Development, Historic Register
Placement, Wireless Facility, Artist Occupancy Permit, Planning Commission
Concept Review, Start Home Revitalization Act (SB684), General Plan Amendment,
Zoning Ordinance Amendment (added 2026-10-14), and both Appeals forms) are listed with their links in planning-applications.md.

## Building Division applications and forms

The Building Division's own forms page lists these 12 on its "Application & Forms" tab.
Its "Handouts" tab is listed in the next section.
[source: https://www.lagunabeachcity.net/government/departments/community-development/building-permits/applications-forms, as of 2026-11-03]

| Document | id / ticks |
|---|---|
| Permit Application - Building | 26986 / 639235139904170000 |
| Permit Application - Electrical, Mechanical, & Plumbing | 26988 / 639235144050430000 |
| Building Plan Revision (posted 2026-10-13) | 23603 / 639274900407100000 |
| Change of Design Professional | 5105 / 639081581138170000 |
| Owner/Builder Permit - Property Owner's Package for Permit Issuance | 26990 / 639235153657800000 |
| AM&M - Building and Fire Alternative Materials, Design & Methods Request | 26994 / 639235205639130000 |
| SCAQMD Rule 1403 Asbestos/Demolition Notification | 26992 / 639235201904370000 |
| Smoke Detector & Carbon Monoxide Self Certification | 5131 / 637381783557400000 |
| Special Inspector Application | 5133 / 639153871268070000 |
| Structural Observation Report | 5141 / 637908999656070000 |
| Plan Duplication Request Form | 5153 / 637636661850230000 |
| Walls & Fences - Survey Requirements Waiver Request | 5155 / 638397885224870000 |

**Building Plan Revision** is the only revision form on the page, and it is the form
the portal's **Revision Form** attachment slot wants. The slot (required on the Building Revision work classes since late October 2026, and on
the trade ones since they were added in November) linked only this page at the previous
portal read; it now links the form itself, document 23603. The form asks for the permit and revision
numbers, the address, a contact, a brief description of the overall change and any
increased valuation, and a sheet-by-sheet list of changes, which must also be identified
on the plans. [source: https://lagunabeachca-energovweb.tylerhost.net/apps/SelfService (Revision Form slot descriptions read through the portal's public API), as of 2026-11-24]
[source: https://www.lagunabeachcity.net/home/showpublisheddocument/23603/639274900407100000, as of 2026-11-24]

## Building Division handouts

The "Handouts" tab on the same Building forms page lists these 18. The tab is drawn by
JavaScript, so it was read with the browser pass.
[source: https://www.lagunabeachcity.net/government/departments/community-development/building-permits/applications-forms, Handouts tab, as of 2026-11-05]

| Document | id / ticks |
|---|---|
| Block Wall - Standard CMU Detail | 5099 / 637381783505200000 |
| Building Submittal Requirements Prior to Permit Issuance | 10228 / 638784320997170000 |
| Building Plan Review Services (2021; still lists alternate-Friday closures and the old 2019 code cycle) | 5101 / 637553869291330000 |
| Building Plan Check Submittal Requirements (New-Additions-Major Remodel) | 5103 / 639131379244970000 |
| Electric Vehicle Charger Installation Guidelines | 5109 / 637381783520130000 |
| Electric Vehicle Charging (Code Compliance Checklist) | 5111 / 637381783523470000 |
| Electric Vehicle Charging (Code Compliance Checklist) Non-Residential | 11683 / 637889197027530000 |
| Electric Vehicle Charging (Code Compliance Checklist) Multi-Family Dwellings | 11685 / 637889198181070000 |
| Fire Hydrant Flow Form - LB Building Division (R3: homes, duplexes, ADUs; the water purveyor fills Section B) | 11178 / 637848381999430000 |
| Geotechnical Report Requirements | 15836 / 638247580851900000 |
| Public Works Forward Lateral Sewer Video Inspection Program (posted 2026-10-23) | 27700 / 639283494542630000 |
| Residential Bathroom Remodel | 5125 / 639131379645500000 |
| Residential Kitchen Remodel | 5127 / 639131379932030000 |
| Residential Room Alteration-Remodel Submittal Checklist | 5129 / 639131380451600000 |
| Special Inspector Manual | 5135 / 637381783564770000 |
| Unreasonable Hardship Exception to Disabled Access Requirements | 5145 / 639131380965030000 |
| Water Quality Checklist - Non-Priority Development | 5149 / 637381783981130000 |
| Water Quality Notes | 5151 / 637381783984300000 |

**Building Plan Review Services** is a 2021 handout. Its counter hours (Monday to Friday,
closed alternate Fridays) are out of date: use `../../city-reference/references/contacts-hours.md` for current hours.
**Forward Lateral** is how the sewer video gets to the City; the cleanout skill has the
process and the reimbursement rule.

## Planning handouts — the full inventory

32 documents in 10 categories, recovered 2026-08-09. All ids resolve as
`https://www.lagunabeachcity.net/home/showpublisheddocument/{id}/{ticks}`.
[source: https://www.lagunabeachcity.net/government/departments/community-development/planning-zoning/applications-handouts, as of 2026-08-09]

**Zoning Plan Check and Design Review** — ADU Estimated Rental Amount 19545/638582740289930000 · Administrative Design Review Meeting: How to Participate 8856/638536224876170000 · Consultant List 20784/638696036245970000 · Design Review Board Meeting: How to Participate 18029/638536236641930000 · Early Neighbor Communications Best Practices 22727/638868925251170000 · Early Neighbor Outreach Report Template 22771/638870738565600000 · Good Neighbor Lighting 18948/638536242066570000 · **Major Remodel handout 23171/639264703759000000 (reissued "Updated October 2026"; first seen 2026-10-09)** · Mechanical Equipment Guide 9959/638586590648770000 · Project Summary Table Template 8922/637756216143570000 · Site Survey Requirements 8926/637515917960370000 · Staking a Design Review Project 8928/638581189502000000 · Three Arch Bay Development Application Process 11971/638070664305670000 · Zoning Plan Check Table 28126/639322338329670000 (the City's Planning submittal-requirements matrix, retitled "Submittal Requirements for Planning Review", "Updated December 2026"; it replaced the 2022 table, 10220, on this page by 2026-12-17. Same matrix the portal shows on the Residential Planning Entitlements application; `submit-residential-planning-entitlements.md` describes what changed)

**Coastal Development** — Bluff Edge Determinations 10222/639292482707359202 · **Storm Damage Response and Recovery 27636/639280132862470000** (quick guide, "Updated October 2026"; first seen 2026-10-30): emergency coastal development permits for storm, surf or erosion damage, with the City and Coastal Commission contacts

**Application Guides** — Guidelines for Site Selection and Visual Impact and Screening of Telecommunication Facilities 8896/638533543228170000 · Variance 8930/637515917987400000

**Sensitive Resources** — Habitat Restoration 8902/638533543846730000 · Protection of Nesting Birds during Construction and Tree Trimming 8924/637515913447570000

**Historic Resources** — Heritage Committee Review Submittal Requirements 5337/637783599052400000 · Historic Assessment Submittal Requirements 5343/638533545152200000 · Historic Plan Review Submittal Requirements 8904/638533545563670000

**Landscaping** — Landscape Plan Submittal Checklist 5351/637532140770130000 · List of Protective Coverings and Mulches 8918/637587528082300000 · WELO Guidelines 14292/638121479497500000 · WELO Requirements Information Guide 14294/638121479980870000

**Noticing** — Listing Services 21416/638761755907500000

**Flood Zone** — Floodplain Regulations, Development, and Vegetation 8900/638533542509430000 · National Flood Insurance Program Elevation Certificate & Instructions 5359/637381794365330000

**Other Handouts** — Art in Public Places 8864/638533535827400000 · Non-Building Sites 18617/638847067307700000

**CEQA** — the City links the State OPR site directly, https://opr.ca.gov/ceqa/ (not a City document).

## Views and trees forms

Information Guide about the Hedge Height Claim Process 26794/639220321046400000 ·
Application to file a Hedge Height Claim 26796/639220323582270000 · Heritage Tree
Application 8710/637921037339300000 · Heritage Tree List (revised 10-18-2022)
274/638029007641470000. The City replaced both hedge height documents on
2026-08-11 (guide 8700 → 26794, "Revised 8-2026"; application 24628 → 26796,
"Revised 08/2026"); we first saw this on 2026-10-09.
[source: https://www.lagunabeachcity.net/government/departments/community-development/views-and-trees, as of 2026-10-09]

## Documents published without a version stamp

**5 of the 223** registered documents have no ticks, so a revision by the City
is undetectable: 24792 (unpermitted short-term lodging handout), 26656 / 26720
(hearing and CEQA notices), and 8866 / 5152 (published under the legacy
`showdocument?id=` URL shape).
Six current planning applications were on this list until our 2026-09-29
check. On that date the Applications tab linked all six with ticks, and two had
been replaced: ADU 26710 → 27032 (built September 1, 2026) and SB 9 26708 →
26958 (published August 25, 2026). Current links are in
planning-applications.md.
[source: https://www.lagunabeachcity.net/government/departments/community-development/planning-zoning/applications-handouts, as of 2026-09-29]
Document 26722 was on this list. The City republished it with ticks
639216233473230000, so it is no longer unstamped. [source:
https://www.lagunabeachcity.net/government/departments/community-development/planning/ceqa,
as of 2026-08-12]

Tell residents to download these fresh rather than reuse a saved copy.

## ⚠️ Stale fee-schedule links on the City's own site

The current fee schedule is the **Master Fee Schedule**, document **26193**
(ticks 639184240951470000, footer "Update: May 12, 2026"). Two older documents
are still linked from City pages and must not be given to a resident:

- Document **11849** (ticks 637921077702793970) — linked from the FAQ answer
  "How do I submit a planning application?". Its ticks are substantially older
  than either replacement.
- Document **23425** — the **Community Development Department Fees** PDF (footer
  "last update: June 24, 2025") — linked from the Community Development pages as
  of 2026-08-09. It predates the FY 2026/27 adjustment, so every figure in it is
  low.

**Always give 26193.** Both stale links are worth reporting to the City as a
broken-link fix.
[source: https://www.lagunabeachcity.net/government/departments/community-development/frequently-asked-questions, as of 2026-08-09]

## Handouts and brochures

| Document | id / ticks |
|---|---|
| City regulations about construction | 218 / 637360372607900000 |
| Leaf Blower Handout | 8840 / 637513492123130000 |
| Leaf Blower Handout (the one the Code Enforcement FAQ links; not yet read) | 18647 / 638506679000070000 |
| Real Property Maintenance | 8842 / 637513493472130000 |
| Code Enforcement Brochure | 12308 / 637952189186430000 |
| Sign Brochure | 12310 / 637952216925200000 |
| Unpermitted short-term lodging | 24792 *(no ticks published)* |
| Code Enforcement Policies and Procedures | *legacy `showdocument?id=10623` form* |

## Plans, guidelines, and long-range documents

| Document | id / ticks |
|---|---|
| Design Guidelines | 12989 / 638001331177400000 |
| Design Review Guidelines (guide to residential development) | 8942 / 637515926870930000 |
| Downtown Specific Plan (2022) | 12891 / 637994406963970000 |
| Diamond–Crestview Specific Plan | 260 / 637360447937670000 |
| Laguna Canyon Annexation Area Specific Plan | 10212 / 637756186678400000 |
| Sarah Thurston Park Specific Plan | 10214 / 637756186701370000 |
| Treasure Island Specific Plan | 268 / 637652693791530000 |
| Treasure Island Land Use Plan, Policies & Implementing Actions Program | 21924 / 638803905223230000 |
| Landscape and Scenic Highways Resource Document | 10216 / 637756186736200000 |
| Enhanced Mobility & Complete Streets Transition Plan (2015) | 8188 / 637407054674070000 |
| Vision Laguna 2030 | 8940 / 637515925308570000 |
| Infill Housing Provisions | 22665 / 638863911552000000 |

The Arch Beach Heights Specific Plan is hosted on eCode360 rather than the
document center: https://ecode360.com/42900648

## Department newsletters

| Document | id / ticks |
|---|---|
| Community Development Update — December 23, 2025 | 24898 / 639065101690300000 |
| Community Development Update — August 20, 2025 | 24900 / 639065102117270000 |

## Live / rotating documents — do NOT hard-link

These change identity frequently. Send the resident to the page, not the PDF.

- **Today's Inspection Schedule** — was `showdocument?id=26115&t=639177961554100000` on 2026-08-09; regenerated daily. Link the Building & Permits page instead.
- **Monthly reports of issued permits** — 27 documents across the 2024/2025/2026 folders (as of 2026-09-29), listed in full in building-permits.md. Individually stable, but the folders gain a document each month, so re-check rather than assuming the list is complete.
- **Where Short-Term Lodging is Allowed** map (`showdocument?id=9104&t=637533873829570000`) and the **Short-Term Lodging TOT & LBTMD Return** (`showdocument?id=26149&t=639179752288705591`) use the legacy `showdocument?id=&t=` URL form.

## CEQA document set

The CEQA page alone accounts for **73 of the 138** registered documents — Notices
of Exemption, Determination, Intent, Availability, Preparation, and Completion,
Draft and Final Initial Studies / Negative Declarations, appendices, and
mitigation monitoring programs, mostly with generic repeated titles. They are all
recorded in `baseline.json` by id and ticks for change detection, but they are
project artifacts rather than resident-facing forms. Route residents to
https://www.lagunabeachcity.net/government/departments/community-development/planning/ceqa
rather than enumerating them.
[source: https://www.lagunabeachcity.net/government/departments/community-development/planning/ceqa, as of 2026-08-06]
