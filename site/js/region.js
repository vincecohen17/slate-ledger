// Region switch: which books he can bet where he is. No imports: Node tests load it (tests/node/region_test.mjs).
// The switch is settings/owner.region; the engine copies it to the data repo and its next run prices only that region's
// books as his venues (engine config.REGIONS / region.py; keep the two lists the same). Until that run lands, the site
// hides what he cannot bet there, so an edge or arb at a California app never shows as something to take.
export const REGIONS = {
  CA: { name: "California" },
  NV: { name: "Nevada", venues: ["betmgm"], names: ["BetMGM"] },
};

export const regionOf = (settings) => { const r = String(settings?.region || "").toUpperCase(); return REGIONS[r] ? r : "CA"; };
export const away = (r) => !!REGIONS[r]?.venues;
export const venueOk = (r, book) => !away(r) || REGIONS[r].venues.includes(book);
export const edgesFor = (r, edges) => (away(r) ? (edges || []).filter((e) => venueOk(r, e.book)) : edges);
export const oppsFor = (r, opps) => (away(r) ? (opps || []).filter((o) => (o.legs || []).length && o.legs.every((l) => venueOk(r, l.book))) : opps);

/** what the site says about the region: his choice (want), what the engine's last run used (running), and one line of words */
export function regionState(settings, status) {
  const want = regionOf(settings), running = regionOf(status), pending = want !== running, R = REGIONS[want];
  let line = "";
  if (away(want)) {
    const names = (R.names || R.venues).join(", ");
    line = pending
      ? `${R.name} mode is on. The next run (about 10 minutes) prices ${names} against the sharp fair; until then only what you can bet there is listed.`
      : `${R.name} mode: ${names} only. The feed carries ${names}'s national price, which can differ in the ${R.name} app: check it there before you bet. Open bets from home still track and settle.`;
  } else if (pending) {
    line = `Back to ${R.name}. Your usual apps return with the next run (about 10 minutes).`;
  }
  return { want, running, pending, away: away(want), name: R.name, line };
}

const OFF = { opps: "Arbs need two places to bet", takes: "Take orders are exchange prices", makers: "Maker orders are exchange orders", live: "Live takes are exchange prices" };
/** why a Bet tab is empty away from California ("" when it works as usual) */
export const offNote = (r, tab) => (away(r) && OFF[tab] ? `${OFF[tab]}, and none of the exchanges or a second book is open to you in ${REGIONS[r].name}. Off in ${REGIONS[r].name} mode.` : "");
