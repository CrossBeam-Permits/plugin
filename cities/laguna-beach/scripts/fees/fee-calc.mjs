// GENERATED FILE. Do not edit by hand; the plugin publisher overwrites it.
// A copy of the shared CrossBeam fee calculator. The code is unchanged; only internal
// comments are replaced. scripts/estimate-fees.mjs runs it over requirements/fees/fee-schedule.json.
/**
 * CrossBeam permit-fee calculator: pure math, no I/O. Every city runs the same engine
 * over its own fee-schedule data.
 */

// The full ICC table and the ICC valuation calculation live in icc-bvd.mjs,
// shared by every city. A schedule's `valuation.minimum_icc_bvd` decides when it applies.
import { ALTERATION_EXTENTS, ICC_BVD, ICC_BVD_EDITIONS, ICC_CONSTRUCTION_TYPES, ICC_OCCUPANCY_GROUPS, ICC_FLAG_BAND, compareToIcc, defaultIccOccupancy, iccLineMath, iccOccupancyRow, normalizeConstructionType, iccValuation, validateIccMinimum, valuationFromArea } from './icc-bvd.mjs';
import { districtNotFoundNote, missingSchoolRateNote, schoolBoundaryNote, schoolFeeArea, schoolFeesFor } from './school-fees.mjs';

// ── Cities with an authored fee schedule ──
export const FEE_CITIES = ['laguna-beach', 'buena-park', 'newport-beach', 'costa-mesa', 'anaheim', 'los-altos-hills', 'stanislaus-county', 'denver', 'corona', 'orange', 'lancaster', 'yorba-linda', 'hermosa-beach', 'frisco-co', 'la-county', 'los-alamitos', 'orange-county', 'la-mirada', 'santa-clarita', 'huntington-beach', 'laguna-niguel', 'marina', 'san-clemente', 'thousand-oaks', 'las-vegas', 'clark-county', 'north-las-vegas', 'boulder-city', 'mesquite', 'henderson', 'union-city', 'livermore', 'oakland', 'hayward', 'new-rochelle', 'new-york-city', 'el-cerrito', 'burbank', 'los-angeles', 'calabasas', 'beverly-hills', 'charleston-sc', 'charleston-county-sc', 'mount-pleasant-sc', 'boston', 'cambridge', 'columbus-oh', 'fairfax-county-va', 'loudoun-county-va', 'prince-william-county-va', 'chesterfield-county-va', 'richmond-va', 'new-orleans-la', 'baton-rouge-la', 'greenville-sc', 'greenville-county-sc', 'salt-lake-city', 'portland', 'providence-ri', 'east-providence-ri', 'st-george-ut', 'washington-ut', 'hurricane-ut', 'newport-ri', 'narragansett-ri', 'new-shoreham-ri', 'south-kingstown-ri', 'westerly-ri', 'park-city-ut', 'heber-city-ut', 'wasatch-county-ut', 'concord-nh', 'portsmouth-nh', 'columbia-sc', 'alexandria-va', 'provo-ut', 'billings-mt', 'westerville-oh', 'lafayette-la', 'hawaii-county', 'maui-county', 'honolulu-county', 'kauai-county', 'arlington-county-va', 'edmonton', 'greenwich-ct', 'darien-ct', 'fairfield-ct', 'new-canaan-ct', 'westport-ct', 'wilton-ct', 'san-diego', 'manteca', 'murrieta', 'visalia', 'clovis', 'riverside-county', 'san-diego-county', 'lincoln', 'san-marcos', 'sacramento', 'fresno', 'san-bernardino-county', 'rancho-cucamonga', 'paradise', 'arcadia', 'san-jose', 'long-beach', 'irvine', 'riverside', 'stockton', 'roseville', 'ontario', 'fontana', 'menifee', 'philadelphia', 'san-francisco', 'dublin', 'jurupa-valley', 'berkeley', 'escondido', 'wildomar', 'hesperia', 'santa-monica', 'hanford', 'chino', 'santa-barbara-county', 'santa-clara', 'pomona', 'south-san-francisco', 'fountain-valley', 'mountain-view', 'pasadena', 'san-bruno', 'san-jacinto', 'sunnyvale', 'fullerton', 'salinas', 'lodi', 'tuolumne-county'];

// ── ICC Building Valuation Data: the full table lives in icc-bvd.mjs ──
export { valuationFromArea };
export const ICC_BVD_EDITION = ICC_BVD.label;

export const FEE_DUE_AT = ['application', 'issuance', 'certificate_of_occupancy'];

/**
 * The FeeInputs a schedule's `fee_capture` block may name directly, beside the
 * quantities its own fee lines consume. Keyed by capture id.
 */
export const FEE_CAPTURE_BUILT_INS = {
  valuation: { field: 'valuation', kind: 'number', label: 'Project valuation', unit: 'USD' },
  new_floor_area_sqft: { field: 'newFloorAreaSqft', kind: 'number', label: 'New floor area', unit: 'sq ft' },
  adu_sqft: { field: 'aduSqft', kind: 'number', label: 'ADU floor area', unit: 'sq ft' },
  primary_dwelling_sqft: { field: 'primaryDwellingSqft', kind: 'number', label: 'Primary dwelling floor area', unit: 'sq ft' },
  new_dwelling_units: { field: 'newDwellingUnits', kind: 'number', label: 'New dwelling units', unit: 'units' },
  stories: { field: 'stories', kind: 'number', label: 'Stories of the building after the work (area table, elevations or sections)', unit: 'stories' },
  structure_use: { field: 'structureUse', kind: 'choice', label: 'Residential or nonresidential (occupancy group)', choices: ['residential', 'nonresidential'] },
  existing_habitable_conversion: { field: 'existingHabitableConversion', kind: 'boolean', label: 'Converts existing habitable space' },
  construction_type: { field: 'constructionType', kind: 'choice', label: 'Construction type (cover sheet code data)', choices: ICC_CONSTRUCTION_TYPES, normalize: normalizeConstructionType, feeds: 'icc_valuation' },
  occupancy_group: { field: 'occupancy', kind: 'choice', label: 'Occupancy group of the new area (cover sheet code data)', choices: ICC_OCCUPANCY_GROUPS, normalize: iccOccupancyRow, feeds: 'icc_valuation' },
  icc_new_area_sqft: { field: 'iccNewAreaSqft', kind: 'number', label: 'New enclosed floor area at that occupancy (not garage, deck or porch)', unit: 'sq ft', feeds: 'icc_valuation' },
  icc_garage_area_sqft: { field: 'iccGarageAreaSqft', kind: 'number', label: 'New private garage or carport area', unit: 'sq ft', feeds: 'icc_valuation' },
  icc_porch_area_sqft: { field: 'iccPorchAreaSqft', kind: 'number', label: 'New porch area (its footprint)', unit: 'sq ft', feeds: 'icc_valuation' },
  icc_conversion_area_sqft: { field: 'iccConversionAreaSqft', kind: 'number', label: 'Existing non-habitable area converted to habitable space', unit: 'sq ft', feeds: 'icc_valuation' },
  icc_hardscape_area_sqft: { field: 'iccHardscapeAreaSqft', kind: 'number', label: 'Total hardscape area of site work on this application', unit: 'sq ft', feeds: 'icc_valuation' },
  icc_alteration_area_sqft: { field: 'iccAlterationAreaSqft', kind: 'number', label: 'Existing floor area a remodel or tenant improvement, or an ADU or JADU inside existing living space, works on (not new or converted area)', unit: 'sq ft', feeds: 'icc_valuation' },
  alteration_extent: { field: 'alterationExtent', kind: 'choice', label: 'Extent of the remodel (minor, medium, major, full)', choices: ALTERATION_EXTENTS, feeds: 'icc_valuation' },
  is_combination_permit: { field: 'isCombinationPermit', kind: 'boolean', label: 'Combination M/E/P permit' },
};

/** A `fee_capture` group input entry is an id, or `{ id, label?, unit? }`. */
export function feeCaptureInputId(entry) {
  return typeof entry === 'string' ? entry : entry?.id;
}

// ─────────────────────────── primitives ───────────────────────────

/** Flat fee for the valuation band containing `valuation` (Laguna shape). */
export function flatBand(valuation, bands) {
  for (const band of bands) {
    if (band.up_to === null || valuation <= band.up_to) return band.fee;
  }
  return bands.length ? bands[bands.length - 1].fee : 0;
}

/**
 * base + marginal-per-unit over the bracket floor.
 *
 * `options.increment`: 'fraction_up' (default) charges each started unit in
 * full ("or fraction thereof" = ceil); 'prorated' charges the exact fraction.
 * `options.rounding`: 'half_up' (default) or 'half_even' for a schedule whose
 * collecting system rounds half-cents to even.
 */
export function steppedSchedule(valuation, brackets, options = {}) {
  const prorated = options.increment === 'prorated';
  const money = options.rounding === 'half_even' ? round2HalfEven : round2;
  const charge = (b) => {
    if (b.per === 0 || b.unit === 0) return b.base;
    const over = Math.max(0, valuation - b.floor) / b.unit;
    return money(b.base + (prorated ? over : Math.ceil(over)) * b.per);
  };
  for (const b of brackets) {
    const inBracket = b.up_to === null ? valuation > b.floor : valuation > b.floor && valuation <= b.up_to;
    // The first (minimum-fee) bracket has floor 0 and per 0; catch <= floor too.
    if (inBracket || (b.floor === 0 && valuation <= (b.up_to ?? Infinity))) return charge(b);
  }
  const top = brackets[brackets.length - 1];
  return top ? charge(top) : 0;
}

/** One open-ended row with no per-area step: a flat fee that needs no floor area. */
function isFlatAreaSteppedTable(brackets) {
  return brackets.length === 1 && brackets[0].floor === 0 && brackets[0].up_to === null &&
    (brackets[0].per === 0 || brackets[0].unit === 0);
}

/** An area-stepped table prices this project: it has a floor area, or the table is one flat row. */
function areaSteppedTableApplies(brackets, areaSqft) {
  return Boolean(brackets) && (areaSqft !== null || isFlatAreaSteppedTable(brackets));
}

/**
 * Area-table variant whose published bracket floors are inclusive base points.
 * For example, an "at 1,001 sq ft" row charges its base at exactly 1,001 and
 * begins the per-unit increment above 1,001.
 */
export function areaSteppedSchedule(areaSqft, brackets) {
  for (const b of brackets) {
    const inBracket = areaSqft >= b.floor && (b.up_to === null || areaSqft <= b.up_to);
    if (inBracket) {
      if (b.per === 0 || b.unit === 0) return b.base;
      const over = Math.max(0, areaSqft - b.floor);
      return round2(b.base + Math.ceil(over / b.unit) * b.per);
    }
  }
  return 0;
}

/**
 * Select the floor-AREA band for a project-type table. Unlike
 * flatBand/steppedSchedule (keyed on valuation), this keys on square footage.
 */
export function areaBand(areaSqft, bands) {
  if (!bands?.length) return null;
  for (const band of bands) {
    if (band.up_to_sqft === null || band.up_to_sqft === undefined || areaSqft <= band.up_to_sqft) return band;
  }
  return bands[bands.length - 1];
}

/**
 * Resolve a fee from an area band. Flat bands return their published amount;
 * incremental bands charge the base plus one increment for each additional
 * 100 sq ft or fraction thereof. A `from_sqft` of 501 means the base covers
 * the first 500 sq ft, so 501 sq ft charges one increment. A `per_sqft` band
 * charges its base plus the rate on every square foot of the area, never less
 * than its `min` (Baton Rouge: "$0.80/ square foot +$125 ($250 minimum)").
 */
export function areaBandFee(areaSqft, bands) {
  const band = areaBand(areaSqft, bands);
  if (!band) return 0;
  if (typeof band.flat === 'number') return band.flat;
  if (typeof band.per_sqft === 'number') {
    return round2(Math.max(band.min ?? 0, (band.base ?? 0) + areaSqft * band.per_sqft));
  }
  if (typeof band.base === 'number' && typeof band.per_100sqft === 'number') {
    const coveredThrough = (band.from_sqft ?? 1) - 1;
    const additionalArea = Math.max(0, areaSqft - coveredThrough);
    return round2(band.base + Math.ceil(additionalArea / 100) * band.per_100sqft);
  }
  return 0;
}

export function buildingPermitFee(valuation, b) {
  // area_band cities (e.g. Newport) keep a valuation_fallback for the work that
  // IS valuation-based (non-residential / multifamily 3+ / residential alterations).
  if (b.method === 'area_band' && b.valuation_fallback) return buildingPermitFee(valuation, b.valuation_fallback);
  if (b.method === 'stepped' && b.brackets?.length) {
    const fee = steppedSchedule(valuation, b.brackets, { increment: b.increment, rounding: b.rounding });
    // A published minimum fee (Edmonton: "Minimum Fee $285.00").
    return typeof b.minimum === 'number' ? Math.max(fee, b.minimum) : fee;
  }
  if (b.bands?.length) return flatBand(valuation, b.bands);
  return 0;
}

/** SMIP (CGS): schedule may override the published residential rate; $0.50 min. */
export function smip(valuation, residentialLowRise = true, residentialRate = 0.00013, otherRate = 0.00028) {
  return round2(Math.max(0.5, valuation * (residentialLowRise ? residentialRate : otherRate)));
}

/** BSASRF / SB 1473: $1 per $25,000 of valuation, $1 min. */
export function bsasrf(valuation) {
  return Math.max(1, Math.ceil(valuation / 25000));
}

/** The day a fee is priced on (YYYY-MM-DD): the one asked for, or today in California. */
const pricingDay = (asOf) => asOf ?? new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles' }).format(new Date());

/**
 * The ADU area an impact fee is charged on, and the sentence that says so (Gov. Code
 * §66311.5(c)(1)). From January 1, 2027 (Stats. 2026, ch. 809, SB 1117) only the area above
 * 750 sq ft counts, unless the lot has more than two ADUs. `asOf` is the day of the fee, today
 * in California when absent.
 */
export function aduChargedArea(aduSqft, { asOf, adusOnLot } = {}) {
  const day = pricingDay(asOf);
  if (day < '2027-01-01') {
    return { area: aduSqft, basis: 'The whole ADU area counts through December 31, 2026. From January 1, 2027, with up to two ADUs on the lot, only the area above 750 sq ft counts (Gov. Code §66311.5(c)(1)(B)).' };
  }
  if (adusOnLot > 2) return { area: aduSqft, basis: 'With more than two ADUs on the lot, the whole ADU area counts (Gov. Code §66311.5(c)(1)(C)).' };
  const area = Math.max(0, aduSqft - 750);
  return {
    area,
    basis: `Only the area above 750 sq ft counts: ${area.toLocaleString('en-US')} of ${aduSqft.toLocaleString('en-US')} sq ft (Gov. Code §66311.5(c)(1)(B)). With more than two ADUs on the lot, the whole area counts.`,
  };
}

/** ADU impact-fee exemption: <=750 sqft → $0; >750 → proportional to primary. */
export function aduImpactFee(aduSqft, primarySqft, when) {
  if (aduSqft <= 750) {
    return {
      amount: 0,
      note: 'ADU 750 sq ft or smaller — exempt from all impact fees (Gov. Code §66311.5). The school fee still applies if ≥500 sq ft.',
    };
  }
  const { area, basis } = aduChargedArea(aduSqft, when);
  if (primarySqft && primarySqft > 0) {
    const ratio = area / primarySqft;
    return {
      amount: 0,
      note: `ADU over 750 sq ft — impact fees are charged proportionally (~${(ratio * 100).toFixed(0)}% of the primary dwelling's, ${area}/${primarySqft} sq ft). Exact amounts confirmed by the city/districts at intake. ${basis}`,
    };
  }
  return {
    amount: 0,
    note: `ADU over 750 sq ft — impact fees apply proportionally to the primary dwelling (Gov. Code §66311.5). Provide the primary dwelling size for an estimate, or confirm with the city. ${basis}`,
  };
}

