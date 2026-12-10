---
title: "CDP Application, Review, and Required Findings"
category: "CDP Process"
relevance: "How CDPs are processed, what findings must be made, permit conditions"
key_code_sections:
  - "PRC §30600 — Who issues CDPs (Commission vs local government)"
  - "PRC §30604 — Required findings for CDP issuance (pre- and post-LCP)"
  - "PRC §30620 — Application procedures"
  - "PRC §30621(a) — Hearing set no later than 49 working days after filing"
  - "PRC §30622 — Commission action within 21 days after hearing"
  - "PRC §30624 — Administrative/emergency permits"
  - "PRC §30624.9 — Minor development waiver of public hearing"
  - "14 CCR §13053.5 — Application form and minimum info requirements"
  - "14 CCR §13055 — Filing fees"
  - "14 CCR §13056 — Filing determination"
  - "14 CCR §13096 — Commission findings requirements"
  - "14 CCR §13156(g) — Commencement time on a Commission permit (2 years; 5 years for 100% affordable housing)"
  - "Gov. Code §66329(a)-(c) — ADU CDP: 60-day decision, no hearing, concurrent with the ADU; Commission path without a certified LCP; no Commission appeal of the local decision"
---

# CDP Application and Review Process

## Who Issues the CDP?

### Pre-LCP Certification (§30600(b)-(c))
- **Local government option:** May establish procedures to issue CDPs within its coastal-zone jurisdiction under §30600(b).
- **Delegated local authority:** Section 30600.5 can delegate permit issuance after certification of a land use plan but before the complete LCP takes effect. Under §30600.5(c), the local government—or Commission on appeal—uses conformity with the certified land use plan; local action is appealable under §30602 through §30600.5(d).
- **Commission route:** If the local government does not exercise §30600(b), or the development is outside that subdivision, §30600(c) routes the CDP to the Commission unless another local route applies. Section 30601 can require a Commission CDP in addition to a local permit for its enumerated categories.

### Post-LCP Transfer (§30519, §30600(d))
- After the applicable LCP is certified and affected implementing actions are effective, the local government issues CDPs under the certified LCP
- Commission retains appeal jurisdiction over specified actions and permit jurisdiction described in §30519(b); check the adopted jurisdiction map and the statutory categories.

## Accessory Dwelling Units — Gov. Code §66329

State ADU law does not "supersede or in any way alter or lessen the effect or application of the California Coastal Act". An ADU in the coastal zone still needs a CDP unless an exemption, categorical exclusion or waiver applies, and the Coastal Act and certified LCP standards still apply to it. What §66329 changes is the procedure. (Gov. Code §66329(a), as amended by AB 462, Stats. 2025, ch. 491, effective October 10, 2025.)

**Local government acting under §66329(a):**

| Rule | Text | Citation |
|---|---|---|
| 60-day decision | The local government "shall, pursuant to Section 66317, either approve or deny a coastal development permit application for an accessory dwelling within 60 days of receiving a completed application" | §66329(a) |
| No hearing | It "shall not be required to hold public hearings for coastal development permit applications for accessory dwelling units" | §66329(a) |
| Concurrent | The CDP decision "shall happen concurrently with the process to approve or deny an application for an accessory dwelling unit under Section 66317" | §66329(a) |
| No Commission appeal | "Any decision of a local government pursuant to subdivision (a) is not subject to appeal under Section 30603 of the Public Resources Code" | §66329(c) |

**No certified LCP, Commission decides (§66329(b)):**

| Rule | Text | Citation |
|---|---|---|
| 60-day decision | The Commission "shall either approve or deny the coastal development permit application for an accessory dwelling unit within 60 days of receiving a completed application" | §66329(b)(1) |
| City notice | A local government without a certified LCP "shall immediately notify the California Coastal Commission that a permit application for an accessory dwelling unit is complete pursuant to Section 66317" | §66329(b)(2) |
| Concurrent | The Commission's review runs concurrently with the local ADU decision once it has a complete CDP application under §65943 | §66329(b)(3) |
| Hold for a new home | If the ADU CDP application is submitted with a CDP application "to create or serve a new single-family or multifamily dwelling on the lot", the Commission "may delay approving or denying" the ADU CDP until it decides the new dwelling's CDP | §66329(b)(4) |
| Deemed approved | "Except as provided in paragraph (4), if the California Coastal Commission has not approved or denied the completed coastal development permit application for the accessory dwelling unit within 60 days, the application shall be deemed approved" | §66329(b)(5) |

