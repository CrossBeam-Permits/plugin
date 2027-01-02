// GENERATED FILE. Do not edit by hand; the plugin publisher overwrites it.
// A copy of a module the shared CrossBeam fee calculator imports. The code is unchanged.
/**
 * The school fee by district: what the school districts at one address charge.
 *
 * Source of truth: lib/fees/school-fees.mjs. scripts/sync-fee-calc.mjs copies it to both runtimes.
 *
 * The caller looks up the districts at a point with their dated rates. `attachSchoolDistricts` puts that
 * answer on a fee schedule, and `calcFees` prices from it, so every surface that holds the schedule shows
 * the same number. An address in an elementary and a high school district owes both their share. A rate
 * CrossBeam does not hold is never guessed: the line stays at the State's ceiling and names the district to ask.
 *
 * Law (California): Education Code 17620 and Government Code 65995. An addition is charged only when it
 * adds more than 500 square feet, an ADU under 500 square feet is free, and a new home or a new
 * commercial building is charged on all of its area. A district may free larger ADUs and additions.
 * Law (Oregon): ORS 320.170 to 320.195, a construction excise tax. The law frees no small home or addition, so
 * only the district's own `rules` do. One commercial permit owes at most `commercial_max`, and many districts charge nothing.
 * Law (Washington): RCW 82.02.050, an impact fee per new home. Each city, and each county outside its cities, sets its
 * own amount for each district, so the rate is `home_fees`: this district's fee in the place the address is in.
 */

/** Work that adds the floor area a school fee is charged on, whatever a city's own schedule says about it. */
const NEW_HOMES = new Set(['new_sfr', 'sfr', 'multi-unit-residential']);
const ADUS = new Set(['adu', 'jadu']);
const ADDITIONS = new Set(['addition', 'residential-addition']);
const NEW_COMMERCIAL = 'commercial-new';

/** The fixed words of an answer whose district has no rate here (the coverage-gap log reads them). */
export const NO_SCHOOL_RATE = 'CrossBeam does not hold the school fee rate of ';

/** The answer for an address that was looked up and not placed: the city's one rate is then said to be unchecked. */
export const DISTRICT_NOT_FOUND = Object.freeze({ state: 'CA', near: [], maximum: null, districts: [] });
export function districtNotFoundNote({ state }) {
  const setBy = PER_HOME[state] ? 'In this state each city or county sets the fee for each school district' : 'The rate is set by the district, not the city';
  return `CrossBeam could not look up which school district this address is in just now. ${setBy}, and a city can have several. Try the estimate again, or confirm the district before paying.`;
}

/** A copy of the schedule that knows the address's school districts, or the schedule itself when nobody looked. */
export function attachSchoolDistricts(schedule, at) {
  return at ? { ...schedule, statewide: { ...schedule.statewide, school_districts: at } } : schedule;
}

/**
 * Whether this work can owe a school fee: new floor area, or a type the city's schedule marks for it. `own_lines`
 * is a schedule that already charges its districts' own rates as fee lines, so nothing is added to them.
 * In a state that charges per new home, work that adds no home owes none.
 */
export function owesSchoolFee(permitType, scheduleFlag, state) {
  if (scheduleFlag === 'own_lines') return false;
  if (PER_HOME[state] && (ADDITIONS.has(permitType) || permitType === NEW_COMMERCIAL)) return false;
  return scheduleFlag === true || NEW_HOMES.has(permitType) || ADUS.has(permitType) || ADDITIONS.has(permitType) || permitType === NEW_COMMERCIAL;
}

/** The floor area a school fee is charged on: in an apartment building, the residential part when it is given. */
export function schoolFeeArea({ permitType, newFloorAreaSqft, aduSqft, scopeQuantities }) {
  const homes = permitType === 'multi-unit-residential' ? scopeQuantities?.residential_floor_area_sqft : null;
  return homes || (newFloorAreaSqft ?? aduSqft ?? null);
}

/** The name people know: a boundary layer can already say "School District" in it. */
export const schoolDistrictName = ({ name }) => (/\b(schools?|SD)\b/i.test(name) ? name : `${name} School District`);

/** The states whose law is not California's: what the fee is called there. A district there can charge nothing at all. */
const STATES = { OR: 'School construction tax' };

/** The states that charge per new home, set by the city or county for each district: no rate per square foot of work. */
const PER_HOME = { WA: 'School impact fee' };