function round2(n) {
  // Decimal fee rates routinely land a mathematical half-cent just below the
  // binary floating-point boundary (for example 150000 * 0.0001433). Nudge by
  // a magnitude-scaled machine epsilon before rounding so financial half-cents
  // round deterministically instead of producing $21.49 for a $21.495 result.
  const correction = Number.EPSILON * Math.max(1, Math.abs(n));
  return Math.round((n + Math.sign(n || 1) * correction) * 100) / 100;
}

/**
 * Banker's rounding to the cent. A value within float noise of a half-cent goes
 * to the even cent; everything else rounds normally. The noise band is a few
 * hundred ulps of the cent value: a wider band would send a real 0.497-cent
 * remainder to the even cent.
 */
function round2HalfEven(n) {
  const cents = n * 100;
  const floor = Math.floor(cents);
  const fraction = cents - floor;
  if (Math.abs(fraction - 0.5) < Number.EPSILON * 1024 * Math.max(1, Math.abs(cents))) {
    return (floor % 2 === 0 ? floor : floor + 1) / 100;
  }
  return round2(n);
}

/**
 * The currencies a schedule may publish in. Each schedule is priced in its own
 * currency as the city publishes it; the engine never converts between them.
 */
export const FEE_CURRENCIES = ['USD', 'CAD'];

/** A schedule's currency: its `currency` field, USD when the schedule names none. */
export function scheduleCurrency(schedule) {
  return schedule?.currency ?? 'USD';
}

/**
 * An amount in its schedule's currency. USD prints "$1,370.00"; any other
 * currency prints its own sign ("CA$1,370.00"), so a reader never takes a
 * Canadian figure for a US one.
 */
export function formatMoney(n, currency = 'USD', { cents = true } = {}) {
  return Number(n).toLocaleString('en-US', { style: 'currency', currency, minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: cents ? 2 : 0 });
}

function formatDollars(n, { cents = false, currency = 'USD' } = {}) {
  return formatMoney(n, currency, { cents });
}

function formatPercent(decimal) {
  const percent = decimal * 100;
  const digits = Number.isInteger(percent) ? 0 : Number.isInteger(percent * 10) ? 1 : 2;
  return percent.toFixed(digits);
}

/** Canonical schedule interval, with legacy field compatibility for older cities. */
export function scheduleEffectiveFrom(schedule) {
  return schedule?.effective_from ?? schedule?.effective_date ?? null;
}

export function scheduleEffectiveTo(schedule) {
  if (Object.prototype.hasOwnProperty.call(schedule ?? {}, 'effective_to')) return schedule.effective_to;
  return null;
}

// ─────────────────────────── schedule validation (pure) ───────────────────────────

/** The optional permit_fee options, each one of its allowed values when set. */
const PERMIT_FEE_OPTIONS = {
  increment: ['fraction_up', 'prorated'],
  rounding: ['half_up', 'half_even'],
  unlisted_permit_types: ['compute', 'confirm_at_intake'],
};

function validatePermitFeeOptions(permitFee) {
  for (const [key, allowed] of Object.entries(PERMIT_FEE_OPTIONS)) {
    if (permitFee[key] !== undefined && !allowed.includes(permitFee[key]))
      throw new Error(`building.permit_fee.${key} must be ${allowed.join(' or ')}`);
  }
}

/** Every fee in the schedule's planning tables, each carrying its kind. */
export function planningFeeRows(schedule) {
  const planning = schedule?.planning ?? {};
  return [
    ...(planning.flat ?? []).map((fee) => ({ ...fee, kind: 'flat' })),
    ...(planning.deposit ?? []).map((fee) => ({ ...fee, kind: 'actual_cost_deposit' })),
    ...(planning.variable ?? []),
    ...(planning.known_gaps ?? []),
  ];
}

/**
 * `fee_capture.planning.decisions`: one decision per fee family a Planning
 * screen settles. Each option is a planning fee id, so the list cannot drift
 * from the rates, and no fee id answers two decisions.
 */
function validatePlanningFeeCapture(obj) {
  const planning = obj.fee_capture?.planning;
  if (planning === undefined) return;
  if (!planning || !Array.isArray(planning.decisions) || !planning.decisions.length)
    throw new Error('fee_capture.planning requires non-empty decisions');
  const known = new Set(planningFeeRows(obj).map((fee) => fee.id));
  const decisionIds = new Set();
  const optionIds = new Set();
  for (const decision of planning.decisions) {
    if (!decision?.id || !decision?.label || !decision?.question || !Array.isArray(decision.options) || !decision.options.length)
      throw new Error('fee_capture.planning.decisions entries require id, label, question, and non-empty options');
    if (decisionIds.has(decision.id)) throw new Error(`fee_capture.planning decision ${decision.id} is listed twice`);
    decisionIds.add(decision.id);
    for (const option of decision.options) {
      if (!known.has(option)) throw new Error(`fee_capture.planning.${decision.id} option ${option} is not a planning fee id`);
      if (optionIds.has(option)) throw new Error(`fee_capture.planning option ${option} answers two decisions`);
      optionIds.add(option);
    }
  }
}

/** Every fee_capture input must feed a fee line or be a built-in FeeInput. */
/** The staff-facing text a lookup may declare: its map name and site-flag chips. */
function validateLookupDisplay(lookup) {
  const flag = lookup.site_flag;
  if (lookup.source_label !== undefined && (typeof lookup.source_label !== 'string' || !lookup.source_label.trim()))
    throw new Error(`external_lookups.${lookup.id}.source_label must be a non-empty string`);
  if (flag !== undefined && (!flag || typeof flag !== 'object' ||
      ['inside', 'outside', 'unknown'].some((key) => typeof flag[key] !== 'string' || !flag[key].trim())))
    throw new Error(`external_lookups.${lookup.id}.site_flag requires inside, outside and unknown labels`);
}

function validateFeeCapture(obj) {
  const capture = obj.fee_capture;
  // A combination permit's replaced groups must name real capture groups: a typo
  // would silently charge the itemized trade rows beside the combination line.
  const replaced = obj.building?.trades_new?.replaces_capture_groups ?? [];
  const groupIds = new Set(Array.isArray(capture?.groups) ? capture.groups.map((group) => group?.id) : []);
  for (const id of replaced) {
    if (!groupIds.has(id)) throw new Error(`building.trades_new.replaces_capture_groups ${id} is not a fee_capture group`);
  }
  if (capture === undefined) return;
  if (!capture) throw new Error('fee_capture must be an object');
  validatePlanningFeeCapture(obj);
  if (capture.groups === undefined && capture.planning) return;
  if (!Array.isArray(capture.groups) || !capture.groups.length)
    throw new Error('fee_capture requires non-empty groups');
  const consumed = new Set(Object.keys(FEE_CAPTURE_BUILT_INS));
  // A separate permit's own valuation prices that permit's record.
  for (const spec of obj.separate_permits ?? []) if (spec?.valuation_input) consumed.add(spec.valuation_input);
  // A unit cost's quantity feeds the staff valuation estimate.
  for (const item of unitCostsOf(obj)) consumed.add(item.input);
  const scopes = new Set();
  for (const addon of obj.scope_addons ?? []) {
    scopes.add(addon.trigger_scope);
    if (addon.rule?.input) consumed.add(addon.rule.input);
    for (const key of ['first_input', 'second_input', 'primary_input']) if (addon.rule?.[key]) consumed.add(addon.rule[key]);
  }
  for (const deposit of [...(obj.building?.deposit ?? []), ...(obj.public_works?.deposit ?? [])]) scopes.add(deposit.trigger_scope);
  for (const route of obj.fee_review_triggers ?? []) for (const scope of route.trigger_scopes ?? []) scopes.add(scope);
  // A scope that files its own record is priced by that record's permit type.
  for (const spec of obj.separate_permits ?? []) for (const scope of spec?.scopes ?? []) scopes.add(scope);
  const seen = new Set();
  for (const group of capture.groups) {
    if (!group?.id || !group?.label || !Array.isArray(group.inputs) || !group.inputs.length)
      throw new Error('fee_capture.groups entries require id, label, and non-empty inputs');
    if (group.scope !== undefined && !scopes.has(group.scope))
      throw new Error(`fee_capture.groups.${group.id}.scope ${group.scope} triggers no fee line`);
    for (const entry of group.inputs) {
      const input = feeCaptureInputId(entry);
      if (!input) throw new Error(`fee_capture.groups.${group.id}.inputs entries require an id`);
      if (!consumed.has(input)) throw new Error(`fee_capture input ${input} feeds no fee line`);
      if (FEE_CAPTURE_BUILT_INS[input]?.feeds === 'icc_valuation' && obj.valuation?.minimum_icc_bvd?.enabled !== true)
        throw new Error(`fee_capture input ${input} feeds the ICC valuation minimum, which valuation.minimum_icc_bvd does not enable`);
      if (seen.has(input)) throw new Error(`fee_capture input ${input} is listed twice`);
      seen.add(input);
    }
  }
  validateUnitCostRefs(obj, seen);
  for (const scope of capture.scopes ?? []) {
    if (!scope?.id || !scope?.question) throw new Error('fee_capture.scopes entries require id and question');
    if (!scopes.has(scope.id)) throw new Error(`fee_capture scope ${scope.id} triggers no fee line`);
  }
  const conditionsByGroup = conditionsByGroupOf(obj);
  for (const group of capture.conditions ?? []) {
    const known = conditionsByGroup.get(group?.group);
    if (!known || !group.label || !Array.isArray(group.choices) || !group.choices.length)
      throw new Error(`fee_capture.conditions ${group?.group} must name a fee condition group, a label, and choices`);
    for (const choice of group.choices) {
      if (!choice?.label || !known.has(choice.id))
        throw new Error(`fee_capture.conditions.${group.group} choice ${choice?.id} is not a condition of that group`);
    }
  }
}

function unitCostsOf(obj) {
  return obj.valuation?.minimum_icc_bvd?.unit_costs ?? [];
}

/** A unit cost reads a real capture input and names a real separate permit. */
function validateUnitCostRefs(obj, captureInputs) {
  const separateIds = new Set((obj.separate_permits ?? []).map((spec) => spec?.id));
  for (const item of unitCostsOf(obj)) {
    if (!captureInputs.has(item.input)) throw new Error(`valuation.minimum_icc_bvd.unit_costs.${item.id}.input ${item.input} is not a fee_capture input`);
    if (item.own_application !== undefined && !separateIds.has(item.own_application))
      throw new Error(`valuation.minimum_icc_bvd.unit_costs.${item.id}.own_application ${item.own_application} is not a separate_permits id`);
  }
}

/**
 * Every condition a schedule's fee lines and location lookups can set, by
 * condition group: scope add-ons, the sewer connection, site-fact conditions
 * and external lookups. With a permit type, a scope add-on limited to other
 * permit types does not count (its condition prices nothing for this project).
 */
function conditionsByGroupOf(obj, permitType) {
  const byGroup = new Map();
  const add = (group, condition) => {
    if (!group || !condition) return;
    if (!byGroup.has(group)) byGroup.set(group, new Set());
    byGroup.get(group).add(condition);
  };
  for (const addon of obj.scope_addons ?? []) {
    if (permitType && addon?.permit_types?.length && !addon.permit_types.includes(permitType)) continue;
    add(addon?.condition_group, addon?.condition);
  }
  for (const spec of [obj.sewer_connection ?? {}, ...(obj.site_fact_conditions ?? [])]) {
    add(spec?.condition_group, spec?.condition);
  }
  for (const lookup of obj.external_lookups ?? []) {
    for (const match of lookup?.matches ?? []) add(lookup.condition_group, match?.condition);
  }
  return byGroup;
}

/**
 * `condition_questions`: a condition group put to the person asking, in their
 * words. One plain question per group, one option per condition the group's
 * fee lines price (so the question can never offer less than the schedule
 * prices), and at most one option marked `default_when_unknown` — the option
 * priced when the person does not know, with the note to tell them and the
 * source that makes it the right default.
 */
function validateConditionQuestions(obj) {
  if (obj.condition_questions === undefined) return;
  if (!Array.isArray(obj.condition_questions)) throw new Error('condition_questions must be a list');
  const byGroup = conditionsByGroupOf(obj);
  const groups = new Set();
  for (const spec of obj.condition_questions) {
    const known = byGroup.get(spec?.group);
    if (!known) throw new Error(`condition_questions ${spec?.group} must name a fee condition group`);
    if (groups.has(spec.group)) throw new Error(`condition_questions ${spec.group} is listed twice`);
    groups.add(spec.group);
    if (typeof spec.question !== 'string' || !spec.question.trim() || !Array.isArray(spec.options) || !spec.options.length)
      throw new Error(`condition_questions.${spec.group} requires a question and non-empty options`);
    const offered = new Set();
    let defaults = 0;
    for (const option of spec.options) {
      if (!known.has(option?.condition))
        throw new Error(`condition_questions.${spec.group} option ${option?.condition} is not a condition of that group`);
      if (offered.has(option.condition))
        throw new Error(`condition_questions.${spec.group} option ${option.condition} is listed twice`);
      offered.add(option.condition);
      if (typeof option.label !== 'string' || !option.label.trim())
        throw new Error(`condition_questions.${spec.group} option ${option.condition} requires a label`);
      if (option.default_when_unknown !== undefined) {
        const fallback = option.default_when_unknown;
        if (!fallback || typeof fallback.note !== 'string' || !fallback.note.trim() ||
            typeof fallback.cite !== 'string' || !fallback.cite.trim())
          throw new Error(`condition_questions.${spec.group} option ${option.condition} default_when_unknown requires a note and a cite`);
        defaults++;
      }
    }
    if (defaults > 1) throw new Error(`condition_questions.${spec.group} marks more than one default_when_unknown option`);
    for (const condition of known) {
      if (!offered.has(condition))
        throw new Error(`condition_questions.${spec.group} offers no option for condition ${condition}`);
    }
  }
}

/** The capture inputs a separate permit takes off the screened record, its valuation included. */
function separatePermitInputs(spec) {
  return [...(spec.inputs ?? []), ...(spec.valuation_input ? [spec.valuation_input] : [])];
}

/**
 * Each separate permit is priced as its own record: a real permit type, scopes
 * that trigger fee lines, capture inputs the schedule asks for, and no scope or
 * input claimed by two permits.
 */
function validateSeparatePermits(obj) {
  if (obj.separate_permits === undefined) return;
  if (!Array.isArray(obj.separate_permits)) throw new Error('separate_permits must be a list');
  const permitTypes = new Set(Object.keys(obj.permit_types ?? {}));
  // A scope that opens a separate record must mean something: it triggers a fee
  // line, or the screener asks it as a fee_capture scope.
  const triggers = new Set([
    ...(obj.scope_addons ?? []).map((addon) => addon.trigger_scope),
    ...(Array.isArray(obj.fee_capture?.scopes) ? obj.fee_capture.scopes.map((scope) => scope?.id) : []),
  ]);
  // validateFeeCapture runs after this and reports a malformed groups list.
  const groups = Array.isArray(obj.fee_capture?.groups) ? obj.fee_capture.groups : [];
  const captureInputs = new Set(groups.flatMap((group) => (Array.isArray(group?.inputs) ? group.inputs.map(feeCaptureInputId) : [])));
  const ids = new Set();
  const claimed = new Set();
  for (const spec of obj.separate_permits) {
    if (spec?.covers !== undefined && (typeof spec.covers !== 'string' || !spec.covers.trim())) throw new Error(`separate_permits.${spec?.id}.covers must be a non-empty string`);
    if (!spec?.id || !spec?.label || !permitTypes.has(spec.permit_type))
      throw new Error(`separate_permits entries require id, label, and a permit_type in permit_types (${spec?.id})`);
    if (ids.has(spec.id)) throw new Error(`separate_permits ${spec.id} is listed twice`);
    ids.add(spec.id);
    for (const type of spec.permit_types ?? []) {
      if (!permitTypes.has(type)) throw new Error(`separate_permits.${spec.id} permit type ${type} is not in permit_types`);
    }
    // A scope one of its own permit types implies picks that type for the record.
    const typeScopes = new Set((spec.permit_types ?? []).flatMap((type) => [...inferredScopes(normalizePermitType(type), {})]));
    for (const scope of spec.scopes ?? []) {
      if (!triggers.has(scope) && !typeScopes.has(scope))
        throw new Error(`separate_permits.${spec.id} scope ${scope} triggers no fee line, is not a fee_capture scope, and no permit type of it implies it`);
    }
    const inputs = separatePermitInputs(spec);
    if (spec.carries !== undefined && !Array.isArray(spec.carries)) throw new Error(`separate_permits.${spec.id}.carries must be a list`);
    for (const input of [...inputs, ...(spec.carries ?? [])]) {
      if (!captureInputs.has(input)) throw new Error(`separate_permits.${spec.id} input ${input} is not a fee_capture input`);
    }
    if (!spec.scopes?.length && !inputs.length)
      throw new Error(`separate_permits.${spec.id} needs scopes or inputs that say when it applies`);
    for (const key of [...(spec.scopes ?? []), ...inputs, ...(spec.carries ?? [])]) {
      if (claimed.has(key)) throw new Error(`separate_permits ${key} is filed under two permits`);
      claimed.add(key);
    }
    if (spec.over !== undefined && (!spec.over?.input || typeof spec.over.value !== 'number'))
      throw new Error(`separate_permits.${spec.id}.over requires an input and a numeric value`);
  }
}

