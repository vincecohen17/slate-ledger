// The email review list (engine promodesk.found -> RTDB pre/found): offers and deposit / withdrawal / bonus emails Claude's
// scan found in Vince's inboxes. Nothing here saves anything: the Promos page shows the list and saves on his tap.
// No imports (Node-tested: tests/node/found_test.mjs).
const H36 = 36 * 3600e3;
const t = (x) => (x ? Date.parse(x) : 0);
export const MONEY = ["deposit", "withdrawal", "bonus"];
export const foundId = (it) => `em-${it.id}`;

// the wallet entry a money email becomes
export function walletEntry(it) {
  return { id: foundId(it), venue: it.venue, type: it.kind, amount: +it.amount, at: it.at, fromEmail: it.id,
    ...(it.kind === "bonus" && it.asCash ? { asCash: true } : {}), note: `from email${it.subject ? `: ${String(it.subject).slice(0, 60)}` : ""}` };
}
// a wallet entry already there that is this same money move: same app (accounts that share a wallet count as one), same
// kind, same amount, within 36 hours either way
export function matchWallet(it, entries, accountOf = (v) => v) {
  return (entries || []).find((w) => w.id !== foundId(it) && w.type === it.kind && accountOf(w.venue) === accountOf(it.venue)
    && Math.abs((+w.amount || 0) - (+it.amount || 0)) < 0.005 && Math.abs(t(w.at) - t(it.at)) <= H36) || null;
}
// where an item stands: saved (from this email), match (already in the wallet by hand), skipped, or new
export function foundState(it, { wallet = [], promos = [], skip = {}, accountOf } = {}) {
  if (MONEY.includes(it.kind)) {
    if (wallet.some((w) => w.id === foundId(it))) return "saved";
    if (skip[it.id]) return "skipped";
    return matchWallet(it, wallet, accountOf) ? "match" : "new";
  }
  if (promos.some((p) => p.fromEmail === it.id || p.id === foundId(it))) return "saved";
  return skip[it.id] ? "skipped" : "new";
}
// the list split for the page: todo (new, newest first; money that is already in the wallet is not a to-do) and done
export function foundList(found, ctx = {}) {
  const items = (found?.items || []).map((it) => ({ ...it, state: foundState(it, ctx) }));
  return { todo: items.filter((x) => x.state === "new"), done: items.filter((x) => x.state !== "new"), at: found?.at || null, boxes: found?.boxes || {} };
}
// the skip map to save: only ids still on the list are kept, so it never grows
export function skipWith(skip, id, found) {
  const live = new Set((found?.items || []).map((x) => x.id));
  const out = {};
  for (const k of Object.keys(skip || {})) if (live.has(k)) out[k] = 1;
  out[id] = 1;
  return out;
}
