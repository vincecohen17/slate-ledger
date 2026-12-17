// Which edges have a proven record behind them. No imports: Node tests load it.
// The same bar the phone alerts use (engine alerts.proven): an edge counts when it fits an adopted method whose own record
// on its kind (line / prop / pick'em) has 100+ games, positive ROI and t >= 2. Returns that record, the strongest first.
const RULES = {
  price_edge: (e) => !e.pickem && e.edge >= 0.03, big_edge: (e) => !e.pickem && e.edge >= 0.05,
  model_backs: (e) => e.edge >= 0.03 && e.support != null && e.support >= 0 && e.support < 1.5,
  steam_follow: (e) => (e.fairMove || 0) >= 0.02 && e.edge >= 0.015,
};
export const kindOf = (e) => (e.pickem ? "pick'em" : e.player ? "prop" : "line");
export function provenFor(e, methods) {
  const list = Array.isArray(methods) ? methods : Object.values(methods || {});
  return list.filter((m) => m.status === "adopted" && RULES[m.key] && RULES[m.key](e)).map((m) => ({ name: m.name, ...(m.byKind?.[kindOf(e)] || {}) }))
    .filter((c) => (c.games || 0) >= 100 && (c.roi || 0) > 0 && (c.roiT || 0) >= 2).sort((a, b) => b.roiT - a.roiT)[0] || null;
}