How to apply it:
- The 60-day local clock runs "pursuant to Section 66317", so applicant-requested delay tolls it and the agency may delay when the ADU is filed with an application for a new dwelling on the lot (§66317(a)(3)). Full ADU timing rules: the `adu` skill, `references/permit-process.md`.
- The no-hearing and no-appeal rules attach to a CDP application "for an accessory dwelling unit". When one CDP also covers other development (an addition, a remodel, a new house), the statute does not say whether they reach the whole permit. Say so, check the city layer, and note that a separate ADU CDP application keeps the §66329 track.
- §66329(c) bars an appeal "under Section 30603" of a decision under subdivision (a). It does not mention §30602, the appeal route for local CDP actions before LCP certification, or a local government issuing CDPs under §30600(b) without a certified LCP (for example Los Angeles). Do not extend the bar to those cases without a Commission or court source; list it as something to confirm.
- A local appeal under the city's own code is a city-layer question; §66329(c) speaks only to the Commission appeal.
- §66329 governs "this article", the ADU article (Gov. Code §§66314-66332). JADUs are in a separate article (§§66333-66339), and §66329 does not say these rules apply to a JADU-only CDP. Do not extend them to one without a source.
- The Commission's practice is in its SB 1077 guidance (2026-07-01) and the 2022 ADU memo (`commission-guidance.md`, Housing). Cite the statute first.

## Required Findings — §30604

### Nondelegated Pre-LCP Route — §30604(a)
A CDP shall be issued if the issuing agency (or Commission on appeal) finds:
1. The proposed development **conforms with Chapter 3** (resource protection policies, §30200+)
2. The permitted development **will not prejudice** the local government's ability to prepare a conforming LCP

A denial on ground (2) must include a specific finding stating the basis.

### Interim Delegated Route — §30600.5(c)-(d)
The local government, or the Commission on appeal under §30602, finds conformity with the certified land use plan. Do not substitute the §30604(a) Chapter 3/prejudice findings for this delegated route.

### Post-LCP Certification — §30604(b)
A CDP shall be issued if the proposed development **conforms with the certified LCP**.

### Shoreline Development — §30604(c)
Every CDP for development between the nearest public road and the sea or the shoreline of any body of water located within the coastal zone must include a **specific finding of conformity with public access and public recreation policies** of Chapter 3.

### Affordable Housing — §30604(f)-(g)
For low/moderate income housing: the issuing agency may NOT require measures that reduce residential densities below what the applicant seeks (if within zoning + density bonus) **unless** substantial evidence shows the density can't be accommodated consistent with Chapter 3 or the LCP.

### Environmental Justice — §30604(h)
When acting on a CDP, the issuing agency or Commission may consider environmental justice or equitable distribution of environmental benefits.

## Timeline

| Step | Deadline | Citation |
|---|---|---|
| Application completeness determination | Varies by local/Commission rules | 14 CCR §13056 |
| Commission hearing after application or appeal filed | Set no later than **49 working days** after filing | PRC §30621(a) |
| Commission action after hearing | Within **21 days** | PRC §30622 |
| Appeal stay of local action | Automatic upon filing | PRC §30623 |
| Commencement under a Commission-approved permit | Generally 2 years after the Commission vote unless a different limit is imposed; 5 years for qualifying 100% affordable housing | 14 CCR §13156(g); extension route: §13169 |
| ADU CDP | 60 days; see Accessory Dwelling Units above | Gov. Code §66329 |

### Five-year commencement for 100% affordable housing — 14 CCR §13156(g)

A Commission permit states its time for commencement. For all approved development "other than 100% affordable housing projects (housing as described in Pub. Resources Code, section 30604(f) and (g))", it is two years from the date of the Commission vote unless the Commission imposes a different limit. "For 100% affordable housing projects, which may include manager units, the time for commencement of development shall be five years." Each Notice of Intent to issue a permit must say that an extension request has to be applied for before the approval expires. (14 CCR §13156(g), amended and operative January 29, 2026, Register 2026, No. 5.) §13156 governs permits the executive director issues for the Commission. For a CDP a local government issues, check the certified LCP or local code for its expiration rule.

## Administrative Permits — §30624

The executive director (or delegated local official) may issue CDPs **without full hearing** for:
- Emergency developments
- Improvements to existing structures
- Single-family dwellings
- 4 or fewer dwelling units within incorporated areas (no demolition required)
- Other development not exceeding $100,000 (not a division of land)
- Principal permitted uses in areas with certified LUP

**Safeguard:** 1/3 of Commission members can block an administrative permit at the next meeting, requiring full hearing process.

## Minor Development Waiver — §30624.9

After LCP certification, local government may waive public hearing for "minor development" (consistent with LCP, no discretionary approvals needed, no adverse effect) if:
1. Notice sent to all persons who would normally be notified
2. No request for public hearing received within **15 working days**

## Commission Findings — 14 CCR §13096

When voting to approve, modify, or deny a CDP, the Commission shall adopt findings. The findings must address compliance with Chapter 3 policies (or certified LCP) and any conditions imposed.

## Permit Conditions

The Commission (or local government) may impose reasonable conditions on CDPs to:
- Ensure compliance with the applicable §30604 standard (Chapter 3, the certified LCP, and any additional §30604(c) finding)
- Mitigate adverse environmental effects
- Provide public access where required
- Address sea level rise

Conditions must be related to the impacts of the proposed development.