/**
 * Validate + default a fee-schedule OBJECT (parsed from YAML, or read from the
 * store JSONB / a JSON snapshot). Lenient-in, strict-out. Pure — the YAML/JSON
 * I/O that produces `input` stays per-runtime; this shared check guarantees the
 * chatbot, the publish script, and the sandbox tool reject the same bad data.
 */
// Plan review: the building-wide rate, the optional exempt-through valuation, and the optional
// per-permit-type rate. Also checks each permit type's optional display label.
function validatePlanReviewOptions(building, permitTypes) {
  if (typeof building.plan_review_pct !== 'number')
    throw new Error('fee schedule missing building.plan_review_pct');
  if (building.plan_review_exempt_through_valuation !== undefined &&
      typeof building.plan_review_exempt_through_valuation !== 'number')
    throw new Error('building.plan_review_exempt_through_valuation must be numeric');
  validatePlanReviewSchedule(building.plan_review_schedule);
  for (const [permitType, cfg] of Object.entries(permitTypes ?? {})) {
    if (cfg?.label !== undefined && (typeof cfg.label !== 'string' || !cfg.label.trim()))
      throw new Error(`permit_types.${permitType}.label must be a non-empty string`);
    if (cfg?.plan_review_pct !== undefined && (typeof cfg.plan_review_pct !== 'number' || cfg.plan_review_pct < 0))
      throw new Error(`permit_types.${permitType}.plan_review_pct must be a non-negative number`);
    const prTrigger = cfg?.plan_review_of_scope_addons?.trigger_scope;
    if (prTrigger !== undefined && (typeof prTrigger !== 'string' || !prTrigger.trim()))
      throw new Error(`permit_types.${permitType}.plan_review_of_scope_addons.trigger_scope must be a non-empty string`);
    const prMin = cfg?.plan_review_of_scope_addons?.minimum;
    if (prMin !== undefined && (typeof prMin !== 'number' || prMin < 0))
      throw new Error(`permit_types.${permitType}.plan_review_of_scope_addons.minimum must be a non-negative number`);
    for (const [surchargeId, lineIds] of Object.entries(cfg?.surcharge_bases ?? {})) {
      if (!(building.surcharges ?? []).some((surcharge) => surcharge.id === surchargeId && surcharge.defer_until_scoped))
        throw new Error(`permit_types.${permitType}.surcharge_bases.${surchargeId} names no scoped surcharge`);
      if (!Array.isArray(lineIds) || lineIds.some((id) => typeof id !== 'string'))
        throw new Error(`permit_types.${permitType}.surcharge_bases.${surchargeId} must be a list of fee line ids`);
    }
  }
}

/** `unresolved_bands`: valuation ranges an adopted table leaves unpriced; each needs a note. */
function validateUnresolvedBands(bands, path) {
  for (const band of bands ?? []) {
    if ((band.from !== undefined && typeof band.from !== 'number') ||
        (band.up_to !== null && typeof band.up_to !== 'number') || !band.note)
      throw new Error(`${path}.unresolved_bands entries require numeric/null bounds and a note`);
  }
}

/** The band a valuation falls in, or undefined. */
function unresolvedBandFor(bands, valuation) {
  return (bands ?? []).find((band) =>
    valuation > (band.from ?? 0) && (band.up_to === null || valuation <= band.up_to));
}

/** `building.plan_review_schedule`: plan review priced from the city's own valuation table. */
function validatePlanReviewSchedule(schedule) {
  if (schedule === undefined) return;
  if (schedule?.method !== 'stepped' || !Array.isArray(schedule.brackets) || !schedule.brackets.length)
    throw new Error('building.plan_review_schedule must be method stepped with brackets');
  for (const bracket of schedule.brackets) {
    if (typeof bracket?.floor !== 'number' || (bracket.up_to !== null && typeof bracket.up_to !== 'number') ||
        typeof bracket.base !== 'number' || typeof bracket.per !== 'number' || typeof bracket.unit !== 'number')
      throw new Error('building.plan_review_schedule brackets require numeric floor, base, per, unit and a numeric/null up_to');
  }
  validateUnresolvedBands(schedule.unresolved_bands, 'building.plan_review_schedule');
  // A valuation between two brackets would otherwise price at the top bracket.
  for (let i = 1; i < schedule.brackets.length; i++) {
    const gapFrom = schedule.brackets[i - 1].up_to;
    const gapTo = schedule.brackets[i].floor;
    if (gapFrom === gapTo) continue;
    if (gapFrom === null || gapFrom > gapTo ||
        !(schedule.unresolved_bands ?? []).some((band) => (band.from ?? 0) <= gapFrom && band.up_to !== null && band.up_to >= gapTo))
      throw new Error(`building.plan_review_schedule brackets must be ascending, with any gap (${gapFrom} to ${gapTo}) covered by an unresolved band`);
  }
}

/** `statewide.smip_unstated_residential_stories`: a note, and only beside explicit classification. */
function validateSmipStoriesDefault(statewide) {
  const storiesDefault = statewide?.smip_unstated_residential_stories;
  if (storiesDefault === undefined) return;
  if (typeof storiesDefault?.note !== 'string' || !storiesDefault.note.trim())
    throw new Error('statewide.smip_unstated_residential_stories requires a note');
  if (statewide.smip_requires_explicit_classification !== true)
    throw new Error('statewide.smip_unstated_residential_stories applies only with smip_requires_explicit_classification');
}

/** `permit_types.*.school_fee`: true, false, or `own_lines` when the schedule already charges the districts' rates. */
function validateSchoolFeeFlags(permitTypes) {
  for (const [permitType, { school_fee: flag }] of Object.entries(permitTypes ?? {})) {
    if (flag != null && typeof flag !== 'boolean' && flag !== 'own_lines')
      throw new Error(`permit_types.${permitType}.school_fee must be true, false or own_lines`);
  }
}

/** `fee_line_groups`: each has an id and label, once; returns the ids. */
function validateLineGroups(groups) {
  const ids = new Set();
  for (const group of groups ?? []) {
    if (!group?.id || !group?.label)
      throw new Error('fee_line_groups entries require id and label');
    if (ids.has(group.id))
      throw new Error(`fee_line_groups.${group.id} is declared twice`);
    if (group.paid_separately !== undefined && (typeof group.paid_separately !== 'string' || !group.paid_separately.trim()))
      throw new Error(`fee_line_groups.${group.id}.paid_separately must be a sentence`);
    ids.add(group.id);
  }
  return ids;
}

export function validateFeeSchedule(input) {
  const obj = input;
  if (!obj || typeof obj !== 'object') throw new Error('fee schedule is not an object');
  if (!obj.city_slug) throw new Error('fee schedule missing city_slug');
  if (obj.impact_fee_rule_default !== undefined && !['ca_adu_exemption', 'confirm_at_intake', 'none'].includes(obj.impact_fee_rule_default))
    throw new Error('impact_fee_rule_default must be ca_adu_exemption, confirm_at_intake or none');
  if (obj.currency !== undefined && !FEE_CURRENCIES.includes(obj.currency))
    throw new Error(`fee schedule currency must be one of ${FEE_CURRENCIES.join(', ')}`);
  // ICC Building Valuation Data is published in US dollars: a minimum built from
  // it cannot price a schedule in another currency.
  if (scheduleCurrency(obj) !== 'USD' && obj.valuation?.minimum_icc_bvd)
    throw new Error('valuation.minimum_icc_bvd prices in US dollars; a non-USD schedule cannot use it');
  const effectiveFrom = scheduleEffectiveFrom(obj);
  if (!isIsoDate(effectiveFrom))
    throw new Error('fee schedule missing a valid effective_from (or legacy effective_date)');
  if (obj.effective_from !== undefined && obj.effective_date !== undefined && obj.effective_from !== obj.effective_date)
    throw new Error('fee schedule effective_from and legacy effective_date disagree');
  if (obj.effective_to !== undefined && obj.effective_to !== null) {
    if (!isIsoDate(obj.effective_to)) throw new Error('fee schedule effective_to must be null or YYYY-MM-DD');
    if (obj.effective_to < effectiveFrom) throw new Error('fee schedule effective_to precedes effective_from');
  }
  if (!obj.building?.permit_fee) throw new Error('fee schedule missing building.permit_fee');
  const m = obj.building.permit_fee.method;
  if (!['flat_band', 'stepped', 'area_band', 'area_stepped', 'confirm_at_intake'].includes(m))
    throw new Error(`unsupported building.permit_fee.method: ${String(m)}`);
  if (m === 'flat_band' && !obj.building.permit_fee.bands?.length)
    throw new Error('flat_band permit_fee missing bands');
  if (m === 'stepped' && !obj.building.permit_fee.brackets?.length)
    throw new Error('stepped permit_fee missing brackets');
  validatePermitFeeOptions(obj.building.permit_fee);
  if (obj.building.permit_fee.minimum !== undefined && !(typeof obj.building.permit_fee.minimum === 'number' && obj.building.permit_fee.minimum >= 0))
    throw new Error('building.permit_fee.minimum must be a non-negative number');
  validateSurchargeClamps(obj.building.surcharges);
  validateUnresolvedBands(obj.building.permit_fee.unresolved_bands, 'building.permit_fee');
  if (m === 'area_band') {
    const pf = obj.building.permit_fee;
    if (!pf.area_tables || typeof pf.area_tables !== 'object')
      throw new Error('area_band permit_fee missing area_tables');
    for (const [type, table] of Object.entries(pf.area_tables)) {
      if (Array.isArray(table)) {
        if (table.length === 0)
          throw new Error(`area_band area_tables.${type} must be a non-empty array`);
        for (const [index, band] of table.entries()) {
          if (typeof band?.permit !== 'number')
            throw new Error(`area_band area_tables.${type}[${index}] missing numeric permit`);
          if (band.plan_review !== undefined && typeof band.plan_review !== 'number')
            throw new Error(`area_band area_tables.${type}[${index}].plan_review must be numeric`);
        }
        continue;
      }
      if (!table || typeof table !== 'object')
        throw new Error(`area_band area_tables.${type} must be a legacy band array or fee table`);
      validateAreaFeeBands(table.permit, `area_tables.${type}.permit`);
      if (table.plan_review_building !== undefined)
        validateAreaFeeBands(table.plan_review_building, `area_tables.${type}.plan_review_building`);
      if (table.plan_review_planning !== undefined)
        validateAreaFeeBands(table.plan_review_planning, `area_tables.${type}.plan_review_planning`, true);
    }
    // Non-area permit types (commercial / alterations) fall through to the
    // valuation_fallback; without it they would silently compute a $0 permit fee.
    if (!pf.valuation_fallback?.method)
      throw new Error('area_band permit_fee missing valuation_fallback (needed for non-area permit types)');
  }
  if (m === 'area_stepped') {
    const pf = obj.building.permit_fee;
    if (!pf.area_tables || typeof pf.area_tables !== 'object')
      throw new Error('area_stepped permit_fee missing area_tables');
    for (const [type, brackets] of Object.entries(pf.area_tables))
      if (!Array.isArray(brackets) || brackets.length === 0)
        throw new Error(`area_stepped area_tables.${type} must be a non-empty array`);
    const split = obj.building.combined_fee_split;
    if (!split || typeof split.building_permit_pct !== 'number' || typeof split.plan_review_pct !== 'number')
      throw new Error('area_stepped building fees require combined_fee_split');
    if (Math.abs(split.building_permit_pct + split.plan_review_pct - 1) > 0.000001)
      throw new Error('area_stepped combined_fee_split must total 1');
  }
  validatePlanReviewOptions(obj.building, obj.permit_types);
  for (const [permitType, exemptThrough] of Object.entries(obj.statewide?.school_fee_exempt_through_sqft_by_permit_type ?? {})) {
    if (!permitType || typeof exemptThrough !== 'number' || !Number.isFinite(exemptThrough) || exemptThrough < 0)
      throw new Error('statewide.school_fee_exempt_through_sqft_by_permit_type entries require non-negative numeric thresholds');
  }
  validateSchoolFeeFlags(obj.permit_types);
  if (obj.statewide?.school_fee_is_district_rate !== undefined && typeof obj.statewide.school_fee_is_district_rate !== 'boolean')
    throw new Error('statewide.school_fee_is_district_rate must be boolean');
  if (obj.statewide?.school_fee_excludes_existing_habitable_conversion !== undefined &&
      typeof obj.statewide.school_fee_excludes_existing_habitable_conversion !== 'boolean')
    throw new Error('statewide.school_fee_excludes_existing_habitable_conversion must be boolean');
  if (obj.sewer_connection?.condition && !obj.sewer_connection.condition_group)
    throw new Error('sewer_connection.condition requires condition_group');
  validateSmipStoriesDefault(obj.statewide);
  const lineGroupIds = validateLineGroups(obj.fee_line_groups);
  const validateLineGroup = (entry, path) => {
    if (entry.line_group !== undefined && !lineGroupIds.has(entry.line_group))
      throw new Error(`${path}.line_group must name a fee_line_groups id`);
  };
  for (const addon of obj.scope_addons ?? []) {
    if (!addon?.id || !addon?.label || !addon?.trigger_scope)
      throw new Error('scope_addons entries require id, label, and trigger_scope');
    validateLineGroup(addon, `scope_addons.${addon.id}`);
    if (addon.outside_valuation !== true)
      throw new Error(`scope_addons.${addon.id}.outside_valuation must be true`);
    if ((typeof addon.amount === 'number') === Boolean(addon.rule))
      throw new Error(`scope_addons.${addon.id} must define exactly one of amount or rule`);
    validateDueAt(addon.due_at, `scope_addons.${addon.id}.due_at`);
    if (addon.rule) validateAddonRule(addon.rule, `scope_addons.${addon.id}.rule`);
    if (addon.rule?.omit_when_exempt !== undefined && typeof addon.rule.omit_when_exempt !== 'boolean')
      throw new Error(`scope_addons.${addon.id}.rule.omit_when_exempt must be boolean`);
    if (addon.confirm_note !== undefined && (typeof addon.confirm_note !== 'string' || !addon.confirm_note.trim()))
      throw new Error(`scope_addons.${addon.id}.confirm_note must be a non-empty string`);
  }
  for (const [owner, deposits] of [
    ['building', obj.building?.deposit],
    ['public_works', obj.public_works?.deposit],
  ]) {
    for (const deposit of deposits ?? []) {
      if (!deposit?.id || !deposit?.label || !deposit?.trigger_scope ||
          (typeof deposit.amount !== 'number' && typeof deposit.min !== 'number'))
        throw new Error(`${owner}.deposit entries require id, label, trigger_scope, and numeric amount or min`);
      validateDueAt(deposit.due_at, `${owner}.deposit.${deposit.id}.due_at`);
      validateLineGroup(deposit, `${owner}.deposit.${deposit.id}`);
    }
  }
  for (const fee of obj.excluded_fees ?? []) {
    if (!fee?.id || !fee?.label || !fee?.reason)
      throw new Error('excluded_fees entries require id, label, and reason');
  }
  for (const ask of obj.open_asks ?? []) {
    if (!ask?.id || !ask?.question || !ask?.status)
      throw new Error('open_asks entries require id, question, and status');
  }
  if (obj.review_trigger_definitions !== undefined) {
    const definitions = obj.review_trigger_definitions;
    if (definitions?.schema_version !== 1 || definitions?.city !== obj.city_slug ||
        !definitions?.trigger_scopes || !Array.isArray(definitions?.required_reviews)) {
      throw new Error('review_trigger_definitions must be the city\'s schema-v1 trigger data');
    }
    const known = new Set(Object.keys(definitions.trigger_scopes));
    for (const route of obj.fee_review_triggers ?? []) {
      for (const id of route.trigger_definition_ids ?? []) {
        if (!known.has(id)) throw new Error(`fee_review_triggers references unknown trigger definition ${id}`);
        if (!(route.trigger_scopes ?? []).includes(id)) {
          throw new Error(`fee_review_triggers ${route.review} must wire trigger definition ${id} to the same trigger_scope`);
        }
      }
    }
  }
  validatePlanningFees(obj);
  for (const spec of obj.site_fact_conditions ?? []) {
    if (!spec?.path || typeof spec.equals !== 'string' || !spec.equals || !spec?.condition || !spec?.condition_group)
      throw new Error('site_fact_conditions entries require path, string equals, condition, and condition_group');
  }
  for (const lookup of obj.external_lookups ?? []) {
    if (lookup?.kind !== 'arcgis_address_polygon_intersect' || !lookup?.id || !lookup?.condition_group ||
        !lookup?.address_service_url || !Number.isInteger(lookup?.address_layer) || !lookup?.address_search_fields?.length ||
        !lookup?.boundary_layer_url || !lookup?.out_fields?.length || !lookup?.matches?.length)
      throw new Error('external_lookups entries require a supported kind, ids, ArcGIS layer fields/URLs, and matches');
    for (const match of lookup.matches) {
      // `fields: {}` matches any intersecting feature (a one-polygon service area).
      if (!match?.condition || !match?.fields || typeof match.fields !== 'object' || Array.isArray(match.fields) ||
          Object.values(match.fields).some((value) => typeof value !== 'string'))
        throw new Error(`external_lookups.${lookup.id}.matches require a condition and string field values`);
    }
    if (lookup.outside_resolves !== undefined && typeof lookup.outside_resolves !== 'boolean')
      throw new Error(`external_lookups.${lookup.id}.outside_resolves must be a boolean`);
    validateLookupDisplay(lookup);
  }
  validateSeparatePermits(obj);
  validateFeeCapture(obj);
  validateConditionQuestions(obj);
  validateIccMinimum(obj.valuation?.minimum_icc_bvd);
  // Fill safe defaults for optional blocks.
  obj.statewide ??= {};
  obj.status ??= 'scaffolded';
  obj.valuation ??= { source: 'applicant_or_icc_bvd' };
  return obj;
}

