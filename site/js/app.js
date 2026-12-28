import { auth, GoogleAuthProvider, signInWithPopup, signInWithRedirect, onAuthStateChanged, signOut } from "./fb.js";
import { S, start, stop, onChange, startPresence, stopPresence, requestRefresh, setView } from "./store.js";
import { $, $$, esc, ago } from "./util.js";
import { renderBoard } from "./views/board.js";
import { renderGame } from "./views/game.js";
import { renderEdges } from "./views/edges.js";
import { renderPicks } from "./views/picks.js";
import { renderLab } from "./views/lab.js";
import { renderPromos } from "./views/promos.js";
import { renderLedger, autoSettle } from "./views/ledger.js";
import { renderReports } from "./views/reports.js";
import { renderLive } from "./views/live.js";
import { renderFinal, findFinal } from "./views/final.js";
import { renderToday } from "./views/today.js";
import { renderResearch } from "./views/research.js";
import { navOf } from "./nav.js";
import { regionState } from "./region.js";

const app = $("#app");
// five destinations (Today, Bet, Promos, Ledger, Research); the older screens keep their links and sit under Research
const ROUTES = { "": renderToday, today: renderToday, bet: renderEdges, edges: (el, a) => renderEdges(el, a || "edges"), board: renderBoard, research: renderResearch,
  live: renderLive, picks: renderPicks, lab: renderLab, promos: renderPromos, ledger: renderLedger, reports: renderReports };
const navs = () => [$("#nav"), $("#tabbar")].filter(Boolean);

async function doSignIn() {
  const p = new GoogleAuthProvider();
  try { await signInWithPopup(auth, p); }
  catch (e) {
    if (String(e.code).includes("popup")) await signInWithRedirect(auth, p);
    else { const m = $("#signin-msg"); if (m) m.textContent = e.message; }
  }
}

function signinView() {
  navs().forEach((n) => n.hidden = true); $("#status").innerHTML = "";
  app.innerHTML = `<section class="signin"><h1>Slate<span style="color:var(--accent)">·</span>Ledger</h1>
    <p class="muted">Every line, every venue, priced against the sharp market.</p>
    <button class="btn" id="si">Sign in with Google</button><p class="muted small" id="signin-msg"></p></section>`;
  $("#si").onclick = doSignIn;
}

function deniedView() {
  app.innerHTML = `<section class="signin"><h1>Not this account</h1><p class="muted">This board only opens for its owner.</p>
    <button class="btn ghost" id="so">Sign out</button></section>`;
  $("#so").onclick = () => signOut(auth);
}

function renderStatus() {
  const s = S.status;
  if (!s) { $("#status").innerHTML = `<span class="muted">waiting for first pull</span>`; return; }
  const old = Date.now() - new Date(s.updated) > 30 * 60000;
  const waiting = S.refreshAsked && S.refreshAsked > s.updated && Date.now() - new Date(S.refreshAsked) < 15 * 60000;
  const rg = regionState(S.settings, s);
  $("#status").innerHTML = `<span title="Prices update every few minutes while the site is open"><i class="dot ${old ? "old" : ""}"></i>prices ${ago(s.updated)}</span>
    ${rg.away || rg.pending ? `<a class="pill warn" href="#/today" title="${esc(rg.line)}">${esc(rg.want)}${rg.pending ? " soon" : ""}</a>` : ""}
    ${(s.feedDown || []).length ? `<span class="pill neg" title="The odds feed is sending no prices from ${esc(s.feedDown.map((d) => d.name).join(", "))} (${esc([...new Set(s.feedDown.flatMap((d) => d.leagues || []))].join(", "))}). Those lines are missing from edges and arbs until the feed has them again.">${esc(s.feedDown.map((d) => d.name).join(", "))} missing from the feed since ${esc(new Date(s.feedDown[0].since).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }))}</span>` : ""}
    ${S.fsLimit ? `<span class="pill neg" title="Firebase's free plan allows 20,000 writes a day and today's are used up. Prices and stats still update in the engine; the site shows them again when the allowance resets at midnight Pacific.">Firebase daily limit · resumes midnight PT</span>` : ""}
    <button class="btn sm ghost" id="rf" title="${S.instant ? "Pull fresh prices now (about a minute)" : "Ask for fresh prices now (next engine run, usually within 5 minutes)"}" ${waiting ? "disabled" : ""}>${waiting ? (S.instant ? "refreshing…" : "refresh queued") : "↻ refresh"}</button>
    ${S.instant ? `<span class="hide-sm ${S.dispatch && S.dispatch !== "ok" ? "neg" : "pos"}" title="${S.dispatch && S.dispatch !== "ok" ? "Instant refresh problem: " + S.dispatch : "Instant refresh is on: opening the site starts a price check"}">⚡ ${S.dispatch && S.dispatch !== "ok" ? "check token" : "instant"}</span>` : ""}
    ${S.fastAt ? `<span class="hide-sm" title="Kalshi, Novig and ProphetX prices on Edges and Arbs are re-read from the venues between full pulls">exchanges ${ago(S.fastAt)}</span>` : ""}
    <span class="hide-sm">${s.plan === "free" || s.mode === "mock" ? "free plan · " : ""}${s.creditsRemaining ?? "?"} credits</span>
    <button class="btn sm ghost hide-sm" id="so2" title="Sign out">Sign out</button>`;
  const so = $("#so2"); if (so) so.onclick = () => signOut(auth);
  const rf = $("#rf"); if (rf) rf.onclick = async () => { await requestRefresh(); renderStatus(); };
}

