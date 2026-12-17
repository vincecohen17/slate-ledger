// Research: the screens that inform a bet but aren't the daily path, one link each.
import { S } from "../store.js";

const OPEN = ["open", "pending", undefined, null];
export function renderResearch(el) {
  const nLive = S.live?.games?.length || 0;
  const nPicks = [...S.picks.values()].filter((p) => OPEN.includes(p.status) && !["likely", "leg"].includes(p.tier)).length;
  const nGames = [...S.games.values()].filter((g) => new Date(g.commence) > new Date()).length;
  const card = (href, name, text, pill = "") => `<a class="card" href="${href}"><b>${name}${pill}</b><span class="small muted">${text}</span></a>`;
  el.innerHTML = `<h2 style="margin:18px 0 0;font-size:18px">Research</h2>
    <div class="rs-grid">
      ${card("#/board", "Board", `Every game with its lines, props and prices at each venue.`, nGames ? ` <span class="pill">${nGames} games</span>` : "")}
      ${card("#/live", "Live", `Games in play: score, live lines and your bets on them.`, nLive ? ` <span class="pill live">${nLive}</span>` : "")}
      ${card("#/picks", "Picks", `Our picks for the day with the case, the price to take and where.`, nPicks ? ` <span class="pill s">${nPicks} open</span>` : "")}
      ${card("#/lab", "Bet Lab", `Build and price a parlay or a pick'em entry before you place it.`)}
      ${card("#/reports", "Reports", `How every method, venue, model and kind of edge has done.`)}
    </div>`;
}