/** The states whose districts CrossBeam holds, as the city registry names them (docs/runbooks/school-fees.md). */
export const SCHOOL_FEE_STATES = ['california', 'oregon', 'washington'];

const feeName = (at) => STATES[at.state] ?? 'School fee';

/** The rate in force on `day`; rates run newest first. */
const rateOn = (district, day) => district.rates.find((rate) => rate.effective_from <= day) ?? null;

function isExempt(at, district, permitType, area, residential) {
  if (!residential) return area <= (district.rules?.commercial_exempt_through_sqft ?? 0);
  if (STATES[at.state]) {
    const { home_exempt_under_sqft: under, home_first_sqft_free: first, additions_exempt: noAdditions } = district.rules ?? {};
    return (noAdditions === true && ADDITIONS.has(permitType)) || area < (under ?? 0) || area <= (first ?? 0);
  }
  if (NEW_HOMES.has(permitType)) return false;
  if (!ADUS.has(permitType)) return area <= (district.addition_exempt_through_sqft ?? 500);
  return district.adu_exempt_through_sqft == null ? area < 500 : area <= district.adu_exempt_through_sqft;
}

/** One district for the whole fee, or an elementary and a high school district that share it. */
function coversEveryGrade(districts) {
  const levels = districts.map((district) => district.level).sort().join('+');
  return levels === 'unified' || levels === 'elementary+high';
}

/** What a job pays per square foot: an addition has its own rate where the home rate is a Level 2 fee. */
function perSqftFor(rate, permitType, residential) {
  if (!residential) return rate?.commercial ?? null;
  return (ADDITIONS.has(permitType) ? rate?.addition : null) ?? rate?.home ?? null;
}

const rateText = (perSqft) => `$${perSqft.toFixed(Number.isInteger(Math.round(perSqft * 1000) / 10) ? 2 : 3)}/sq ft`;
const dollars = (amount) => `$${amount.toLocaleString('en-US')}`;
const cents = (amount) => Math.round((amount + Number.EPSILON) * 100) / 100;

/** What one district charges on a job: its rate on the area it taxes, and no more than one commercial permit can owe. */
function charge(at, { district, rate, perSqft }, { area, residential, day }) {
  const taxed = residential ? area - (district.rules?.home_first_sqft_free ?? 0) : area;
  const most = residential ? null : rate.commercial_max ?? at.maximum?.find((m) => m.effective_from <= day)?.commercial_max ?? null;
  const full = cents(taxed * perSqft);
  const capped = most !== null && full > most;
  const sum = `${rateText(perSqft)} × ${taxed.toLocaleString('en-US')} sq ft`;
  return {
    amount: capped ? most : full,
    how: perSqft === 0 ? 'the district charges none' : capped ? `${sum}, at most ${dollars(most)} a permit` : sum,
  };
}

/**
 * The school fee of one job from its districts.
 * `lines`: what each district charges, or null when a rate is missing. `missing` then names the districts,
 * `ceiling` is the State's most per square foot, and `most` the dollars it allows here. `owed` is false for work
 * that never pays it; work the law or the district frees has no lines.
 */
export function schoolFeesFor(at, { permitType, area, residential, day, scheduleFlag, conversion = false }) {
  const none = { owed: false, lines: [], missing: [], ceiling: null, most: null };
  if (!at?.districts?.length || conversion || !owesSchoolFee(permitType, scheduleFlag, at.state)) return none;
  if (PER_HOME[at.state]) {
    // The amount turns on the kind of home and its bedrooms, which a job does not carry: say each one, price none.
    if (!residential) return none;
    return { ...none, owed: true, lines: null, missing: at.districts.map(schoolDistrictName), note: homeFeesText(at, day) };
  }
  if (!area) return none;
  const charging = at.districts.filter((district) => !isExempt(at, district, permitType, area, residential));
  if (!charging.length) return { ...none, owed: true };
  const priced = charging.map((district) => {
    const rate = rateOn(district, day);
    return { district, rate, perSqft: perSqftFor(rate, permitType, residential) };
  });
  const unpriced = priced.filter(({ perSqft }) => perSqft === null);
  if (unpriced.length || !coversEveryGrade(at.districts)) {
    const max = at.maximum?.find((m) => m.effective_from <= day);
    const ceiling = (residential ? max?.home : max?.commercial) ?? null;
    return {
      owed: true,
      lines: null,
      missing: (unpriced.length ? unpriced : priced).map(({ district }) => schoolDistrictName(district)),
      ceiling,
      most: ceiling === null ? null : Math.min(cents(ceiling * area), (residential ? null : max.commercial_max) ?? Infinity),
    };
  }
  const lines = priced.map((one) => {
    const { district, rate } = one;
    const { amount, how } = charge(at, one, { area, residential, day });
    return {
      id: priced.length === 1 ? 'school' : `school_${district.level}`,
      label: `${feeName(at)}, ${schoolDistrictName(district)} (${how})`,
      amount,
      cite: `${schoolDistrictName(district)} rate from ${rate.effective_from}, read ${rate.checked}: ${rate.source_url}${
        rate.confidence === 'second_look' ? ' (not settled by the district\'s own paper; confirm it with the district)' : ''}`,
      ownerDivision: schoolDistrictName(district),
    };
  });
  return { ...none, owed: true, lines };
}