let lastRoute = "", scrollKeep = {};
function route() {
  if (!auth.currentUser) return;
  if (S.denied) return deniedView();
  renderStatus();
  autoSettle();           // bets the engine graded since the last visit
  const h = (location.hash || "#/").slice(2);
  const [base, a, b] = h.split("/");
  // in play: the Live screen, or a game that started in the last five hours
  const gm = base === "game" ? S.games.get(a) : null;
  const inPlay = gm && new Date(gm.commence) < new Date() && Date.now() - new Date(gm.commence) < 5 * 3600000;
  // Today, the Ledger and Picks stay live while an open bet or pick is in play (projected profit updates)
  const started = (t) => t && new Date(t) < new Date() && Date.now() - new Date(t) < 5 * 3600000;
  const inPlayBet = (base === "ledger" || base === "picks" || navOf(base) === "today") && [...S.bets.values(), ...S.picks.values()].some((x) => ["pending", "open", undefined].includes(x.status)
    && (started(x.commence) || (x.legs || []).some((l) => started(l.commence || S.games.get(l.gameId)?.commence) || S.liveGames.has(l.gameId) || (S.live?.games || []).some((g) => g.id === l.gameId))));
  setView(base || "today", a || null, base === "live" || !!inPlay || inPlayBet);
  const nLive = S.live?.games?.length || 0, cur = navOf(base);
  for (const n of navs()) {
    $$("a", n).forEach((x) => x.classList.toggle("on", x.dataset.r === cur));
    const rs = $("a[data-r=research] span", n); if (rs) rs.innerHTML = nLive ? `Research <span class="pill live">${nLive}</span>` : "Research";
  }
  const key = h;
  if (key !== lastRoute) { scrollKeep[lastRoute] = scrollY; }
  // keep focus/scroll when live data re-renders the same screen
  const y = key === lastRoute ? scrollY : (scrollKeep[key] || 0);
  const fin = base === "game" && (!S.games.get(a) || !b) ? findFinal(a) : null;      // finished: the final page (tabs still open the game)
  if (base === "final") renderFinal(app, decodeURIComponent(a || ""));
  else if (fin) renderFinal(app, fin.key);
  else if (base === "game") renderGame(app, a, b);
  else (ROUTES[base] || renderToday)(app, a);
  if (key !== lastRoute) scrollTo(0, y); 
  lastRoute = key;
}

window.addEventListener("hashchange", route);
onChange(() => {
  // do not re-render while the user is typing in a field
  const ae = document.activeElement;
  if (ae && ["INPUT", "TEXTAREA", "SELECT"].includes(ae.tagName) && app.contains(ae)) { renderStatus(); return; }
  route();
});

onAuthStateChanged(auth, (user) => {
  if (!user) { stop(); stopPresence(); return signinView(); }
  navs().forEach((n) => n.hidden = false);
  start();
  startPresence();
  route();
});