/** Planning fee rows (flat, deposit, variable, known gaps) and the peer-review package metadata. */
function validatePlanningFees(obj) {
  const planningIds = new Set();
  const registerPlanningFee = (fee, path) => {
    if (!fee?.id || !fee?.label) throw new Error(`${path} entries require id and label`);
    if (planningIds.has(fee.id)) throw new Error(`duplicate planning fee id: ${fee.id}`);
    planningIds.add(fee.id);
  };
  for (const fee of obj.planning?.flat ?? []) {
    registerPlanningFee(fee, 'planning.flat');
    if (typeof fee.amount !== 'number') throw new Error(`planning.flat.${fee.id}.amount must be numeric`);
    if (fee.kind !== undefined && fee.kind !== 'flat') throw new Error(`planning.flat.${fee.id}.kind must be flat`);
    validateDueAt(fee.due_at, `planning.flat.${fee.id}.due_at`);
  }
  for (const fee of obj.planning?.deposit ?? []) {
    registerPlanningFee(fee, 'planning.deposit');
    if (fee.kind !== undefined && fee.kind !== 'actual_cost_deposit')
      throw new Error(`planning.deposit.${fee.id}.kind must be actual_cost_deposit`);
    if (fee.min !== undefined && typeof fee.min !== 'number')
      throw new Error(`planning.deposit.${fee.id}.min must be numeric`);
  }
  for (const fee of obj.planning?.variable ?? []) {
    registerPlanningFee(fee, 'planning.variable');
    if (!['percent_of_base', 'base_plus_actual_cost', 'base_plus_per_unit'].includes(fee.kind))
      throw new Error(`planning.variable.${fee.id}.kind is unsupported: ${String(fee.kind)}`);
    if (fee.kind === 'percent_of_base' && (typeof fee.pct !== 'number' || !fee.of?.length))
      throw new Error(`planning.variable.${fee.id} percent_of_base requires pct and of`);
    if (fee.kind === 'base_plus_actual_cost' && typeof fee.base !== 'number')
      throw new Error(`planning.variable.${fee.id} base_plus_actual_cost requires numeric base`);
    if (fee.kind === 'base_plus_per_unit' &&
        (typeof fee.base !== 'number' || typeof fee.per_unit !== 'number' || !fee.unit_label))
      throw new Error(`planning.variable.${fee.id} base_plus_per_unit requires base, per_unit, and unit_label`);
  }
  for (const fee of obj.planning?.known_gaps ?? []) {
    registerPlanningFee(fee, 'planning.known_gaps');
    if (fee.kind !== 'known_gap' || !fee.note)
      throw new Error(`planning.known_gaps.${fee.id} requires kind known_gap and a note`);
  }
  const peerReviewPackages = obj.planning?.peer_review_packages ?? [];
  if (!Array.isArray(peerReviewPackages))
    throw new Error('planning.peer_review_packages must be an array');
  const peerReviewPackageIds = new Set();
  const peerReviewStudyIds = new Set();
  for (const reviewPackage of peerReviewPackages) {
    if (!reviewPackage?.id || !reviewPackage?.label || !Array.isArray(reviewPackage.studies) || !reviewPackage.studies.length)
      throw new Error('planning.peer_review_packages entries require id, label, and non-empty studies');
    if (peerReviewPackageIds.has(reviewPackage.id))
      throw new Error(`duplicate planning peer-review package id: ${reviewPackage.id}`);
    peerReviewPackageIds.add(reviewPackage.id);
    for (const study of reviewPackage.studies) {
      if (!study?.id || !study?.label)
        throw new Error(`planning.peer_review_packages.${reviewPackage.id}.studies entries require id and label`);
      if (peerReviewStudyIds.has(study.id))
        throw new Error(`duplicate planning peer-review technical study id: ${study.id}`);
      peerReviewStudyIds.add(study.id);
    }
  }
  if (planningIds.has('peer_review') && peerReviewPackages.length === 0)
    throw new Error('planning.deposit.peer_review requires planning.peer_review_packages metadata');
}

/** A surcharge's optional per-line charging and its published minimum and maximum. */
function validateSurchargeClamps(surcharges) {
  for (const s of surcharges ?? []) {
    for (const key of ['minimum', 'maximum']) {
      if (s[key] !== undefined && !(typeof s[key] === 'number' && s[key] >= 0))
        throw new Error(`building.surcharges.${s.id}.${key} must be a non-negative number`);
    }
    if (s.per_line !== undefined && typeof s.per_line !== 'boolean')
      throw new Error(`building.surcharges.${s.id}.per_line must be boolean`);
    if (s.per_line && !s.defer_until_scoped)
      throw new Error(`building.surcharges.${s.id}.per_line applies only to a defer_until_scoped surcharge`);
  }
}

function validateDueAt(value, path) {
  if (value !== undefined && !FEE_DUE_AT.includes(value))
    throw new Error(`${path} must be one of ${FEE_DUE_AT.join(', ')}`);
}

function isIsoDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

function validateAddonRule(rule, path) {
  const supported = ['per_unit', 'percent_of_valuation', 'percent_of_lines', 'stepped', 'adu_proportional', 'lesser_of'];
  if (!supported.includes(rule?.type)) throw new Error(`${path}.type is unsupported: ${String(rule?.type)}`);
  if (rule.type === 'per_unit' && (typeof rule.rate !== 'number' || !rule.input))
    throw new Error(`${path} per_unit requires input and numeric rate`);
  if (rule.adu_impact !== undefined && (rule.adu_impact !== true || rule.type !== 'per_unit' || rule.input !== 'adu_sqft'))
    throw new Error(`${path}.adu_impact is true on a per_unit rule whose input is adu_sqft: an impact fee charged by the ADU's floor area`);
  if (rule.type === 'percent_of_valuation' && typeof rule.pct !== 'number')
    throw new Error(`${path} percent_of_valuation requires numeric pct`);
  if (rule.type === 'percent_of_lines' && (!rule.line_ids?.length || typeof rule.multiplier !== 'number'))
    throw new Error(`${path} percent_of_lines requires line_ids and numeric multiplier`);
  if (rule.type === 'stepped' && !rule.brackets?.length)
    throw new Error(`${path} stepped requires brackets`);
  if (rule.ask_when_zero !== undefined && (typeof rule.ask_when_zero !== 'boolean' || !['stepped', 'per_unit'].includes(rule.type)))
    throw new Error(`${path}.ask_when_zero is a boolean on a stepped or per_unit rule`);
  if (rule.type === 'adu_proportional' && typeof rule.full_amount !== 'number')
    throw new Error(`${path} adu_proportional requires full_amount`);
  if (rule.connection_amount !== undefined &&
      (rule.type !== 'adu_proportional' || !(rule.connection_amount > 0 && rule.connection_amount <= rule.full_amount)))
    throw new Error(`${path}.connection_amount is the part of an adu_proportional full_amount that is a connection fee or capacity charge`);
  if (rule.type === 'lesser_of' &&
      (!rule.first_input || typeof rule.first_rate !== 'number' || !rule.second_input || typeof rule.second_rate !== 'number'))
    throw new Error(`${path} lesser_of requires two inputs and two numeric rates`);
}

function validateAreaFeeBands(bands, path, flatOnly = false) {
  if (!Array.isArray(bands) || bands.length === 0)
    throw new Error(`area_band ${path} must be a non-empty array`);
  for (const [index, band] of bands.entries()) {
    const at = `${path}[${index}]`;
    const hasFlat = typeof band?.flat === 'number';
    const hasBase = typeof band?.base === 'number';
    const hasIncrement = typeof band?.per_100sqft === 'number';
    if (typeof band?.per_sqft === 'number') {
      if (flatOnly || hasFlat || hasIncrement || (band.min !== undefined && typeof band.min !== 'number'))
        throw new Error(`area_band ${at} per_sqft band takes only base and min beside it`);
      continue;
    }
    if (flatOnly) {
      if (!hasFlat || hasBase || hasIncrement)
        throw new Error(`area_band ${at} must be flat-only`);
    } else if (hasFlat === (hasBase || hasIncrement) || hasBase !== hasIncrement) {
      throw new Error(`area_band ${at} must define either flat or base + per_100sqft`);
    }
    if (hasBase && typeof band.from_sqft !== 'number')
      throw new Error(`area_band ${at} base + per_100sqft band missing from_sqft`);
  }
}

// ─────────────────────────── calculator ───────────────────────────

const RESIDENTIAL_TYPES = new Set([
  'adu',
  'jadu',
  'new_sfr',
  'sfr',
  'addition',
  'remodel',
  'residential-remodel',
  'residential-addition',
  'kitchen-bath-remodel',
]);

export function normalizePermitType(value) {
  const raw = String(value ?? '').trim().toLowerCase();
  const hyphenated = raw.replace(/[\s_]+/g, '-');
  const compact = hyphenated.replace(/[^a-z0-9]/g, '');

  if (compact === 'adu' || compact === 'accessorydwellingunit') return 'adu';
  if (compact === 'jadu' || compact === 'junioraccessorydwellingunit') return 'jadu';
  if ([
    'newsfr',
    'sfr',
    'newhome',
    'newsinglefamilyhome',
    'singlefamilyhome',
    'singlefamilyresidential',
    'singlefamilydwelling',
  ].includes(compact)) return 'new_sfr';
  if ([
    'addition',
    'residentialaddition',
    'homeaddition',
  ].includes(compact)) return 'addition';
  if ([
    'remodel',
    'residentialremodel',
    'alteration',
    'residentialalteration',
    'repair',
    'sfrrepair',
  ].includes(compact)) return 'remodel';
  if ([
    'commercialti',
    'tenantimprovement',
    'commercialtenantimprovement',
  ].includes(compact)) return 'commercial-ti';
  if ([
    'reroof',
    'roofing',
    'roofreplacement',
    'residentialreroof',
  ].includes(compact)) return 'reroof';
  if ([
    'garage',
    'carport',
    'detachedgarage',
    'residentialgarage',
    'garagecarport',
  ].includes(compact)) return 'detached-garage';
  if ([
    'solar',
    'solarpv',
    'photovoltaic',
    'residentialsolar',
  ].includes(compact)) return 'solar';
  if ([
    'commercialsolar',
    'commercialsolarpv',
    'commercialphotovoltaic',
  ].includes(compact)) return 'commercial-solar';
  if ([
    'swimmingpool',
    'pool',
    'spa',
    'poolspa',
    'swimmingpoolspa',
  ].includes(compact)) return 'swimming-pool';
  if (['demolitiononefamily', 'onefamilydemolition', 'sfrdemolition'].includes(compact)) return 'demolition-one-family';
  if (['demolitionmultifamily', 'multifamilydemolition'].includes(compact)) return 'demolition-multifamily';
  if (['demolitionsimplestructure', 'simplestructuredemolition'].includes(compact)) return 'demolition-simple-structure';
  if (['demolitionother', 'otherdemolition', 'demolitionotherthanstructure'].includes(compact)) return 'demolition-other';
  if (['drainagealteration', 'drainagepermit', 'drainagealterationpermit'].includes(compact)) return 'drainage-alteration';
  if (['grading', 'gradingpermit', 'gradingonly'].includes(compact)) return 'grading';
  if (['firesprinkleralarm', 'firesprinkleralarmmisc', 'buildingfiremisc', 'buildingfiresprinkleralarmmisc'].includes(compact)) return 'building-fire-misc';
  if (['electrical', 'electricalpermit'].includes(compact)) return 'electrical';
  if (['mechanical', 'mechanicalpermit'].includes(compact)) return 'mechanical';
  if (['plumbing', 'plumbingpermit'].includes(compact)) return 'plumbing';
  if ([
    'patiocover',
    'coveredpatio',
    'residentialpatiocover',
  ].includes(compact)) return 'patio-cover';

  return raw.replace(/\s+/g, '_');
}

// Permit types that carry exactly one scope of their own.
const SINGLE_SCOPES = new Map([
  ['detached-garage', 'detached_garage'],
  // Not deck_patio_shed: schedules that already price decks reach those lines
  // through an explicit scope, and keep doing so.
  ['deck', 'deck_permit'],
  ['solar', 'residential_solar'],
  // Its own scope, so a schedule can price restaurant work without reaching the
  // commercial-ti lines that key on commercial_tenant_improvement or remodel.
  ['restaurant-ti', 'restaurant_tenant_improvement'],
  ['commercial-solar', 'commercial_solar'],
  ['patio-cover', 'patio_cover'],
  ['swimming-pool', 'pool_spa'],
  ['grading', 'grading'],
  ['drainage-alteration', 'drainage_alteration'],
  ['building-fire-misc', 'building_fire_misc'],
]);