/** What to say of a district with no rate here: the most the State allows, and that it may charge nothing. */
export function missingSchoolRateNote(at, { missing, ceiling, most, note }) {
  if (note) return note;
  const cap = ceiling === null ? '' : ` The State caps the fee at $${ceiling.toFixed(2)}/sq ft, at most ${dollars(most)} here.`;
  const none = STATES[at.state] ? ' Some districts in this state charge none.' : '';
  return `${NO_SCHOOL_RATE}${missing.join(' and ')}. Ask the district for it.${cap}${none}`;
}

/** A district's own exemptions in words, where the State's law frees no small work. */
function ownRulesText(district) {
  const { home_exempt_under_sqft: under, home_first_sqft_free: first, additions_exempt: noAdditions, commercial_exempt_through_sqft: commercial } = district.rules ?? {};
  return [
    under && `residential work under ${under.toLocaleString('en-US')} sq ft`,
    first && `the first ${first.toLocaleString('en-US')} sq ft of residential work`,
    noAdditions && 'additions',
    commercial && `commercial work of ${commercial.toLocaleString('en-US')} sq ft or less`,
  ].filter(Boolean).map((what) => `Free in ${schoolDistrictName(district)}: ${what}.`);
}

const HOME_KINDS = {
  single: 'a detached house',
  middle: 'each duplex, townhouse or other middle housing unit',
  apartment: 'each apartment',
  adu: 'an ADU',
};
const money = (amount) => `$${amount.toLocaleString('en-US', { minimumFractionDigits: Number.isInteger(amount) ? 0 : 2, maximumFractionDigits: 2 })}`;

/** Amounts by the fewest bedrooms they start at, in words: `$0 with 2 bedrooms or fewer, $8,003 with 3 or more`. */
function byBedrooms(amounts) {
  const steps = Object.entries(amounts).map(([from, amount]) => [Number(from), amount]).sort(([a], [b]) => a - b);
  if (steps.length === 1) return money(steps[0][1]);
  return steps.map(([from, amount], i) => {
    const upTo = (steps[i + 1]?.[0] ?? 0) - 1;
    if (upTo < 0) return `${money(amount)} with ${from} or more`;
    if (i === 0) return `${money(amount)} with ${upTo} bedroom${upTo === 1 ? '' : 's'} or fewer`;
    return `${money(amount)} with ${from === upTo ? from : `${from} to ${upTo}`}`;
  }).join(', ');
}

/** One dated fee per new home in words. An empty `fees` is a place that collects none for this district. */
function homeFeeWords({ fees }) {
  if (!Object.keys(fees).length) return 'no school impact fee is collected';
  const share = fees.adu_share ? `; an ADU at most ${Math.round(fees.adu_share * 100)}% of the main home's fee` : '';
  if (fees.per_sqft) return `${rateText(fees.per_sqft)} of each new home, at least ${money(fees.least)} and at most ${money(fees.most)}${share}`;
  // Kinds of home that owe the same are said once.
  const kindsByAmount = new Map();
  for (const [kind, words] of Object.entries(HOME_KINDS)) {
    if (fees[kind]) kindsByAmount.set(byBedrooms(fees[kind]), [...(kindsByAmount.get(byBedrooms(fees[kind])) ?? []), words]);
  }
  const told = [...kindsByAmount].map(([amount, kinds]) => `${kinds.join(' and ')} ${amount}`);
  const untold = Object.entries(HOME_KINDS).filter(([kind]) => !fees[kind] && !(kind === 'adu' && share)).map(([, words]) => words);
  return `${told.join('; ')}${share}${untold.length ? `; no amount is given for ${untold.join(' or ')}` : ''}`;
}