function inferredScopes(permitType, inputs) {
  const scopes = new Set(inputs.scopes ?? []);
  // Quantity keys are themselves explicit scope assertions. This lets a city
  // publish dozens of unit rows without showing every unrelated row whenever a
  // caller asks for a single outlet, fixture, appliance, or inspection item.
  for (const key of Object.keys(inputs.scopeQuantities ?? {})) scopes.add(key);
  if (permitType === 'new_sfr') {
    for (const scope of ['new_sfr', 'new_building', 'new_residential_unit', 'new_floor_area', 'construction_demolition']) scopes.add(scope);
  } else if (permitType === 'adu') {
    for (const scope of ['adu', 'new_building', 'new_residential_unit', 'new_floor_area', 'construction_demolition']) scopes.add(scope);
  } else if (permitType === 'jadu') {
    for (const scope of ['jadu', 'new_residential_unit', 'new_floor_area', 'construction_demolition']) scopes.add(scope);
  } else if (permitType === 'addition') {
    for (const scope of ['addition', 'new_floor_area', 'construction_demolition']) scopes.add(scope);
  } else if (permitType === 'remodel' || permitType === 'kitchen-bath-remodel') {
    for (const scope of ['remodel', 'construction_demolition']) scopes.add(scope);
  } else if (permitType === 'commercial-ti') {
    for (const scope of ['commercial_tenant_improvement', 'remodel', 'construction_demolition']) scopes.add(scope);
  } else if (permitType === 'commercial-new') {
    // A new commercial building (or addition) adds a building and floor area. Without these the
    // lines a schedule lists for commercial-new (trades, development and zoning reviews, impact
    // fees and excise taxes) never priced unless the caller passed the scopes by hand.
    // commercial_new is the scope of its own for lines only a new commercial building pays;
    // a residential line keyed on new_building or new_floor_area stays off it through permit_types.
    for (const scope of ['commercial_new', 'commercial_new_building', 'new_building', 'new_floor_area', 'construction_demolition']) scopes.add(scope);
  } else if (permitType === 'reroof') {
    for (const scope of ['reroof', 'construction_demolition']) scopes.add(scope);
  } else if (permitType.startsWith('demolition-')) {
    scopes.add(permitType.replace(/-/g, '_'));
  } else if (SINGLE_SCOPES.has(permitType)) {
    scopes.add(SINGLE_SCOPES.get(permitType));
  }
  return scopes;
}