/** The fee per new home at this address, for each district, in the city or county that issues the permit. */
function homeFeesText(at, day) {
  const where = at.place?.name ?? 'the city or county that issues the permit';
  const proof = (fee) => `from ${fee.effective_from}, read ${fee.checked}: ${fee.source_url}`;
  const caveat = (fee) => (fee.note ? ` ${fee.confidence === 'second_look' ? 'Not settled, so confirm it. ' : ''}${fee.note}` : '');
  const told = (fee) => `${homeFeeWords(fee)} (${proof(fee)}).${caveat(fee)}`;
  const each = at.districts.map((district) => {
    const fees = district.home_fees ?? [];
    const now = rateOn({ rates: fees }, day);
    const next = fees.filter((fee) => fee.effective_from > day).at(-1);
    const then = next ? ` Then: ${told(next)}` : '';
    if (!now) return `${NO_SCHOOL_RATE}${schoolDistrictName(district)} in ${where}. Ask the city or county for it. Some places in this state charge none.${then}`;
    return `${schoolDistrictName(district)} in ${where}: ${told(now)}${then}`;
  });
  return [
    `${PER_HOME[at.state].toUpperCase()} AT THIS ADDRESS, set by the city or county for each school district and charged once for each new home:`,
    ...each.map((text) => `- ${text}`),
    'An addition, a remodel or a commercial building adds no home and owes none.',
    ...(at.near_places?.length ? [`This address is close to the limits of ${at.near_places.join(' and ')}. Confirm which place issues the permit, since each sets its own fee.`] : []),
    ...(at.near?.length ? [schoolBoundaryNote(at)] : []),
  ].join('\n');
}

/** Each district's own rates in words, for a job with no floor area yet or a city whose fees CrossBeam lacks. */
export function schoolRatesText(at, day) {
  if (!at.districts.length) return `SCHOOL FEE: ${districtNotFoundNote(at)}`;
  if (PER_HOME[at.state]) return homeFeesText(at, day);
  const each = at.districts.map((district) => {
    const rate = rateOn(district, day);
    if (!rate) return `${NO_SCHOOL_RATE}${schoolDistrictName(district)}. Ask the district for it.`;
    if (rate.home === 0 && !rate.commercial) return `${schoolDistrictName(district)} charges none${rate.confidence === 'second_look' ? ' as far as its papers show; confirm it with the district' : ''} (${rate.source_url}).`;
    const most = rate.commercial_max ? ` (at most ${dollars(rate.commercial_max)} a permit)` : '';
    const commercial = rate.commercial === null ? '' : ` and ${rateText(rate.commercial)} of new commercial space${most}`;
    const addition = rate.addition == null ? '' : `, ${rateText(rate.addition)} of additions`;
    return `${schoolDistrictName(district)}: ${rateText(rate.home)} of new homes${addition}${commercial}, from ${rate.effective_from} (${rate.source_url}).`;
  });
  const boundary = at.near?.length ? [schoolBoundaryNote(at)] : [];
  if (STATES[at.state]) {
    return [
      `${feeName(at).toUpperCase()} AT THIS ADDRESS, set by the school district and collected with the building permit:`,
      ...each.map((line) => `- ${line}`),
      ...at.districts.flatMap(ownRulesText),
      ...boundary,
    ].join('\n');
  }
  const adu = at.districts.map((d) => d.adu_exempt_through_sqft == null ? 'under 500' : `through ${d.adu_exempt_through_sqft}`);
  const addition = at.districts.map((d) => d.addition_exempt_through_sqft ?? 500);
  return [
    `SCHOOL FEE AT THIS ADDRESS, set by and paid to the school district, not the city:`,
    ...each.map((line) => `- ${line}`),
    `Free: an ADU ${[...new Set(adu)].join(' or ')} sq ft, and an addition through ${[...new Set(addition)].join(' or ')} sq ft.`,
    ...(at.districts.length > 1 ? ['An elementary and a high school district each charge their own share: add them.'] : []),
    ...boundary,
  ].join('\n');
}

/** What to say when the lot is close enough to a district line that the map alone does not settle it. */
export function schoolBoundaryNote(at) {
  if (!at.near?.length) return null;
  return `This address is close to the line with ${at.near.map((name) => schoolDistrictName({ name })).join(' and ')}. Confirm which district serves the lot before paying.`;
}