function quantityFor(name, inputs, valuation, area) {
  const builtIn = {
    valuation,
    new_floor_area_sqft: inputs.newFloorAreaSqft ?? area,
    adu_sqft: inputs.aduSqft ?? area,
    new_dwelling_units: inputs.newDwellingUnits ?? (['adu', 'jadu', 'new_sfr'].includes(normalizePermitType(inputs.permitType)) ? 1 : null),
    primary_dwelling_sqft: inputs.primaryDwellingSqft,
  };
  const value = builtIn[name] ?? inputs.scopeQuantities?.[name];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/**
 * The schedule's plain-language question for an unresolved condition group,
 * offering only the options a fee line prices for this permit type (a
 * garage-conversion row priced only for ADUs is not offered on a new house).
 * Undefined when the schedule declares no question for the group.
 */
function conditionAsk(schedule, group, permitType) {
  const spec = (schedule.condition_questions ?? []).find((entry) => entry.group === group);
  if (!spec) return undefined;
  const priced = conditionsByGroupOf(schedule, permitType).get(group) ?? new Set();
  const options = spec.options
    .filter((option) => priced.has(option.condition))
    .map((option) => ({
      condition: option.condition,
      label: option.label,
      ...(option.default_when_unknown ? { defaultWhenUnknown: option.default_when_unknown } : {}),
    }));
  return options.length ? { group, question: spec.question, options } : undefined;
}

/**
 * Groups the person said they do not know: each is priced on the option the
 * schedule marks `default_when_unknown`, and the assumption is returned so the
 * estimate says what it priced. A group with no default stays unresolved (its
 * fee lines stay confirm-at-intake); a group already resolved is left alone.
 */
function applyUnknownConditionDefaults(schedule, inputs, permitType) {
  const assumptions = [];
  const unknown = inputs.unknownConditionGroups ?? [];
  if (!unknown.length) return { inputs, assumptions };
  const conditions = new Set(inputs.conditions ?? []);
  const resolved = new Set(inputs.resolvedConditionGroups ?? []);
  for (const group of unknown) {
    if (resolved.has(group)) continue;
    const option = conditionAsk(schedule, group, permitType)?.options.find((entry) => entry.defaultWhenUnknown);
    if (!option) continue;
    conditions.add(option.condition);
    resolved.add(group);
    assumptions.push({ group, condition: option.condition, note: option.defaultWhenUnknown.note, cite: option.defaultWhenUnknown.cite });
  }
  return { inputs: { ...inputs, conditions: [...conditions], resolvedConditionGroups: [...resolved] }, assumptions };
}

function conditionState(addon, inputs) {
  if (!addon.condition) return 'matched';
  const conditions = new Set(inputs.conditions ?? []);
  if (conditions.has(addon.condition)) return 'matched';
  if (addon.condition_group && !(inputs.resolvedConditionGroups ?? []).includes(addon.condition_group)) return 'unresolved';
  return 'not_matched';
}

/**
 * A rule's published range can stop short of the quantity (e.g. a row printed
 * only "1,001 To 2,500 Square Feet"). Above `withhold_above` the fee is not
 * priced; the line becomes a confirm-at-intake note instead of a charge.
 */
function withheldAbove(rule, quantity) {
  if (typeof rule.withhold_above === 'number' && quantity > rule.withhold_above) {
    return { note: rule.withhold_note ?? `The published calculation is incomplete above ${rule.withhold_above.toLocaleString()} units; confirm the operational amount with the city.` };
  }
  return null;
}

function evaluateAddon(addon, inputs, valuation, area, firm) {
  if (typeof addon.amount === 'number') return { amount: addon.amount, tag: 'computable_now' };
  const rule = addon.rule;
  if (rule.type === 'percent_of_valuation') {
    if (!(valuation > 0)) return { note: 'Provide the project valuation to compute this fee.', needs: ['valuation'] };
    return { amount: round2(valuation * rule.pct), tag: 'percent_of_base' };
  }
  if (rule.type === 'percent_of_lines') {
    const base = firm.filter((line) => rule.line_ids.includes(line.id)).reduce((sum, line) => sum + line.amount, 0);
    if (!(base > 0)) return { note: rule.missing_note ?? 'The referenced permit or plan-check fee must be resolved before this fee can be computed.' };
    let amount = base * rule.multiplier;
    if (typeof rule.minimum === 'number') amount = Math.max(amount, rule.minimum);
    if (typeof rule.maximum === 'number') amount = Math.min(amount, rule.maximum);
    return { amount: round2(amount), tag: 'percent_of_base' };
  }
  if (rule.type === 'stepped') {
    const quantity = quantityFor(rule.input ?? 'valuation', inputs, valuation, area);
    if (typeof quantity !== 'number' || quantity < 0 || (rule.ask_when_zero && quantity === 0)) return { note: `Provide ${rule.input ?? 'valuation'} to compute this fee.`, needs: [rule.input ?? 'valuation'] };
    const withheld = withheldAbove(rule, quantity);
    if (withheld) return withheld;
    return { amount: round2(steppedSchedule(quantity, rule.brackets) * (rule.multiplier ?? 1)), tag: 'computable_now' };
  }
  if (rule.type === 'per_unit') {
    const quantity = quantityFor(rule.input, inputs, valuation, area);
    if (typeof quantity !== 'number' || quantity < 0 || (rule.ask_when_zero && quantity === 0)) return { note: `Provide ${rule.input.replace(/_/g, ' ')} to compute this fee.`, needs: [rule.input] };
    if (typeof rule.min_input === 'number' && quantity < rule.min_input) return { skip: true };
    const withheld = withheldAbove(rule, quantity);
    if (withheld) return withheld;
    const unit = rule.unit ?? 1;
    const { area: charged, basis } = rule.adu_impact ? aduChargedArea(quantity, inputs) : { area: quantity };
    const adjustedQuantity = Math.max(0, charged - (rule.offset ?? 0));
    const count = rule.rounding === 'ceil' ? Math.ceil(adjustedQuantity / unit) : adjustedQuantity / unit;
    let amount = count * rule.rate;
    if (typeof rule.minimum === 'number') amount = Math.max(amount, rule.minimum);
    if (typeof rule.maximum === 'number') amount = Math.min(amount, rule.maximum);
    return { amount: round2(amount), tag: 'per_unit_lookup', basis };
  }
  if (rule.type === 'lesser_of') {
    const first = quantityFor(rule.first_input, inputs, valuation, area);
    const second = quantityFor(rule.second_input, inputs, valuation, area);
    // quantityFor returns null for a missing input, and `null >= 0` is true:
    // test for a number, or a missing input would price as a firm $0.
    const present = (value) => typeof value === 'number' && value >= 0;
    if (!present(first) || !present(second)) {
      return {
        note: `Provide ${rule.first_input.replace(/_/g, ' ')} and ${rule.second_input.replace(/_/g, ' ')} to compute the published lesser-of formula.`,
        needs: [[rule.first_input, first], [rule.second_input, second]].filter(([, value]) => !present(value)).map(([input]) => input),
      };
    }
    return { amount: round2(Math.min(first * rule.first_rate, second * rule.second_rate)), tag: 'per_unit_lookup' };
  }
  if (rule.type === 'adu_proportional') {
    const aduSqft = quantityFor(rule.input ?? 'adu_sqft', inputs, valuation, area);
    if (!(aduSqft > 0)) return { note: 'Provide the ADU floor area to classify this impact fee.', needs: [rule.input ?? 'adu_sqft'] };
    const exemptThrough = rule.exempt_through_sqft ?? 750;
    if (aduSqft <= exemptThrough) return rule.omit_when_exempt ? { skip: true } : { amount: 0, tag: 'exempt' };
    const primary = quantityFor(rule.primary_input ?? 'primary_dwelling_sqft', inputs, valuation, area);
    if (!(primary > 0)) return { note: `ADUs over ${exemptThrough} sq ft pay this fee proportionally to the primary dwelling; provide the primary dwelling area.`, needs: [rule.primary_input ?? 'primary_dwelling_sqft'] };
    // An impact fee does not include a connection fee or capacity charge (§66311.5(c)(2)), so that part keeps the whole area.
    const connection = rule.connection_amount ?? 0;
    // The State's ADU area rule never reaches a house addition priced on the same share.
    const wholeArea = connection === rule.full_amount || (rule.input ?? 'adu_sqft') !== 'adu_sqft';
    const { area: charged, basis } = wholeArea ? { area: aduSqft } : aduChargedArea(aduSqft, inputs);
    const amount = round2(((rule.full_amount - connection) * charged + connection * aduSqft) / primary);
    return { amount, tag: 'per_unit_lookup', basis };
  }
  return { note: 'Confirm this fee with the collecting division.' };
}

/** The labeled group a schedule puts a fee line in, spread onto the line. */
function lineGroup(schedule, entry) {
  const group = entry.line_group && schedule.fee_line_groups?.find((candidate) => candidate.id === entry.line_group);
  if (!group) return {};
  return { group: { id: group.id, label: group.label, ...(group.paid_separately ? { paid_separately: group.paid_separately } : {}) } };
}

function applyScopedFees(schedule, inputs, context, firm, confirm) {
  const scopes = inferredScopes(context.permitType, inputs);
  const captureGroups = schedule.fee_capture?.groups ?? [];
  const countedGroups = new Set(captureGroups
    .filter((group) => group.inputs.some((entry) => inputs.scopeQuantities?.[feeCaptureInputId(entry)] > 0))
    .map((group) => group.id));
  for (const group of captureGroups) {
    if (group.scope && countedGroups.has(group.id)) scopes.add(group.scope);
  }
  // A combination permit asserts its trade scopes and replaces the itemized unit rows.
  for (const scope of context.combinationTrades?.asserts_scopes ?? []) scopes.add(scope);
  const replacedGroups = context.combinationTrades?.replaces_capture_groups ?? [];
  const replacedInputs = new Set(captureGroups
    .filter((group) => replacedGroups.includes(group.id))
    .flatMap((group) => group.inputs.map(feeCaptureInputId)));
  const seenConfirm = new Set(confirm.map((line) => line.id));
  const addConfirm = (line) => {
    if (!seenConfirm.has(line.id)) {
      seenConfirm.add(line.id);
      confirm.push(line);
    }
  };
  // A trade the work includes but whose unit counts the packet does not state:
  // its base fee prices from the scope, and the counts are asked for, never assumed.
  // A permit type that already requires those counts asks for them itself.
  const requiredInputs = new Set(context.requiredAnyInputs ?? []);
  for (const group of captureGroups) {
    if (!group.scope || !scopes.has(group.scope) || replacedGroups.includes(group.id) || countedGroups.has(group.id)) continue;
    if (group.inputs.some((entry) => requiredInputs.has(feeCaptureInputId(entry)))) continue;
    const baseFee = (schedule.scope_addons ?? []).find((addon) => addon.trigger_scope === group.scope);
    const trade = group.label.toLowerCase();
    addConfirm({
      id: `counts_${group.id}`,
      label: `${group.label} unit counts`,
      note: `The work includes ${trade} work, but the packet states no ${trade} unit counts. Provide them to price the per-unit ${trade} fees.`,
      cite: baseFee?.cite,
      ownerDivision: baseFee?.owner_division,
      anyOfInputs: group.inputs.map(feeCaptureInputId),
    });
  }
  for (const addon of schedule.scope_addons ?? []) {
    if (!scopes.has(addon.trigger_scope)) continue;
    if (addon.permit_types?.length && !addon.permit_types.includes(context.permitType)) continue;
    if (replacedInputs.has(addon.trigger_scope) || replacedInputs.has(addon.rule?.input)) continue;
    const result = evaluateAddon(addon, inputs, context.valuation, context.area, firm);
    if (result.skip) continue;
    const state = conditionState(addon, inputs);
    if (state === 'not_matched') continue;
    if (state === 'unresolved') {
      context.unresolvedGroups.add(addon.condition_group);
      addConfirm({
        id: `condition_${addon.condition_group}`,
        label: addon.condition_label ?? 'Location-based fee applicability',
        note: addon.unresolved_note ?? 'Resolve the parcel against the adopted fee boundary before adding this fee.',
        cite: addon.cite,
        ownerDivision: addon.owner_division,
      });
      continue;
    }
    // A `confirm_note` add-on is priced, but staff decide whether the City collects it.
    const confirmNote = result.note ??
      (addon.confirm_note && `${addon.confirm_note} As entered: ${formatDollars(result.amount, { cents: true, currency: scheduleCurrency(schedule) })}.${result.basis ? ` ${result.basis}` : ''}`);
    if (confirmNote) {
      addConfirm({
        id: `scope_${addon.id}`,
        label: addon.label,
        note: confirmNote,
        cite: addon.cite,
        ownerDivision: addon.owner_division,
        ...(result.needs?.length ? { needsInputs: result.needs } : {}),
      });
      continue;
    }
    firm.push({
      id: addon.id,
      label: addon.label,
      amount: result.amount,
      tag: result.tag,
      dueAt: addon.due_at ?? 'issuance',
      cite: [addon.cite, result.basis].filter(Boolean).join(' ') || undefined,
      ownerDivision: addon.owner_division,
      surchargeIds: addon.surcharge_ids,
      ...lineGroup(schedule, addon),
    });
  }

  for (const [owner, deposits] of [
    ['Building', schedule.building?.deposit],
    ['Public Works', schedule.public_works?.deposit],
  ]) {
    for (const deposit of deposits ?? []) {
      if (!scopes.has(deposit.trigger_scope)) continue;
      if (deposit.permit_types?.length && !deposit.permit_types.includes(context.permitType)) continue;
      if (typeof deposit.amount === 'number') {
        firm.push({
          id: deposit.id,
          label: deposit.label,
          amount: deposit.amount,
          tag: 'computable_now',
          dueAt: deposit.due_at ?? 'issuance',
          cite: deposit.cite,
          ownerDivision: owner,
          refundable: deposit.refundable === true,
          ...lineGroup(schedule, deposit),
        });
      } else {
        addConfirm({
          id: deposit.id,
          label: deposit.label,
          note: deposit.note ?? 'Deposit billed against actual review cost; final amount is reconciled by the collecting division.',
          minDeposit: deposit.min,
          cite: deposit.cite,
          ownerDivision: owner,
        });
      }
    }
  }

  return scopes;
}

/** A surcharge deferred until scoped is charged on its base lines and on lines that carry it. */
function feedsScopedSurcharge(s, line) {
  return Boolean(s.base_line_ids?.includes(line.id) || line.surchargeIds?.includes(s.id) ||
    line.surchargeIds?.some((id) => s.base_surcharge_ids?.includes(id)));
}

/** A capture input's value on FeeInputs: a built-in field or a scope quantity. */
function captureInputValue(inputs, id) {
  const field = FEE_CAPTURE_BUILT_INS[id]?.field;
  const value = field ? inputs[field] : inputs.scopeQuantities?.[id];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function withoutCaptureInputs(inputs, ids) {
  const next = { ...inputs, scopeQuantities: { ...(inputs.scopeQuantities ?? {}) } };
  for (const id of ids) {
    const field = FEE_CAPTURE_BUILT_INS[id]?.field;
    if (field) delete next[field];
    else delete next.scopeQuantities[id];
  }
  return next;
}

/**
 * The screened record's own new floor area once a new ADU files on its own permit. The packet's
 * total can count the ADU, which would charge the house school and sewer fees on the ADU's area.
 * `icc_new_area_sqft` never does (the capture asks for this application's own area), so it says
 * whether the total still holds the ADU: only an ADU's worth of area no other new area explains
 * comes off. With no such figure the total stands as captured.
 */
function newAreaWithoutAdu(inputs) {
  const total = captureInputValue(inputs, 'new_floor_area_sqft');
  const own = captureInputValue(inputs, 'icc_new_area_sqft');
  const converted = captureInputValue(inputs, 'icc_conversion_area_sqft') ?? 0;
  const adu = (captureInputValue(inputs, 'adu_sqft') ?? 0) - converted;
  if (total === null || own === null || adu <= 0) return total;
  const explained = own + (captureInputValue(inputs, 'icc_garage_area_sqft') ?? 0) + (captureInputValue(inputs, 'icc_porch_area_sqft') ?? 0);
  // Sheets round to the square foot.
  return total - explained >= adu - 1 ? round2(total - adu) : total;
}

/**
 * The part of the altered area that is a new ADU's own: at most the ADU's area that is not a
 * conversion, and none when the packet says no existing living space is converted. The rest is the
 * house's remodel, which would otherwise price the ADU's application.
 */
function aduAlterationArea(inputs) {
  const altered = captureInputValue(inputs, 'icc_alteration_area_sqft');
  if (altered === null) return null;
  if (inputs.existingHabitableConversion === false) return 0;
  const adu = captureInputValue(inputs, 'adu_sqft');
  return adu === null ? altered : Math.min(altered, Math.max(0, adu - (captureInputValue(inputs, 'icc_conversion_area_sqft') ?? 0)));
}

/**
 * The FeeInputs of every City record the project files, the screened record
 * first. Each `separate_permits` entry that applies is its own record, priced
 * like one: its own permit type and valuation (`valuation_input`, the value on
 * its own application), the scopes and inputs it takes off the screened
 * record, and what every record shares (use, stories, location conditions, and
 * a percent-of-plan-review scope such as expedited review). Laguna's ledgers
 * show each record carries its own plan check, SMIP, SB 1473 and surcharges,
 * so a combined estimate cannot be split after the fact.
 *
 * An entry applies when one of its scopes does, or (with no scopes) when one of
 * its inputs or its valuation is above zero; `over` adds a threshold. It never
 * applies on a record of one of its own `permit_types`. The record is filed as
 * the entry's permit type that implies an applying scope (a shed demolition is
 * a simple-structure demolition record), else as `permit_type`.
 */
export function feeInputsByPermit(schedule, inputs) {
  const recordType = normalizePermitType(inputs.permitType);
  const scopes = inputs.scopes ?? [];
  const shared = new Set((schedule.scope_addons ?? [])
    .filter((addon) => addon.rule?.type === 'percent_of_lines')
    .map((addon) => addon.trigger_scope));
  let record = inputs;
  const separate = [];
  // A remodel prices its own alteration area. On a new-area record that area
  // is the separate ADU's interior work, so it moves with the ADU record.
  const alterationTypes = schedule.valuation?.minimum_icc_bvd?.alteration?.permit_types;
  const parentKeepsAlteration = Array.isArray(alterationTypes)
    && alterationTypes.some((type) => normalizePermitType(type) === recordType);
  for (const spec of schedule.separate_permits ?? []) {
    if (spec.permit_types?.some((type) => normalizePermitType(type) === recordType)) continue;
    const own = separatePermitInputs(spec);
    const applying = (spec.scopes ?? []).filter((scope) => scopes.includes(scope));
    const applies = spec.scopes?.length ? applying.length > 0 : own.some((id) => captureInputValue(inputs, id) > 0);
    if (!applies) continue;
    if (spec.over && !(captureInputValue(inputs, spec.over.input) > spec.over.value)) continue;
    const permitInputs = {
      permitType: spec.permit_types?.find((type) =>
        applying.some((scope) => inferredScopes(normalizePermitType(type), {}).has(scope))) ?? spec.permit_type,
      valuation: spec.valuation_input ? captureInputValue(inputs, spec.valuation_input) : null,
      structureUse: inputs.structureUse,
      stories: inputs.stories,
      constructionType: inputs.constructionType,
      conditions: inputs.conditions,
      resolvedConditionGroups: inputs.resolvedConditionGroups,
      asOf: inputs.asOf,
      adusOnLot: inputs.adusOnLot,
      scopes: scopes.filter((scope) => spec.scopes?.includes(scope) || shared.has(scope)),
      scopeQuantities: {},
    };
    const carryIds = (spec.carries ?? []).filter((id) => !(parentKeepsAlteration && id === 'icc_alteration_area_sqft'));
    for (const id of [...(spec.inputs ?? []), ...carryIds]) {
      const field = FEE_CAPTURE_BUILT_INS[id]?.field;
      if (field) permitInputs[field] = inputs[field];
      else if (inputs.scopeQuantities?.[id] !== undefined) permitInputs.scopeQuantities[id] = inputs.scopeQuantities[id];
    }
    separate.push({ id: spec.id, label: spec.label, inputs: permitInputs });
    const altered = captureInputValue(inputs, 'icc_alteration_area_sqft');
    record = withoutCaptureInputs(record, [...own, ...carryIds]);
    if (spec.inputs?.includes('adu_sqft')) {
      if (inputs.newFloorAreaSqft != null) record.newFloorAreaSqft = newAreaWithoutAdu(inputs);
      if (altered !== null && carryIds.includes('icc_alteration_area_sqft')) {
        const adus = aduAlterationArea(inputs);
        permitInputs.iccAlterationAreaSqft = adus;
        record.iccAlterationAreaSqft = round2(altered - adus);
      }
    }
    record.scopes = (record.scopes ?? []).filter((scope) => !spec.scopes?.includes(scope));
  }
  return [{ id: 'record', label: null, inputs: record }, ...separate];
}

/** `calcFees` for each record `feeInputsByPermit` returns, the screened record first. */
export function calcFeesByPermit(schedule, inputs) {
  return feeInputsByPermit(schedule, inputs).map((permit) => ({ ...permit, breakdown: calcFees(schedule, permit.inputs) }));
}

export function recomputeFeeTotals(breakdown) {
  for (const line of breakdown.firmLines) line.dueAt ??= 'issuance';
  const subtotalsByDueAt = Object.fromEntries(FEE_DUE_AT.map((dueAt) => [dueAt, 0]));
  for (const line of breakdown.firmLines) subtotalsByDueAt[line.dueAt] = round2(subtotalsByDueAt[line.dueAt] + line.amount);
  breakdown.subtotalsByDueAt = subtotalsByDueAt;
  breakdown.permitSubtotal = round2(subtotalsByDueAt.application + subtotalsByDueAt.issuance);
  breakdown.firmSubtotal = round2(breakdown.firmLines.reduce((sum, line) => sum + line.amount, 0));
  breakdown.buildingFirmLines = breakdown.firmLines.filter((line) => line.ownerDivision === 'Building');
  breakdown.otherAgencyLines = breakdown.firmLines.filter((line) => line.ownerDivision !== 'Building');
  breakdown.buildingNeedsDetails = breakdown.confirmAtIntake.filter((line) => line.ownerDivision === 'Building');
  breakdown.otherAgencyNeedsDetails = breakdown.confirmAtIntake.filter((line) => line.ownerDivision !== 'Building');
  breakdown.buildingSubtotal = round2(breakdown.buildingFirmLines.reduce((sum, line) => sum + line.amount, 0));
  breakdown.otherAgencySubtotal = round2(breakdown.otherAgencyLines.reduce((sum, line) => sum + line.amount, 0));
  return breakdown;
}

/** The per-permit issuance line, or null when the schedule or permit type charges none. */
function issuanceLine(b, ptCfg, rawPermitCount, buildingFeeAtIntake) {
  const permitCount = typeof rawPermitCount === 'number' ? Math.max(0, Math.floor(rawPermitCount)) : 1;
  if (ptCfg?.issuance === false || !(permitCount > 0) || !(b.issuance?.first > 0)) return null;
  if (buildingFeeAtIntake && b.issuance.independent !== true) return null;
  const issuanceAmount = b.issuance.first + Math.max(0, permitCount - 1) * (b.issuance.each_additional ?? 0);
  return {
    id: 'issuance',
    label: permitCount === 1 ? 'Permit issuance' : `Permit issuance (${permitCount} permits)`,
    amount: round2(issuanceAmount),
    tag: 'computable_now',
    cite: b.issuance.cite,
    ownerDivision: b.owner_division,
  };
}

/**
 * The valuation a record is priced on. The applicant's figure whenever one is
 * stated; a schedule whose ICC rule says `prices_on: higher` raises it to the
 * ICC figure, and `prices_on: table` always prices on the city's table figure.
 * With no applicant figure the ICC figure fills in, so the estimate
 * keeps moving; the applicant can replace it with their own. With no ICC rule,
 * the area at the ICC rate stands in. `icc` and `valuationCheck` carry the
 * comparison the Fees tab shows.
 */
function resolveValuation(schedule, inputs, permitType) {
  const applicant = typeof inputs.valuation === 'number' && inputs.valuation > 0 ? inputs.valuation : 0;
  const icc = iccValuation(schedule.valuation?.minimum_icc_bvd, inputs, permitType, (id) => captureInputValue(inputs, id));
  // A unit-cost line names the separate application the City files that work
  // on, unless this record is that application or the work is under the size
  // that needs one (grading of 20 CY or less stays on the building permit).
  for (const line of icc?.unitLines ?? []) {
    const spec = (schedule.separate_permits ?? []).find((entry) => entry.id === line.ownApplication);
    const ownRecord = spec?.permit_types?.some((type) => normalizePermitType(type) === permitType) || spec?.permit_type === permitType;
    const underThreshold = spec?.over && !(captureInputValue(inputs, spec.over.input) > spec.over.value);
    line.ownApplication = spec && !ownRecord && !underThreshold ? spec.label : null;
  }
  const valuationCheck = compareToIcc(applicant, icc, schedule.valuation?.minimum_icc_bvd);
  if (valuationCheck?.uses === 'icc') {
    const priced = `${icc.lines.map(iccLineMath).join(' + ')}, ${ICC_BVD_EDITIONS[icc.edition].label}`;
    return {
      valuation: icc.total,
      valuationSource: applicant > 0 ? 'icc_floor' : 'derived',
      valuationBasisNote: applicant > 0
        ? (schedule.valuation.minimum_icc_bvd.prices_on === 'table'
          ? `The city values this work from its own table, not the applicant's figure (${formatDollars(applicant)}), so the estimate uses ${priced}.`
          : `The applicant valuation (${formatDollars(applicant)}) is below the city's ICC minimum, which the city applies, so the estimate uses ${priced}.`)
        : `No valuation was given, so the estimate uses the ICC figure: ${priced}. The applicant can give their own valuation to replace it.`,
      icc,
      valuationCheck,
    };
  }
  const area = inputs.newFloorAreaSqft ?? inputs.aduSqft ?? null;
  const currency = scheduleCurrency(schedule);
  if (!applicant && area && area > 0 && currency !== 'USD') {
    // The ICC per-square-foot rates are US dollars; never price another currency on them.
    // A permit type priced from its own rows (a floor-area table) may still need a value for some rows.
    const pricedWithoutValue = schedule.permit_types?.[permitType]?.building_fee_rule === 'scope_addons_only';
    return {
      valuation: 0,
      valuationSource: 'none',
      valuationBasisNote: pricedWithoutValue
        ? 'No construction value was given. Fees priced from the floor area are shown below; any fee that depends on the construction value is listed with what is still needed.'
        : `No construction value was given. The ICC per-square-foot rates are in US dollars, so CrossBeam does not derive a ${currency} construction value from the floor area. Give the construction value to price the fees that depend on it.`,
      icc,
      valuationCheck,
    };
  }
  if (!applicant && area && area > 0) {
    const occupancy = iccOccupancyRow(inputs.occupancy) ?? defaultIccOccupancy(permitType);
    const constructionType = normalizeConstructionType(inputs.constructionType) ?? 'V-B';
    const derived = valuationFromArea(area, occupancy, constructionType);
    return {
      valuation: derived.valuation,
      valuationSource: 'derived',
      valuationBasisNote: `Estimated from ${area.toLocaleString()} sq ft at $${derived.rate.toFixed(2)}/sq ft (${ICC_BVD_EDITION}, ${occupancy}, Type ${constructionType}). Give a contractor bid value for a tighter number.`,
      icc,
      valuationCheck,
    };
  }
  const flagNote = valuationCheck?.flag && valuationCheck.ratio !== null
    ? `The applicant valuation is ${Math.floor(valuationCheck.ratio * 100)}% of the ICC figure (${formatDollars(icc.total)}), more than ${Math.round(ICC_FLAG_BAND * 100)}% ${valuationCheck.flag}. The estimate still uses the applicant figure.`
    : undefined;
  return { valuation: applicant, valuationSource: applicant ? 'applicant' : 'none', valuationBasisNote: flagNote, icc, valuationCheck };
}

function scopeAddonPlanReview(spec, firm, confirm, scopes, ownerDivision, currency) {
  if (!spec?.line_ids?.length) return;
  const base = firm.filter((line) => spec.line_ids.includes(line.id)).reduce((sum, line) => sum + line.amount, 0);
  if (base <= 0) return;
  const id = spec.id ?? 'plan_review_mep';
  const planFee = Math.max(round2(base * spec.pct), spec.minimum ?? 0);
  if (spec.trigger_scope && !scopes.has(spec.trigger_scope)) {
    confirm.push({
      id,
      label: spec.label ?? 'Plan review',
      note: `${spec.when_note ?? 'Charged only when the City plan-checks drawings for this work.'} If charged: ${formatDollars(planFee, { cents: true, currency })}. Not in the subtotal.`,
      cite: spec.cite,
      ownerDivision,
    });
    return;
  }
  firm.push({
    id,
    label: spec.label ?? `Plan review (${formatPercent(spec.pct)}% of permit fee)`,
    amount: planFee,
    tag: 'percent_of_base',
    dueAt: spec.due_at ?? 'application',
    cite: spec.cite,
    ownerDivision,
    surchargeIds: spec.surcharge_ids,
  });
}

/** A surcharge's percentage of its base, held to its published minimum and maximum. */
function clampedSurcharge(s, base) {
  let amount = base * s.pct;
  if (typeof s.minimum === 'number') amount = Math.max(amount, s.minimum);
  if (typeof s.maximum === 'number') amount = Math.min(amount, s.maximum);
  return round2(amount);
}

/**
 * The deferred (scoped) surcharges on the firm lines. A permit type can name the
 * lines a surcharge is charged on (EnerGov's stand-alone trade permit charges
 * Technology on its base fee and plan check, never on its unit rows).
 */
function scopedSurchargeLines(surcharges, surchargeBases, firm) {
  const lines = [];
  for (const s of surcharges ?? []) {
    if (!s.defer_until_scoped) continue;
    const ownBase = surchargeBases?.[s.id];
    // The permit type's own base replaces the schedule-wide one; a line that names
    // this surcharge itself (an extension or expedite fee) still carries it.
    const feeds = ownBase
      ? (line) => ownBase.includes(line.id) || Boolean(line.surchargeIds?.includes(s.id))
      : (line) => feedsScopedSurcharge(s, line);
    // `per_line`: one charge on each base line, each held to the minimum and
    // maximum (Alberta's Safety Codes Fee is 4% of each permit, $4.50 to $560).
    const bases = s.per_line
      ? firm.filter(feeds).filter((line) => line.amount > 0).map((line) => ({ id: `${s.id}__${line.id}`, label: `${s.label} on ${line.label} (${formatPercent(s.pct)}%)`, base: line.amount, dueAt: line.dueAt }))
      : [{ id: s.id, label: `${s.label} (${formatPercent(s.pct)}%)`, base: firm.filter(feeds).reduce((sum, line) => sum + line.amount, 0) }];
    for (const { id, label, base, dueAt } of bases) {
      if (!(base > 0)) continue;
      lines.push({ id, label, amount: clampedSurcharge(s, base), ...(dueAt ? { dueAt } : {}), tag: 'percent_of_base', cite: s.note, ownerDivision: s.owner_division });
    }
  }
  return lines;
}

/** A schedule can name the SMIP category for a permit type; otherwise the type decides. */
function smipIsResidential(ptCfg, isResidential) {
  return ptCfg?.smip_residential ?? isResidential;
}

/** Run a project through a city's schedule → itemized, two-bucket breakdown. */
export function calcFees(schedule, rawInputs) {
  const displayName = schedule.display_name ?? schedule.city_slug;
  const permitType = normalizePermitType(rawInputs.permitType);
  const { inputs, assumptions } = applyUnknownConditionDefaults(schedule, rawInputs, permitType);
  const isResidential = RESIDENTIAL_TYPES.has(permitType);
  const isAdu = permitType === 'adu' || permitType === 'jadu';
  const { valuation, valuationSource, valuationBasisNote, icc, valuationCheck } = resolveValuation(schedule, inputs, permitType);
  const area = inputs.newFloorAreaSqft ?? inputs.aduSqft ?? null;

  const firm = [];
  const confirm = [];
  const unresolvedGroups = new Set();
  const b = schedule.building;
  const ptCfg = schedule.permit_types?.[permitType];
  const buildingOwner = b.owner_division;
  const scopedOnly = ptCfg?.building_fee_rule === 'scope_addons_only';
  const unresolvedBuildingBand = unresolvedBandFor(b.permit_fee.unresolved_bands, valuation);
  const publishedBuildingRows = Array.isArray(b.permit_fee.published_rows)
    ? b.permit_fee.published_rows
    : [];
  const publishedBuildingRow = publishedBuildingRows.find((row) =>
    valuation >= (row.from ?? 0) && (row.up_to === null || valuation <= row.up_to));
  const buildingFeeAtIntake = !scopedOnly && (
    b.permit_fee.method === 'confirm_at_intake' ||
    ptCfg?.building_fee_rule === 'confirm_at_intake' ||
    (!ptCfg && b.permit_fee.unlisted_permit_types === 'confirm_at_intake') ||
    Boolean(unresolvedBuildingBand));

  // 2) Building permit + plan review + issuance (the computable core).
  let permitFee = 0;
  // Area-band cities (Newport): residential permit & plan review are flat dollars
  // keyed to project type + floor-area band, NOT a function of valuation. This
  // branch only runs when the schedule opts in (method 'area_band' AND a table
  // for this permit type); every valuation-based city (Laguna flat_band, Buena
  // Park stepped) falls straight through to the valuation path below, unchanged.
  const areaTable = b.permit_fee.method === 'area_band' ? b.permit_fee.area_tables?.[permitType] : null;
  const areaSteppedTable = b.permit_fee.method === 'area_stepped' ? b.permit_fee.area_tables?.[permitType] : null;
  const areaForBand = typeof area === 'number' && Number.isFinite(area) && area > 0 ? area : null;
  const legacyAreaBands = Array.isArray(areaTable) ? areaTable : null;
  const permitAreaBands = legacyAreaBands ?? areaTable?.permit ?? null;
  const hasSingleCatchAllAreaBand =
    permitAreaBands?.length === 1 &&
    (permitAreaBands[0].up_to_sqft === null || permitAreaBands[0].up_to_sqft === undefined);
  if (scopedOnly) {
    // The adopted schedule supplies this permit type through explicit flat or
    // unit rows in scope_addons. Do not fall through to a structure-valuation
    // formula merely because the caller also supplied a valuation.
  } else if (buildingFeeAtIntake) {
    const confirmationReason = unresolvedBuildingBand?.note ?? ptCfg?.building_fee_note ??
      b.permit_fee.reason ?? 'This permit type requires a city-specific fee determination at intake.';
    const publishedRowNote = publishedBuildingRow
      ? `Applicable published row ${publishedBuildingRow.row}: ${publishedBuildingRow.text}. `
      : '';
    confirm.push({
      id: 'building_permit',
      label: 'Building permit + plan review',
      note: `${publishedRowNote}${confirmationReason}`,
      cite: ptCfg?.building_fee_cite ?? b.permit_fee.cite,
      ownerDivision: buildingOwner,
    });
  } else if (areaTable && (areaForBand !== null || hasSingleCatchAllAreaBand)) {
    const feeArea = areaForBand ?? 1;
    if (legacyAreaBands) {
      const band = areaBand(feeArea, legacyAreaBands) ?? {};
      permitFee = band.permit ?? 0;
      firm.push({ id: 'building_permit', label: 'Building permit & inspection (per floor-area schedule)', amount: permitFee, tag: 'computable_now', cite: b.permit_fee.cite, ownerDivision: buildingOwner });
      if (typeof band.plan_review === 'number') {
        firm.push({ id: 'plan_review', label: 'Plan review (per floor-area schedule)', amount: band.plan_review, tag: 'computable_now', cite: b.plan_review_cite, ownerDivision: buildingOwner });
      }
    } else {
      permitFee = areaBandFee(feeArea, areaTable.permit);
      firm.push({ id: 'building_permit', label: 'Building permit & inspection (per floor-area schedule)', amount: permitFee, tag: 'computable_now', cite: b.permit_fee.cite, ownerDivision: buildingOwner });
      if (areaTable.plan_review_building) {
        firm.push({
          id: 'plan_review_building',
          label: 'Plan review - Building (per floor-area schedule)',
          amount: areaBandFee(feeArea, areaTable.plan_review_building),
          tag: 'computable_now',
          cite: b.permit_fee.cite,
          ownerDivision: buildingOwner,
        });
      }
      if (areaTable.plan_review_planning) {
        firm.push({
          id: 'plan_review_planning',
          label: 'Plan review - Planning (per floor-area schedule)',
          amount: areaBandFee(feeArea, areaTable.plan_review_planning),
          tag: 'computable_now',
          cite: b.permit_fee.cite,
          ownerDivision: b.planning_owner_division,
        });
      }
    }
  } else if (areaTable) {
    confirm.push({
      id: 'building_permit',
      label: 'Building permit + plan review',
      note: 'Provide the new or affected floor area (sq ft) to compute the adopted floor-area fee.',
      cite: b.permit_fee.cite,
      ownerDivision: buildingOwner,
    });
  } else if (areaSteppedTableApplies(areaSteppedTable, areaForBand)) {
    const combinedFee = areaSteppedSchedule(areaForBand ?? 0, areaSteppedTable);
    const split = b.combined_fee_split;
    permitFee = round2(combinedFee * split.building_permit_pct);
    const planFee = round2(combinedFee - permitFee);
    firm.push({
      id: 'building_permit',
      label: `Building permit & inspection (${Math.round(split.building_permit_pct * 100)}% of combined area fee)`,
      amount: permitFee,
      tag: 'computable_now',
      cite: b.permit_fee.cite,
      ownerDivision: buildingOwner,
    });
    firm.push({
      id: 'plan_review',
      label: `Plan review (${Math.round(split.plan_review_pct * 100)}% of combined area fee)`,
      amount: planFee,
      tag: 'percent_of_base',
      cite: b.permit_fee.cite,
      ownerDivision: buildingOwner,
    });
    if (b.permit_fee.assumption_note) {
      confirm.push({
        id: 'building_classification',
        label: 'Construction tier / occupancy classification',
        note: b.permit_fee.assumption_note,
        cite: b.permit_fee.cite,
      });
    }
  } else if (b.permit_fee.method === 'area_stepped') {
    confirm.push({
      id: 'building_permit',
      label: 'Building permit + plan review',
      note: areaSteppedTable
        ? 'Provide the new or affected floor area (sq ft) to compute the adopted area-stepped fee.'
        : ptCfg?.building_fee_note ?? 'This permit type is not represented by a single deterministic row in the adopted area schedule; confirm the classification with the city.',
      cite: ptCfg?.building_fee_cite ?? b.permit_fee.cite,
      ownerDivision: buildingOwner,
    });
  } else if (valuation > 0) {
    permitFee = buildingPermitFee(valuation, b.permit_fee);
    firm.push({ id: 'building_permit', label: 'Building permit fee', amount: permitFee, tag: 'computable_now', cite: b.permit_fee.cite, ownerDivision: buildingOwner });

    // A permit type may carry its own plan-review rate (0 = no plan review), and a
    // schedule may publish a valuation at or below which no plan review is charged.
    const planRate = ptCfg?.plan_review_pct ?? b.plan_review_pct;
    const planReviewCharged = planRate > 0 &&
      !(typeof b.plan_review_exempt_through_valuation === 'number' && valuation <= b.plan_review_exempt_through_valuation);
    const planSchedule = b.plan_review_schedule;
    if (planSchedule && ptCfg?.plan_review_pct !== 0) {
      const planLine = { id: 'plan_review', label: 'Plan review (valuation table)', cite: planSchedule.cite, ownerDivision: buildingOwner };
      const unresolvedPlanBand = unresolvedBandFor(planSchedule.unresolved_bands, valuation);
      if (unresolvedPlanBand) confirm.push({ ...planLine, note: unresolvedPlanBand.note });
      else firm.push({ ...planLine, amount: steppedSchedule(valuation, planSchedule.brackets), tag: 'computable_now' });
    } else if (planReviewCharged) {
      let planFee = round2(permitFee * planRate);
      if (b.plan_review_min) planFee = Math.max(planFee, b.plan_review_min);
      firm.push({ id: 'plan_review', label: `Plan review (${Math.round(planRate * 100)}% of permit fee)`, amount: planFee, tag: 'percent_of_base', cite: b.plan_review_cite, ownerDivision: buildingOwner });
    }
  } else {
    confirm.push({ id: 'building_permit', label: 'Building permit + plan review', note: 'Provide the project valuation or new floor area (sq ft) and I can compute these exactly.', ownerDivision: buildingOwner });
  }

  // Some schedules publish issuance independently from an unresolved permit
  // calculation. Preserve the historical all-or-intake behavior unless the
  // authored city schedule explicitly opts into that independent row.
  const issuance = issuanceLine(b, ptCfg, inputs.permitCount, buildingFeeAtIntake);
  if (issuance) firm.push(issuance);

  // 3) Trade permits (new construction; gated on combination scope).
  const isCombination = inputs.isCombinationPermit ?? ptCfg?.combination_trades ?? Boolean(ptCfg);
  // A combination permit can stand in for the itemized trade unit rows and carry
  // its own trade scopes; the schedule says which (trades_new.*).
  let combinationTrades = null;
  if (permitFee > 0 && b.trades_new && isCombination) {
    const t = b.trades_new;
    if (typeof t.combination_pct === 'number') {
      firm.push({ id: 'trades', label: `Combination M/E/P permit (${Math.round(t.combination_pct * 100)}% of permit fee, new construction)`, amount: round2(permitFee * t.combination_pct), tag: 'percent_of_base', cite: t.cite, ownerDivision: buildingOwner });
      combinationTrades = t;
    } else {
      if (t.electrical_pct) firm.push({ id: 'electrical', label: `Electrical permit (${Math.round(t.electrical_pct * 100)}% of permit fee)`, amount: round2(permitFee * t.electrical_pct), tag: 'percent_of_base', cite: t.cite, ownerDivision: buildingOwner });
      if (t.plumbing_pct) firm.push({ id: 'plumbing', label: `Plumbing permit (${Math.round(t.plumbing_pct * 100)}% of permit fee)`, amount: round2(permitFee * t.plumbing_pct), tag: 'percent_of_base', cite: t.cite, ownerDivision: buildingOwner });
      if (t.mechanical_pct) firm.push({ id: 'mechanical', label: `Mechanical permit (${Math.round(t.mechanical_pct * 100)}% of permit fee)`, amount: round2(permitFee * t.mechanical_pct), tag: 'percent_of_base', cite: t.cite, ownerDivision: buildingOwner });
    }
  }
  if (isCombination && b.trades_confirm_at_intake) {
    confirm.push({
      id: 'trades',
      label: 'Electrical / plumbing / mechanical permits',
      note: b.trades_confirm_at_intake,
      ownerDivision: buildingOwner,
    });
  }

  // 4) Energy / NPDES (city-specific, % of building permit).
  if (permitFee > 0 && b.energy_pct) firm.push({ id: 'energy', label: `California Energy compliance (${Math.round(b.energy_pct * 100)}% of permit fee)`, amount: round2(permitFee * b.energy_pct), tag: 'percent_of_base' });
  if (permitFee > 0 && b.npdes_pct) firm.push({ id: 'npdes', label: `NPDES / water-quality (${Math.round(b.npdes_pct * 100)}% of permit fee)`, amount: round2(permitFee * b.npdes_pct), tag: 'percent_of_base' });

  // 5) State-mandated layer (default-on).
  // `bsasrf_only`: a record that pays SB 1473 on its valuation but no SMIP (a grading permit).
  const statewideFeesApply = ptCfg?.statewide_fees !== false;
  if (statewideFeesApply && ptCfg?.statewide_fees !== 'bsasrf_only' && valuation > 0 && schedule.statewide.smip !== false) {
    const explicitSmip = schedule.statewide.smip_requires_explicit_classification === true;
    const explicitUse = ['residential', 'nonresidential'].includes(inputs.structureUse) ? inputs.structureUse : null;
    const explicitStories = typeof inputs.stories === 'number' && Number.isFinite(inputs.stories) && inputs.stories >= 1
      ? inputs.stories
      : null;
    // A schedule may price a residential building with unstated stories at the
    // residential rate, when the city's own ledgers always charge that rate.
    // `null <= 3` is true, so the unstated case has to be named on its own.
    const unstatedResidential = explicitUse === 'residential' && explicitStories === null;
    const storiesDefault = explicitSmip && unstatedResidential
      ? schedule.statewide.smip_unstated_residential_stories ?? null
      : null;
    const needsClassification = explicitSmip && !storiesDefault && (!explicitUse || unstatedResidential);
    if (!needsClassification) {
      const residentialCategory = explicitSmip
        ? explicitUse === 'residential' && (unstatedResidential || explicitStories <= 3)
        : smipIsResidential(ptCfg, isResidential);
      const smipCite = residentialCategory
        ? schedule.statewide.smip_cite ?? 'CGS'
        : schedule.statewide.smip_other_cite ?? 'Cal. Pub. Res. Code §2705(a)(2)';
      firm.push({
        id: 'smip',
        label: 'SMIP (state strong-motion fee)',
        amount: smip(
          valuation,
          residentialCategory,
          schedule.statewide.smip_residential_rate,
          schedule.statewide.smip_other_rate,
        ),
        tag: 'computable_now',
        cite: storiesDefault ? `${smipCite} · ${storiesDefault.note}` : smipCite,
        ownerDivision: schedule.statewide.smip_owner_division,
      });
    } else {
      // Ask only for the part that is missing: the use, or (use known, so residential) the stories.
      const note = explicitUse
        ? 'Provide the number of stories of the building after the work. A residential building of one to three stories uses the residential rate; a taller one uses the statewide other-building rate.'
        : 'Provide whether the building is residential or nonresidential, and for a residential building its number of stories after the work. A residential building of one to three stories uses the residential rate; other buildings use the statewide other-building rate.';
      confirm.push({ id: 'smip', label: 'SMIP (state strong-motion fee)', note, cite: schedule.statewide.smip_cite, ownerDivision: schedule.statewide.smip_owner_division });
    }
  }
  if (statewideFeesApply && valuation > 0 && schedule.statewide.bsasrf !== false) {
    firm.push({ id: 'bsasrf', label: 'CA Building Standards fee (SB 1473)', amount: bsasrf(valuation), tag: 'computable_now', cite: schedule.statewide.bsasrf_cite, ownerDivision: schedule.statewide.bsasrf_owner_division });
  }

  // 6) City surcharges (% of the specified base lines).
  if (ptCfg?.surcharges !== false) {
    for (const s of b.surcharges ?? []) {
      if (s.defer_until_scoped) continue;
      const base = sumLines(firm, s.of);
      if (base > 0) firm.push({ id: s.id, label: `${s.label} (${formatPercent(s.pct)}%)`, amount: clampedSurcharge(s, base), tag: 'percent_of_base', cite: s.note, ownerDivision: s.owner_division });
    }
  }

  // 7) School fee (per sq ft, set and collected by the school district).
  const schoolByDistrict = applySchoolFee(schedule, { inputs, permitType, area: schoolFeeArea({ ...inputs, permitType }), isResidential, scheduleFlag: ptCfg?.school_fee }, firm, confirm);

  // 8) Sewer connection (per the city's own table; additions ≥ min area).
  const sc = schedule.sewer_connection;
  const sewerApplies = ptCfg?.sewer_connection ?? (!ptCfg && (isAdu || permitType === 'new_sfr'));
  const sewerMinArea = isAdu ? (sc?.adu_min_area_sqft ?? sc?.applies_min_area_sqft ?? 500) : (sc?.applies_min_area_sqft ?? 500);
  const sewerState = sc ? conditionState(sc, inputs) : 'not_matched';
  // An unknown area cannot rule the fee out, so the location question stays open.
  // A known 0 sq ft (no new area) rules it out.
  if (sc && sewerApplies && (area == null || area >= sewerMinArea) && sewerState === 'unresolved') {
    confirm.push({
      id: `condition_${sc.condition_group}`,
      label: sc.condition_label ?? 'Sewer connection applicability',
      note: sc.unresolved_note ?? 'Confirm whether the project is served by the applicable sewer system before adding this fee.',
      cite: sc.cite,
      ownerDivision: sc.owner_division,
    });
    unresolvedGroups.add(sc.condition_group);
  } else if (sc && sewerApplies && area && area >= sewerMinArea && sewerState === 'matched') {
    if ((isAdu || ['addition', 'remodel'].includes(permitType)) && sc.adu_addition_per_100sqft) {
      firm.push({ id: 'sewer', label: `Sewer connection ($${sc.adu_addition_per_100sqft}/100 sq ft)`, amount: round2((area / 100) * sc.adu_addition_per_100sqft), tag: 'per_unit_lookup', cite: sc.cite, ownerDivision: sc.owner_division });
    } else if (permitType === 'new_sfr' && sc.single_family_per_unit) {
      firm.push({ id: 'sewer', label: 'Sewer connection (per dwelling unit)', amount: sc.single_family_per_unit, tag: 'per_unit_lookup', cite: sc.cite, ownerDivision: sc.owner_division });
    }
  }

  // 9) Impact fees — exempt (ADU), or named confirm-at-intake.
  const rule = ptCfg?.impact_fee_rule ?? schedule.impact_fee_rule_default ?? (isAdu ? 'ca_adu_exemption' : 'confirm_at_intake');
  if (rule === 'ca_adu_exemption') {
    const aduArea = inputs.aduSqft ?? area ?? null;
    if (aduArea && aduArea > 0) {
      const exemption = aduImpactFee(aduArea, inputs.primaryDwellingSqft, inputs);
      if (aduArea <= 750) {
        firm.push({ id: 'impact_fees', label: 'Development impact fees', amount: exemption.amount, tag: 'exempt', cite: 'Gov. Code §66311.5' });
      }
      confirm.push({
        id: 'impact_note',
        label: aduArea <= 750 ? 'Impact-fee exemption' : 'Development impact fees',
        note: exemption.note,
        cite: 'Gov. Code §66311.5',
        ...(aduArea > 750 && !(inputs.primaryDwellingSqft > 0) ? { needsInputs: ['primary_dwelling_sqft'] } : {}),
      });
    } else {
      confirm.push({
        id: 'impact_note',
        label: 'ADU impact-fee exemption',
        note: 'Provide the ADU floor area to classify the impact-fee rule: ADUs 750 sq ft or smaller are exempt; larger ADUs are charged proportionally to the primary dwelling, from January 1, 2027 only on the area above 750 sq ft.',
        cite: 'Gov. Code §66311.5',
        needsInputs: ['adu_sqft'],
      });
    }
  } else if (rule === 'confirm_at_intake') {
    // A schedule can name the school fee here because it holds no rate; the district's own line says it better.
    const listed = (ptCfg?.impact_fee_names ?? []).filter((name) => !(schoolByDistrict && /school/i.test(name)));
    const names = listed.length ? listed.join(', ') : 'traffic, parks, drainage, public facilities';
    confirm.push({ id: 'impact_fees', label: 'Development impact fees', note: `Apply to net-new units / added floor area (${names}). City- and district-specific, set by nexus study — confirmed at intake. Remodels with no added sq ft owe $0.` });
  }

  // 10) Utility capacity (separate agencies — always confirm).
  if (!schedule.output_policy?.other_agencies_only_when_triggered || (inputs.scopes ?? []).includes('utility_capacity')) {
    confirm.push({ id: 'utility', label: 'Water / sewer capacity & connection (other agencies)', note: 'Charged by the serving water/sanitation district by meter size or EDU — confirm a will-serve quote with the district.', ownerDivision: 'Other agency' });
  }

  // 11) Planning entitlements — flat (firm, "if required") + deposits (confirm).
  if (schedule.planning?.flat?.length && !schedule.output_policy?.planning_only_when_routed) {
    const flatRefs = schedule.planning.flat.map((f) => `${f.label} $${f.amount.toLocaleString()}`).join(' · ');
    confirm.push({ id: 'planning_flat', label: 'Planning / entitlement fees (if your project needs them)', note: `Flat city fees — added only if the project triggers them: ${flatRefs}.`, ownerDivision: 'Planning' });
  }
  if (!schedule.output_policy?.planning_only_when_routed) for (const d of schedule.planning?.deposit ?? []) {
    confirm.push({ id: `deposit_${d.id}`, label: d.label, note: d.note ?? 'Deposit billed hourly against actual cost — final amount set at intake.', minDeposit: d.min, ownerDivision: 'Planning' });
  }

  // 12) Data-driven scope add-ons, refundable deposits, conditionally located
  // fees, and structured exclusions/open questions. No city-specific branches.
  const scopes = applyScopedFees(schedule, inputs, { permitType, valuation, area, combinationTrades, requiredAnyInputs: ptCfg?.required_any_inputs, unresolvedGroups }, firm, confirm);
  scopeAddonPlanReview(ptCfg?.plan_review_of_scope_addons, firm, confirm, scopes, buildingOwner, scheduleCurrency(schedule));
  if (ptCfg?.required_any_inputs?.length) {
    const hasAnyInput = ptCfg.required_any_inputs.some((input) => quantityFor(input, inputs, valuation, area) !== null);
    if (!hasAnyInput) {
      confirm.push({
        id: 'building_permit',
        label: ptCfg.required_inputs_label ?? 'Building permit quantities',
        note: ptCfg.building_fee_note ?? `Provide at least one applicable published quantity: ${ptCfg.required_any_inputs.join(', ')}.`,
        cite: ptCfg.building_fee_cite,
        ownerDivision: buildingOwner,
        anyOfInputs: [...ptCfg.required_any_inputs],
      });
    }
  }
  if (ptCfg?.surcharges !== false) firm.push(...scopedSurchargeLines(b.surcharges, ptCfg?.surcharge_bases, firm));
  if (unresolvedBuildingBand?.ask_scope) scopes.add(unresolvedBuildingBand.ask_scope);
  // Once the address's own districts answer the school fee, the city's "school" exclusion and question are settled.
  const settled = ({ id }) => schoolByDistrict && id === 'school';
  const openAsks = (schedule.open_asks ?? []).filter((ask) => !settled(ask)).filter((ask) =>
    !ask.trigger_scopes?.length || ask.trigger_scopes.some((scope) => scopes.has(scope)));

  const breakdown = {
    city: schedule.city_slug,
    displayName,
    permitType,
    currency: scheduleCurrency(schedule),
    status: schedule.status,
    effectiveDate: scheduleEffectiveFrom(schedule),
    valuation,
    valuationSource,
    valuationBasisNote,
    icc,
    valuationCheck,
    departmentScoped: schedule.output_policy?.building_subtotal_only === true,
    firmLines: firm,
    firmSubtotal: 0,
    permitSubtotal: 0,
    subtotalsByDueAt: { application: 0, issuance: 0, certificate_of_occupancy: 0 },
    confirmAtIntake: confirm,
    excludedFees: (schedule.excluded_fees ?? []).filter((fee) => !settled(fee)),
    openAsks,
    // One plain question per unresolved condition group the schedule words for the applicant.
    conditionAsks: [...unresolvedGroups].flatMap((group) => conditionAsk(schedule, group, permitType) ?? []),
    assumptions,
    source: { resolution: schedule.source.resolution, url: schedule.source.url },
    escalatorNote: schedule.escalator?.note,
  };
  return recomputeFeeTotals(breakdown);
}

/**
 * The school fee. With the address's school districts on the schedule (school-fees.mjs), each district's own
 * share. Otherwise the schedule's one rate for the city, which is the State's ceiling unless the schedule says
 * it is the district's. Paid to the school district, which certifies payment before the permit issues
 * (Ed. Code 17620); in Oregon the city collects it for the district (ORS 320.170). Returns true when the districts priced the fee.
 */
function applySchoolFee(schedule, { inputs, permitType, area, isResidential, scheduleFlag }, firm, confirm) {
  const { statewide } = schedule;
  const conversion = inputs.existingHabitableConversion === true;
  const at = statewide.school_districts;
  const residential = isResidential || permitType === 'multi-unit-residential';
  const byDistrict = schoolFeesFor(at, { permitType, area, residential, day: pricingDay(inputs.asOf), scheduleFlag, conversion });
  const boundary = byDistrict.lines?.length ? schoolBoundaryNote(at) : null;
  if (boundary) confirm.push({ id: 'school_boundary', label: 'School district at this address', note: boundary, ownerDivision: 'School district' });
  if (at?.districts.length && byDistrict.lines) {
    for (const line of byDistrict.lines) firm.push({ ...line, tag: 'per_unit_lookup', paidToOtherAgency: statewide.school_fee_collected_by_city !== true });
    return byDistrict.owed;
  }

  // With no district rate, a size the city's schedule lists as free stays free.
  const freeHere = area <= (statewide.school_fee_exempt_through_sqft_by_permit_type?.[permitType] ?? -1);
  const cityLine = citySchoolLine(statewide, { permitType, area, residential, scheduleFlag, conversion, missing: byDistrict.missing });
  if (cityLine) firm.push(cityLine);
  if (cityLine && at && !at.districts.length) confirm.push({ id: 'school_district_unknown', label: 'School district at this address', note: districtNotFoundNote(at), ownerDivision: 'School district' });
  // A schedule that carries the district's own rate stands; any other missing rate is said out loud.
  if (byDistrict.missing.length && !freeHere && !(cityLine && statewide.school_fee_is_district_rate)) {
    confirm.push({ id: 'school_rate', label: 'School district fee', note: missingSchoolRateNote(at, byDistrict), ownerDivision: 'School district' });
  }
  return false;
}

/** The school line from the city schedule's own rate, or null when it holds none or the work is free. */
function citySchoolLine(statewide, { permitType, area, residential, scheduleFlag, conversion, missing }) {
  const rate = residential ? statewide.school_fee_residential_per_sqft : statewide.school_fee_commercial_per_sqft;
  if (!area || !rate || scheduleFlag === 'own_lines' || !(scheduleFlag ?? residential)) return null;
  if (conversion && statewide.school_fee_excludes_existing_habitable_conversion === true) return null;
  const exemptThrough = statewide.school_fee_exempt_through_sqft_by_permit_type?.[permitType];
  // The first area charged. The law frees an addition of 500 sq ft or less, and an ADU under 500.
  const minArea = Math.max(statewide.school_fee_min_area_sqft ?? 500, permitType === 'addition' ? 501 : 0);
  if (typeof exemptThrough === 'number' ? area <= exemptThrough : area < minArea) return null;
  const sum = `$${rate.toFixed(2)}/sq ft × ${area.toLocaleString()} sq ft`;
  const name = statewide.school_fee_name ?? 'School developer fee';
  const setBy = missing.length ? `set by ${missing.join(' and ')}` : 'district-set';
  return {
    id: 'school',
    label: statewide.school_fee_is_district_rate ? `${name} (${sum}, the district's rate)` : `${name} (≤ ${sum} — ${setBy}, often lower)`,
    amount: round2(area * rate),
    tag: 'per_unit_lookup',
    cite: statewide.school_fee_cite,
    ownerDivision: statewide.school_fee_owner_division,
    paidToOtherAgency: statewide.school_fee_collected_by_city !== true,
  };
}

function sumLines(lines, of) {
  return lines
    .filter((l) => {
      if (of.includes('building_permit') && l.id === 'building_permit') return true;
      if (of.includes('plan_review') && ['plan_review', 'plan_review_building', 'plan_review_planning'].includes(l.id)) return true;
      if (of.includes('trades') && ['trades', 'electrical', 'plumbing', 'mechanical'].includes(l.id)) return true;
      if (of.includes('energy_npdes') && ['energy', 'npdes'].includes(l.id)) return true;
      return false;
    })
    .reduce((sum, l) => sum + l.amount, 0);
}

// ── City-slug resolution ──
export function resolveFeeCity(rawCity) {
  if (!rawCity) return { slug: null, displayName: 'that city' };
  const normalized = rawCity.trim().toLowerCase().replace(/_/g, '-');
  const compact = normalized.replace(/[^a-z0-9]/g, '');
  if (/^(laguna-?beach|lagunabeach(ca|california)?|cityoflagunabeach(ca|california)?)$/.test(compact) || normalized === 'laguna-beach')
    return { slug: 'laguna-beach', displayName: 'Laguna Beach' };
  if (/^(buena-?park|buenapark(ca|california)?|cityofbuenapark(ca|california)?)$/.test(compact) || normalized === 'buena-park')
    return { slug: 'buena-park', displayName: 'Buena Park' };
  if (/^(newport-?beach|newportbeach(ca|california)?|cityofnewportbeach(ca|california)?)$/.test(compact) || normalized === 'newport-beach')
    return { slug: 'newport-beach', displayName: 'Newport Beach' };
  if (/^(costa-?mesa|costamesa(ca|california)?|cityofcostamesa(ca|california)?)$/.test(compact) || normalized === 'costa-mesa')
    return { slug: 'costa-mesa', displayName: 'Costa Mesa' };
  if (/^(anaheim|anaheim(ca|california)?|cityofanaheim(ca|california)?)$/.test(compact) || normalized === 'anaheim')
    return { slug: 'anaheim', displayName: 'Anaheim' };
  const titled = rawCity
    .trim()
    .split(/[\s-]+/)
    .filter(Boolean)
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1).toLowerCase())
    .join(' ');
  return { slug: normalized.replace(/\s+/g, '-'), displayName: titled };
}

export function hasFeeSchedule(slug) {
  return !!slug && FEE_CITIES.includes(slug);
}
