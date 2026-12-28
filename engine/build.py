"""Turn raw Odds API events into board documents.

For every line (market + point) we compute:
  * the sharp no-vig fair probability of each side (weighted by book sharpness),
  * every book's all-in cost (fees included) and its edge over fair,
  * the best price overall and the best price at Vince's venues,
  * stale flags for books that have not updated with the market.
Player props get the same treatment, plus a line-shift model so pick'em lines
that differ from the books' line can still be judged.
"""
import math
import re
from datetime import datetime, timezone

import config as C
import oddsmath as M


def _ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def _r(x, n=4):
    return None if x is None else round(x, n)


# ---------------------------------------------------------------------------
# Generic line builder

def _consensus(quotes, outcomes):
    """quotes: list of dicts with 'book' (config dict) and 'probs' {outcome: implied (vig-in or mid)}.
    Returns (fair dict, source label, total weight)."""
    complete = [q for q in quotes if all(o in q["probs"] for o in outcomes)
                and C.MIN_BOOK <= sum(q["probs"][o] for o in outcomes) <= C.MAX_BOOK]
    if not complete:
        return None, None, 0.0
    acc = {o: 0.0 for o in outcomes}
    wsum = 0.0
    for q in complete:
        w = q["book"]["weight"]
        if w <= 0:
            continue
        nv = M.no_vig([q["probs"][o] for o in outcomes])
        for o, p in zip(outcomes, nv):
            acc[o] += w * p
        wsum += w
    source = "sharp"
    if wsum == 0:
        # no sharp book on this line: equal-weight every complete book, flagged
        source = "all books"
        for q in complete:
            nv = M.no_vig([q["probs"][o] for o in outcomes])
            for o, p in zip(outcomes, nv):
                acc[o] += p
            wsum += 1.0
    fair = M.no_vig([acc[o] / wsum for o in outcomes])
    return dict(zip(outcomes, fair)), source, wsum


def _price_entry(dec, fee, fair_p):
    raw = M.implied_from_decimal(dec)
    cost = M.all_in_prob(raw, fee)
    e = {"dec": round(dec, 3), "am": M.american_from_decimal(dec), "cost": _r(cost)}
    if fee:
        e["allInAm"] = M.american_from_prob(cost)
    if fair_p is not None:
        e["edge"] = _r(fair_p - cost)
        e["ev"] = _r(M.ev_per_dollar(fair_p, cost))
    return e


FAIR_SLOPE = {}       # {"line": b}: favourite-longshot slope for game-line spreads / totals / team totals (fairadj.py, when live)


def _slope_fair(line, fair, outcomes):
    """stretch a lopsided game-line fair away from 50% (logit x b): our even-margin de-vig leaves the longshot side too high
    (fairadj.py, Dec 16). Spreads / totals / team totals and their alternates and periods; moneylines untouched."""
    b = FAIR_SLOPE.get("line")
    mk = line.get("market") or ""
    if not b or not fair or len(outcomes) != 2 or _CTX.get("kind") != "line" or not ("spreads" in mk or "totals" in mk):
        return fair
    a, o = outcomes
    if a not in fair or o not in fair:
        return fair
    p = min(max(fair[a], 1e-4), 1 - 1e-4)
    q = 1 / (1 + math.exp(-b * math.log(p / (1 - p))))
    line.setdefault("fairRaw", {k: _r(v) for k, v in fair.items()})
    line["fairSlope"] = round(b, 4)
    return {a: q, o: 1 - q}


FAIR_SHIFT = {}       # group -> logit shift for the side the tracker grades (Over / Yes / home); fairadj.py, set by run.py
_CTX = {"sport": None, "kind": None, "home": None}


def _shift_fair(line, fair, outcomes):
    """the self-correcting fair (engine/fairadj.py): where the walk-forward test showed our even-margin de-vig is off by side
    (NBA prop overs win less than their fair), move it by the recency-weighted shift. Keeps the raw fair in fairRaw."""
    if not FAIR_SHIFT or not fair or len(outcomes) != 2 or not _CTX["sport"]:
        return fair
    side = "Over" if "Over" in outcomes else "Yes" if "Yes" in outcomes else _CTX["home"] if _CTX["home"] in outcomes else None
    if side is None or side not in fair:
        return fair
    import tracker
    try:
        g = tracker.group(_CTX["sport"], _CTX["kind"], line.get("market") or "")
    except Exception:
        return fair
    sp, kind, _ = g.split("|")
    s = FAIR_SHIFT.get(g, FAIR_SHIFT.get(f"{sp}|{kind}|*"))
    if not s:
        return fair
    other = next(o for o in outcomes if o != side)
    p = min(max(fair[side], 1e-4), 1 - 1e-4)
    q = 1 / (1 + math.exp(-(math.log(p / (1 - p)) + s)))
    line["fairRaw"] = {o: _r(v) for o, v in fair.items()}
    line["fairShift"] = round(s, 4)
    return {side: q, other: 1 - q}


def _finish_line(line, quotes, outcomes):
    fair, source, wsum = _consensus(quotes, outcomes)
    fair = _shift_fair(line, fair, outcomes)
    fair = _slope_fair(line, fair, outcomes)
    newest = max((q["updated"] for q in quotes if q["updated"]), default=None)
    out_quotes, best, best_venue = [], {}, {}
    for q in quotes:
        b = q["book"]
        stale = bool(newest and q["updated"] and
                     (newest - q["updated"]).total_seconds() > C.STALE_MINUTES * 60)
        prices = {}
        for o in outcomes:
            if o not in q["dec"]:
                continue
            fp = fair[o] if fair else None
            pe = _price_entry(q["dec"][o], b.get("fee"), fp)
            lim = (q.get("lim") or {}).get(o)
            if lim is not None:
                pe["avail"] = int(round(lim))
            if (q.get("lk") or {}).get(o):
                pe["lid"] = q["lk"][o]
            if (q.get("kt") or {}).get(o):
                pe["kt"] = q["kt"][o]
            if (q.get("nv") or {}).get(o):
                pe["nid"] = q["nv"][o]
            if (q.get("bs") or {}).get(o):
                pe["bsid"] = q["bs"][o]
            prices[o] = pe
            if stale:
                continue
            for bucket, ok in ((best, True), (best_venue, b.get("venue"))):
                if ok and (o not in bucket or pe["cost"] < bucket[o]["cost"]):
                    bucket[o] = {"book": b["key"], "name": b["name"], "am": pe.get("allInAm", pe["am"]),
                                 "cost": pe["cost"], "edge": pe.get("edge"), "avail": pe.get("avail")}
        oq = {
            "book": b["key"], "name": b["name"], "kind": b["kind"],
            "venue": bool(b.get("venue")), "stale": stale,
            "updated": q["updated"].isoformat() if q["updated"] else None,
            "prices": prices,
        }
        # how this quote went into the fair (Take orders "show the math", Dec 14): its own no-vig split and its weight in
        # the consensus (_consensus: two-sided quotes whose implied sum is in [MIN_BOOK, MAX_BOOK], weighted by book weight,
        # every complete book at 1 when no weighted book quotes it); w 0 = shown but left out, with the reason in wx
        if all(o in q["probs"] for o in outcomes):
            tot = sum(q["probs"][o] for o in outcomes)
            oq["nv"] = {o: _r(q["probs"][o] / tot) for o in outcomes} if tot > 0 else None
            oq["vig"] = _r(tot - 1)
            if not (C.MIN_BOOK <= tot <= C.MAX_BOOK):
                oq["w"], oq["wx"] = 0, "crossed" if tot < C.MIN_BOOK else "too wide"
            else:
                oq["w"] = 1.0 if source == "all books" else b["weight"]
                if oq["w"] <= 0:
                    oq["wx"] = "not weighted"
        else:
            oq["w"], oq["wx"] = 0, "one side only"
        out_quotes.append(oq)
    kind_order = {"sharp": 0, "exchange": 1, "book": 2, "dfs": 3, "other": 4}
    out_quotes.sort(key=lambda x: (not x["venue"], kind_order.get(x["kind"], 9), x["name"]))
    line.update({
        "outcomes": outcomes,
        "fair": {o: _r(p) for o, p in fair.items()} if fair else None,
        "fairAm": {o: M.american_from_prob(p) for o, p in fair.items()} if fair else None,
        "fairSource": source, "fairWeight": round(wsum, 2),
        "nBooks": len(quotes), "quotes": out_quotes,
        "best": best, "bestVenue": best_venue,
    })
    return line


def _reprice(line, fair, source, weight):
    """Replace a line's fair (e.g. with a model fair) and recompute every quote's edge."""
    line["fair"] = {o: _r(p) for o, p in fair.items()}
    line["fairAm"] = {o: M.american_from_prob(p) for o, p in fair.items()}
    line["fairSource"], line["fairWeight"] = source, round(weight, 2)
    best, best_venue = {}, {}
    for q in line["quotes"]:
        for o, pe in q["prices"].items():
            if o in fair:
                pe["edge"] = _r(fair[o] - pe["cost"])
                pe["ev"] = _r(M.ev_per_dollar(fair[o], pe["cost"]))
            if q["stale"]:
                continue
            for bucket, ok in ((best, True), (best_venue, q["venue"])):
                if ok and (o not in bucket or pe["cost"] < bucket[o]["cost"]):
                    bucket[o] = {"book": q["book"], "name": q["name"], "am": pe.get("allInAm", pe["am"]),
                                 "cost": pe["cost"], "edge": pe.get("edge"), "avail": pe.get("avail")}
    line["best"], line["bestVenue"] = best, best_venue


def _collect(bookmakers, market_key, keyfn):
    """Group a market's outcomes into lines. keyfn(outcome) -> (line_id, outcome_label, point)."""
    lines = {}
    for bm in bookmakers:
        b = C.book(bm["key"], bm.get("title"))
        mk = {m["key"]: m for m in bm.get("markets", [])}
        m = mk.get(market_key)
        if not m:
            continue
        lay = mk.get(market_key + "_lay")
        lay_px = {}
        if lay:
            for o in lay["outcomes"]:
                lid, lab, _ = keyfn(o)
                lay_px[(lid, lab)] = o["price"]
        upd = _ts(m.get("last_update") or bm.get("last_update"))
        for o in m["outcomes"]:
            lid, lab, pt = keyfn(o)
            if b["kind"] == "dfs":  # pick'em: the line matters, the price usually does not exist
                L = lines.setdefault(lid, {"point": pt, "quotes": {}})
                q = L["quotes"].setdefault(b["key"], {"book": b, "dec": {}, "probs": {}, "updated": upd})
                q["dec"][lab] = o.get("price")
                if o.get("_main"):
                    q["main"] = True
                if b["key"] == "prizepicks" and "projections=" in (o.get("link") or ""):   # its add-this-pick link: "<id>-o-<line>"
                    q.setdefault("pp", {})[lab] = o["link"].split("projections=")[1].split("&")[0]
                continue
            if not o.get("price") or o["price"] < C.MIN_DEC_PRICE:  # 99c+ = placeholder, no liquidity
                continue
            L = lines.setdefault(lid, {"point": pt, "quotes": {}})
            q = L["quotes"].setdefault(b["key"], {"book": b, "dec": {}, "probs": {}, "updated": upd})
            q["dec"][lab] = o["price"]
            if b["key"] == "prophetx" and "lineID=" in (o.get("link") or ""):     # its bet-slip id for this exact line
                q.setdefault("lk", {})[lab] = o["link"].split("lineID=")[1].split("&")[0]
            elif b["key"] == "kalshi" and "marketTicker=" in (o.get("link") or ""):  # its own market and side: "TICKER:yes"
                lk = o["link"]
                q.setdefault("kt", {})[lab] = (lk.split("marketTicker=")[1].split("&")[0] + ":" +
                                               (lk.split("orderSide=")[1].split("&")[0] if "orderSide=" in lk else "yes"))
            elif b["key"] == "novig" and "/events/" in (o.get("link") or ""):         # its own outcome id (the catalog's outcomeId)
                q.setdefault("nv", {})[lab] = o["link"].split("/events/")[1].split("/")[0]
            elif b["key"] == "bovada" and o.get("sid") is not None:                   # its own outcome id: the price can be read off its game page (Dec 23)
                q.setdefault("bs", {})[lab] = str(o["sid"])
            if o.get("bet_limit") is not None:   # exchanges: dollars on offer at this price
                q.setdefault("lim", {})[lab] = o["bet_limit"]
            back_p = M.implied_from_decimal(o["price"])
            lp = lay_px.get((lid, lab))
            # exchange mid-price when a lay price exists
            q["probs"][lab] = (back_p + M.implied_from_decimal(lp)) / 2 if lp else back_p
    return lines


# ---------------------------------------------------------------------------
# Game lines

# the exchanges (their links carry the ids the direct reads use) and Vince's sportsbooks whose own page the feed links: the
# sportsbook leg of an arb is the one placed first, so it needs a button too (Dec 22; Bovada has a game page only, no slip link)
LINK_VENUES = ("novig", "prophetx", "polymarket_us", "kalshi", "bovada", "fliff", "courtside")


def venue_links(ev):
    """{venue: its own page for this game} from a pull made with includeLinks (Dec 16): one tap from an edge to the app"""
    return {bm["key"]: bm["link"] for bm in ev.get("bookmakers") or [] if bm.get("key") in LINK_VENUES and bm.get("link")}


def build_game(ev, label):
    home, away = ev["home_team"], ev["away_team"]
    _CTX.update(sport=ev.get("sport_key"), kind="line", home=home)
    bms = ev.get("bookmakers", [])
    lines = []

    # moneyline (2- or 3-way)
    # Some books quote a 3-way (regulation, with a draw) moneyline under the same key.
    # Keep 2-way and 3-way quotes apart: mixing them corrupts the fair.
    ml = _collect(bms, "h2h", lambda o: ("h2h", o["name"], None))
    if "h2h" in ml:
        quotes = list(ml["h2h"]["quotes"].values())
        two = [q for q in quotes if set(q["dec"]) <= {home, away}]
        three = [q for q in quotes if "Draw" in q["dec"]]
        soccer = ev["sport_key"].startswith("soccer")
        if soccer and three:
            lines.append(_finish_line({"market": "h2h", "id": "h2h", "point": None}, three, [away, home, "Draw"]))
        elif two:
            lines.append(_finish_line({"market": "h2h", "id": "h2h", "point": None}, two, [away, home]))
            if three:
                lines.append(_finish_line({"market": "h2h_3way", "id": "h2h_3way", "point": None}, three, [away, home, "Draw"]))

    # spreads keyed by the home team's point
    def sp_key(o):
        pt = o.get("point")
        hp = pt if o["name"] == home else -pt
        return (f"spreads:{hp:+g}", o["name"], hp)
    for lid, L in _collect(bms, "spreads", sp_key).items():
        lines.append(_finish_line({"market": "spreads", "id": lid, "point": L["point"]},
                                  list(L["quotes"].values()), [away, home]))

    def tot_key(o):
        return (f"totals:{o.get('point'):g}", o["name"], o.get("point"))
    for lid, L in _collect(bms, "totals", tot_key).items():
        lines.append(_finish_line({"market": "totals", "id": lid, "point": L["point"]},
                                  list(L["quotes"].values()), ["Over", "Under"]))

    # flag the main spread/total: most books, then closest to a coin flip
    for mkt in ("spreads", "totals"):
        cands = [l for l in lines if l["market"] == mkt and l["fair"]]
        if cands:
            main = max(cands, key=lambda l: (l["nBooks"], -abs(list(l["fair"].values())[0] - 0.5)))
            main["isMain"] = True
    for l in lines:
        if l["market"] == "h2h":
            l["isMain"] = True

    return {
        "links": venue_links(ev),
        "id": ev["id"], "sport": ev["sport_key"], "league": label,
        "home": home, "away": away, "commence": ev["commence_time"],
        "lines": lines,
    }


# ---------------------------------------------------------------------------
# Extra game markets from the event endpoint (alternates, team totals, periods, specials)

PLAYER_PREFIX = ("player_", "batter_", "pitcher_")


def is_player_market(mk):
    return mk.startswith(PLAYER_PREFIX)


def base_market(mk):
    return mk[:-len("_alternate")] if mk.endswith("_alternate") else mk


def add_extra_lines(ev, game):
    """Append every non-player market of an event payload to the game doc's lines."""
    if venue_links(ev):
        game.setdefault("links", {}).update(venue_links(ev))
    home, away = ev["home_team"], ev["away_team"]
    bms = ev.get("bookmakers", [])
    markets = sorted({m["key"] for bm in bms for m in bm.get("markets", []) if not is_player_market(m["key"])})
    have = {(l["market"], l["id"]) for l in game["lines"]}
    for mk in markets:
        if mk in ("h2h", "spreads", "totals"):
            continue
        if "spreads" in mk:
            def kf(o, mk=mk):
                pt = o.get("point") or 0
                hp = pt if o["name"] == home else -pt
                return (f"{mk}:{hp:+g}", o["name"], hp)
            for lid, L in _collect(bms, mk, kf).items():
                if (mk, lid) not in have:
                    game["lines"].append(_finish_line({"market": mk, "id": lid, "point": L["point"]}, list(L["quotes"].values()), [away, home]))
        elif "team_totals" in mk:
            def kf(o, mk=mk):
                team = o.get("description") or "?"
                return (f"{mk}:{team}:{o.get('point')}", o["name"], o.get("point"))
            for lid, L in _collect(bms, mk, kf).items():
                team = lid.split(":")[1]
                line = _finish_line({"market": mk, "id": lid, "point": L["point"], "team": team}, list(L["quotes"].values()), ["Over", "Under"])
                game["lines"].append(line)
        elif "totals" in mk:
            def kf(o, mk=mk):
                return (f"{mk}:{o.get('point')}", o["name"], o.get("point"))
            for lid, L in _collect(bms, mk, kf).items():
                game["lines"].append(_finish_line({"market": mk, "id": lid, "point": L["point"]}, list(L["quotes"].values()), ["Over", "Under"]))
        else:   # h2h_q1, h2h_3_way, btts, draw_no_bet, double_chance, ...
            def kf(o, mk=mk):
                pt = o.get("point")
                return (f"{mk}" + (f":{pt}" if pt is not None else ""), o["name"] + (f" ({o['description']})" if o.get("description") else ""), pt)
            for lid, L in _collect(bms, mk, kf).items():
                names = []
                for q in L["quotes"].values():
                    for n in q["dec"]:
                        if n not in names:
                            names.append(n)
                order = [n for n in (away, home, "Draw", "Yes", "No") if n in names] + [n for n in names if n not in (away, home, "Draw", "Yes", "No")]
                if len(order) > 6:
                    continue   # correct score style markets: too many outcomes to de-vig sensibly here
                game["lines"].append(_finish_line({"market": mk, "id": lid, "point": L["point"]}, list(L["quotes"].values()), order))
    # main flags for per-period markets: most books, closest to a coin flip
    groups = {}
    for l in game["lines"]:
        if l["market"] not in ("h2h", "spreads", "totals") and l.get("fair") and not l["market"].startswith("alternate"):
            groups.setdefault((l["market"], l.get("team")), []).append(l)
    for ls in groups.values():
        best = max(ls, key=lambda l: (l["nBooks"], -abs(list(l["fair"].values())[0] - 0.5)))
        best["isMain"] = True
    return game


# ---------------------------------------------------------------------------
# Player props

# Distribution of a stat, used only to move a sharp fair from the main line to
# another line (alt ladders, pick'em lines). Counting stats use a negative
# binomial with a per-stat dispersion k (variance = k * mean); yardage uses a normal.
DISPERSION = {
    "basketball_nba": {"player_points": 2.0, "player_rebounds": 1.5, "player_assists": 1.5,
                       "player_threes": 1.3, "player_points_rebounds_assists": 2.5,
                       "player_points_rebounds": 2.2, "player_points_assists": 2.2,
                       "player_rebounds_assists": 1.7, "player_blocks": 1.2, "player_steals": 1.2,
                       "player_blocks_steals": 1.25, "player_turnovers": 1.2},
    "icehockey_nhl": {"player_points": 1.05, "player_goals": 1.03, "player_assists": 1.05,
                      "player_shots_on_goal": 1.15, "player_blocked_shots": 1.2,
                      "player_power_play_points": 1.03, "player_total_saves": 1.6},
    "baseball_mlb": {"batter_hits": 1.0, "batter_total_bases": 1.6, "batter_rbis": 1.3,
                     "batter_runs_scored": 1.1, "batter_hits_runs_rbis": 1.6, "batter_walks": 1.05,
                     "batter_strikeouts": 1.05, "pitcher_strikeouts": 1.3, "pitcher_outs": 1.5,
                     "pitcher_hits_allowed": 1.2, "pitcher_earned_runs": 1.4, "pitcher_walks": 1.1},
    "americanfootball_nfl": {"player_receptions": 1.2, "player_pass_completions": 1.3,
                             "player_pass_attempts": 1.4, "player_rush_attempts": 1.3,
                             "player_pass_tds": 1.1, "player_pass_interceptions": 1.05,
                             "player_sacks": 1.2, "player_tackles_assists": 1.3, "player_tds_over": 1.0,
                             "player_rush_tds": 1.0, "player_reception_tds": 1.0, "player_rush_reception_tds": 1.0,
                             "player_pass_rush_reception_tds": 1.0,
                             # pick'em fantasy score (no book prices it): var ~ 4 x mean (RB mean 13 -> sd ~7, QB 18 -> sd ~8.5)
                             "player_fantasy_points": 4.0},
}
DISPERSION["basketball_nba"].update({"player_points_q1": 1.6, "player_rebounds_q1": 1.3, "player_assists_q1": 1.3,
                                     "player_fantasy_points": 2.5})
DISPERSION["basketball_wnba"] = DISPERSION["basketball_ncaab"] = dict(DISPERSION["basketball_nba"])
# Nov 6 2026 lab: NBA points and PRA outcomes spread wider around the closing mean than k = 2.0 / 2.5 allowed (var/mean 2.85 and
# 2.77 over 2025-26). Monthly walk-forward on 2025-26 + Oct 2026 alt lines, priced from the main line: points k 2.8 +1.06 mnats/row
# (t 5.1, day-clustered), PRA 3.2 +0.26 (t 3.1); the raw model's log loss also improves (t 14.9 / 9.8). Rebounds (best 1.3) helped
# alt lines but hurt the model (t -11), assists / threes were not significant: unchanged. WNBA / NCAAB, double-doubles and in-play
# remaining-stat chances keep the old shape until they are tested.
DISPERSION_PREV = {"basketball_nba": {"player_points": 2.0, "player_points_rebounds_assists": 2.5, "player_rebounds": 1.5}}
DISPERSION["basketball_nba"].update({"player_points": 2.8, "player_points_rebounds_assists": 3.2})
# Nov 7 2026 lab: NBA rebounds priced from the sharp main line spread narrower than k = 1.5 (var/mean 1.27). Monthly walk-forward
# on 2025-26 + Oct 2026 alt lines (k refit each month on the months before; fits 1.25-1.3 since January): +0.41 mnats/row, t 3.1
# day-clustered / 2.9 game-clustered, 25k rows. Our stat model's own mean is noisier than the market's and still wants 1.5
# (Nov 6: 1.3 cost the raw model 2.9 mnats, t -11), so the model keeps it via DISPERSION_MODEL (p_over(..., model=True)).
# In-play remaining-stat chances and double-doubles keep 1.5 (DISPERSION_PREV), WNBA / NCAAB keep 1.5.
DISPERSION["basketball_nba"]["player_rebounds"] = 1.3
DISPERSION_MODEL = {"basketball_nba": {"player_rebounds": 1.5}}
# Nov 22 2026 lab: NBA assists priced from the sharp main line spread narrower than k = 1.5. Walk-forward on live 2026-27 pulls
# (186 games Oct 27 - Nov 21, k refit daily on prior days, fits 1.15-1.25): +3.16 mnats per alt / pick'em row, t 2.99 game-clustered
# (pre-registered Nov 10 with PR / PA / RA / threes, Bonferroni bar 2.58); k 1.2 vs 1.5 on games after the Nov 10 look +3.25
# (t 2.80). Market side only: our stat model, in-play remaining-stat chances and double-doubles keep 1.5 until tested.
DISPERSION["basketball_nba"]["player_assists"] = 1.2
DISPERSION_MODEL["basketball_nba"]["player_assists"] = 1.5
DISPERSION_PREV["basketball_nba"]["player_assists"] = 1.5
DISPERSION["americanfootball_ncaaf"] = DISPERSION["americanfootball_nfl"]

# Dec 19 2026 lab: short nights. NBA ladders priced from the main line ran Over-heavy at the bottom (fair 96.5% hit 94.0%, 90-95% hit 90.3%):
# a single NB width can't carry the small chance of an early exit, foul trouble or a blowout. So pre-game market pricing is
# (1 - e) NB(m, k) + e x the average of NB(r m, k) over r in SHORT_R, m solved from the main line. e is shared by every market, k per market; both
# fit on 2025-26 + Oct 2026 closing lines only (+745 log-likelihood over the best single NB). Live 2026-27 ladders, all out of sample: +1.13
# mnats/row, t 4.5 clustered by game (362k rows, 252 games), no market worse at 2 SE; refitting k alone gained nothing (t -0.05).
# Market side only: rows keep `mean` (the single-NB mean: the model's level, in-play and tracker features read it) and carry meanS (m) beside it.
# Keep site/js/dist.js in sync.
SHORT_E, SHORT_R = 0.06, (0.1, 0.3, 0.5, 0.7, 0.9)
SHORT_K = {"basketball_nba": {"player_points": 2.77, "player_rebounds": 1.16, "player_assists": 1.09, "player_threes": 1.09,
                              "player_points_rebounds_assists": 2.63, "player_points_rebounds": 2.7, "player_points_assists": 2.63,
                              "player_rebounds_assists": 1.37}}
# Dec 21 2026 lab: NCAAB takes the NBA's shape as it is (nothing fit on college rows; it still had the NBA's original widths). Pre-registered, games
# from Nov 26 on: +3.18 mnats/row, t 2.69 clustered by game (23k rows, 122 games), points +7.8 (t 3.0), threes +4.4 (t 2.9), no market worse at
# 2 SE; Nov 3-25 +4.01 (t 4.2). DISPERSION (rows' mean, in-play) keeps the old widths.
SHORT_K["basketball_ncaab"] = SHORT_K["basketball_nba"]


def _is_normal(market):
    return market.endswith("_yds") or "longest" in market


def _sd_normal(market, m):
    if market == "player_pass_yds":
        return 0.19 * m + 22      # 2025-26 NFL backtest: outcomes around the close spread 1.3x the old 0.16m+18; alt-line log loss best near 1.2x
    if market == "player_rush_reception_yds":
        return 0.42 * m + 9
    return 0.45 * m + 8


def _phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _nb_cdf_tail(mean, k, t):
    """P(X >= t) for a negative binomial with mean `mean` and variance k*mean (Poisson when k=1)."""
    if t <= 0:
        return 1.0
    mean = max(mean, 1e-6)
    cdf = 0.0
    if k <= 1.0001:
        p = math.exp(-mean)
        for x in range(t):
            cdf += p
            p *= mean / (x + 1)
    else:
        r, q = mean / (k - 1), 1.0 / k          # successes, success prob
        logp = r * math.log(q)                   # P(X=0)
        for x in range(t):
            cdf += math.exp(logp)
            logp += math.log((x + r) / (x + 1)) + math.log(1 - q)
    return max(0.0, min(1.0, 1 - cdf))


def _gammainc_upper(a, x):
    """regularized upper incomplete gamma Q(a, x) (series below a+1, continued fraction above)"""
    if x <= 0:
        return 1.0
    gl = math.lgamma(a)
    if x < a + 1:
        term = s_ = 1.0 / a
        ap = a
        for _ in range(500):
            ap += 1
            term *= x / ap
            s_ += term
            if abs(term) < abs(s_) * 1e-12:
                break
        return 1 - s_ * math.exp(-x + a * math.log(x) - gl)
    b_ = x + 1 - a
    c, d = 1e300, 1 / b_
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b_ += 2
        d = an * d + b_
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b_ + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d
        h *= d * c
        if abs(d * c - 1) < 1e-12:
            break
    return math.exp(-x + a * math.log(x) - gl) * h


# yardage is right-skewed (a typical receiver game sits well below his average), so a symmetric curve around the mean
# overstates the over. Gamma with the same mean and sd; passing yards are close to symmetric and stay normal.
SKEWED_YDS = ("player_reception_yds", "player_rush_yds", "player_rush_reception_yds")


def p_over(market, mean, line, sport="", inplay=False, model=False):
    """Fair P(over) at `line`, pushes removed on whole-number lines. A period yardage market (player_pass_yds_q1) takes its
    full-game market's shape (normal or skewed) at the period's own mean, not the count model (keep site/js/dist.js in sync).
    model=True: our stat model's own mean (DISPERSION_MODEL where the model needs a different width than the market's mean)."""
    if "_yds" in market:
        market = re.sub(r"_(q[1-4]|1h|2h|h[12]|p[1-3])$", "", market)
    if market in SKEWED_YDS and mean > 0:
        sd = _sd_normal(market, mean)
        shape, scale = (mean / sd) ** 2, sd * sd / mean
        return _gammainc_upper(shape, max(line, 0) / scale)
    if _is_normal(market):
        return 1 - _phi((line - mean) / _sd_normal(market, mean))
    k = ((DISPERSION_PREV.get(sport, {}).get(market) if inplay else None) or (DISPERSION_MODEL.get(sport, {}).get(market) if model else None)
         or DISPERSION.get(sport, {}).get(market, 1.3))
    if line == math.floor(line):
        over = _nb_cdf_tail(mean, k, int(line) + 1)
        push = _nb_cdf_tail(mean, k, int(line)) - over
        return over / max(1e-9, 1 - push)
    return _nb_cdf_tail(mean, k, int(math.floor(line)) + 1)


def _short_tail(m, k, t):
    if t <= 0:
        return 1.0
    return (1 - SHORT_E) * _nb_cdf_tail(m, k, t) + SHORT_E * sum(_nb_cdf_tail(r * m, k, t) for r in SHORT_R) / len(SHORT_R)


def p_over_short(market, m, line, sport):
    """P(over) at `line` with short nights; m = the usual-night mean (short_mean). Pushes removed as in p_over."""
    k = SHORT_K[sport][market]
    over = _short_tail(m, k, int(math.floor(line)) + 1)
    if line == math.floor(line):
        return over / max(1e-9, 1 - (_short_tail(m, k, int(line)) - over))
    return over


def short_mean(market, line, fair_over, sport="", mean=None):
    """usual-night mean that reproduces the main line's fair under the short-night shape; None where the shape isn't used"""
    if market not in SHORT_K.get(sport, {}):
        return None
    if mean is None:
        mean = mean_from_line(market, line, fair_over, sport)
    lo, hi = 0.8 * mean, 1.3 * mean + 0.05          # always a little above the single-NB mean
    if not (p_over_short(market, lo, line, sport) <= fair_over <= p_over_short(market, hi, line, sport)):
        lo, hi = 0.0, max(line * 5 + 12, 12)
    for _ in range(24):
        mid = (lo + hi) / 2
        if p_over_short(market, mid, line, sport) < fair_over:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def p_from_main(market, main_line, main_fair_over, line, sport=""):
    """fair P(over) at another number of the same player and stat, from his main line's fair (market side, pre-game)"""
    mean = mean_from_line(market, main_line, main_fair_over, sport)
    ms = short_mean(market, main_line, main_fair_over, sport, mean)
    return p_over(market, mean, line, sport) if ms is None else p_over_short(market, ms, line, sport)


# NFL pick'em fantasy score (PrizePicks scoring, tracker.stat): no book prices it, so its mean is built from the player's
# sharp prop means. TDs: player_tds' mean (rush + rec TDs), else -ln(1 - P(anytime TD)). Keep site/js/projected.js fantasyMean in sync.
FANTASY_NFL = {"player_pass_yds": 0.04, "player_pass_tds": 4.0, "player_pass_interceptions": -1.0, "player_rush_yds": 0.1,
               "player_reception_yds": 0.1, "player_receptions": 1.0, "player_tds": 6.0}


def fantasy_mean_nfl(means, anytime_yes=None):
    """means: {market: sharp mean} for one player; None when no yardage or catches market prices him"""
    if not any(means.get(m) is not None for m in ("player_pass_yds", "player_rush_yds", "player_reception_yds", "player_receptions")):
        return None
    tds = means.get("player_tds")
    if tds is None and anytime_yes is not None and 0 < anytime_yes < 1:
        tds = -math.log(1 - anytime_yes)
    m = dict(means, player_tds=tds)
    return round(sum(w * (m.get(k) or 0) for k, w in FANTASY_NFL.items()), 2)


def mean_from_line(market, line, fair_over, sport=""):
    lo, hi = 0.0, max(line * 4 + 10, 10)
    for _ in range(60):
        mid = (lo + hi) / 2
        if p_over(market, mid, line, sport) < fair_over:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# markets where exactly one player wins (first scorer etc.): each book's prices across the field de-vig to 1
FIELD_MARKETS = {"player_first_basket": 1, "player_first_team_basket": 2, "player_1st_td": 1, "player_last_td": 1,
                 "player_goal_scorer_first": 1, "player_goal_scorer_last": 1, "player_first_goal_scorer": 1,
                 "player_last_goal_scorer": 1, "batter_first_home_run": 1}
ONE_SIDED_MARGIN = {"sharp": 0.03, "exchange": 0.02, "book": 0.07, "other": 0.08}


def _book_margins(bms):
    """median overround of each book's two-sided player props in this event (to strip vig from Yes-only prices)"""
    out = {}
    for bm in bms:
        ms = []
        for m in bm.get("markets", []):
            if not is_player_market(m["key"]):
                continue
            pairs = {}
            for o in m["outcomes"]:
                if o.get("name") in ("Over", "Under") and o.get("price"):
                    pairs.setdefault((o.get("description"), o.get("point")), {})[o["name"]] = 1 / o["price"]
            ms += [v["Over"] + v["Under"] - 1 for v in pairs.values() if len(v) == 2 and 0 < v["Over"] + v["Under"] - 1 < 0.2]
        if len(ms) >= 5:
            ms.sort()
            out[bm["key"]] = ms[len(ms) // 2]
    return out


def _one_sided_fair(plines, mk, margins):
    """Fair 'Yes' prices for markets nobody quotes two-sided. First-scorer style markets de-vig across the whole
    field; anytime-style markets strip each book's measured prop margin (1.5x, since one-way prices carry more).
    Returns {id(line): (fair_yes, weight)}."""
    out = {}
    lines = [l for l in plines if l.get("quotes") and l.get("outcomes") == ["Yes"]]
    if not lines:
        return out
    if mk in FIELD_MARKETS:
        tot, cnt = {}, {}
        for l in lines:
            for q in l["quotes"]:
                pe = q["prices"].get("Yes")
                if pe and not q["stale"]:
                    tot[q["book"]] = tot.get(q["book"], 0) + 1 / pe["dec"]
                    cnt[q["book"]] = cnt.get(q["book"], 0) + 1
        top = max(cnt.values(), default=0)
        ok = {b for b in tot if cnt[b] >= 0.6 * top and 0.9 * FIELD_MARKETS[mk] <= tot[b] <= 1.8 * FIELD_MARKETS[mk]}
        for l in lines:
            acc = ws = 0.0
            for q in l["quotes"]:
                pe = q["prices"].get("Yes")
                if pe and q["book"] in ok:
                    w = C.book(q["book"])["weight"] or 0.25
                    acc += w * (1 / pe["dec"]) / tot[q["book"]] * FIELD_MARKETS[mk]
                    ws += w
            if ws:
                out[id(l)] = (acc / ws, ws)
        return out
    for l in lines:
        # median of each book's margin-stripped price: one stale or mismatched book cannot drag the fair around
        vals = []
        for q in l["quotes"]:
            pe = q["prices"].get("Yes")
            if not pe or q["stale"]:
                continue
            m = margins.get(q["book"], ONE_SIDED_MARGIN.get(q["kind"], 0.08))
            vals.append(min(0.99, (1 / pe["dec"]) / (1 + 1.5 * m)))
        if len(vals) >= 3:
            vals.sort()
            k = len(vals)
            med = vals[k // 2] if k % 2 else (vals[k // 2 - 1] + vals[k // 2]) / 2
            out[id(l)] = (med, 0.75 * k)
    return out


# pick'em apps whose per-pick multipliers are not in the feed (the price is a placeholder)
FLEX_PAYOUT = {"prizepicks", "pick6"}
FLEX_STANDARD_MAX = 0.66      # beyond this chance the app nearly always cuts the multiplier, so it is not judged at 1x
STD_LEG = 1 / C.DFS_BREAKEVEN  # per-leg payout of a standard 2-pick (3x): 1.732


def min_mult(p):
    """smallest payout multiplier (relative to a standard pick) at which a side with chance p is worth taking"""
    return (1 / max(p, 1e-6)) / STD_LEG


def _norm_outcome(o):
    """some markets name the player in 'name' with no description: make every player outcome (player, Yes/No/Over/Under)"""
    if not o.get("description") and o.get("name") not in ("Over", "Under", "Yes", "No"):
        return {**o, "description": o.get("name"), "name": "Yes"}
    return o


def build_props(ev, label, live=False):
    """Returns {market: doc}. One Firestore doc per (event, market). live: an in-play pull, which keeps the single-NB shape."""
    _CTX.update(sport=ev.get("sport_key"), kind="prop", home=ev.get("home_team"))
    bms = ev.get("bookmakers", [])
    margins = _book_margins(bms)
    # fold alternate ladders into their base market so every line of a stat lives together
    merged = []
    for bm in bms:
        mk_map = {}
        for m in bm.get("markets", []):
            if not is_player_market(m["key"]):
                continue
            m = {**m, "outcomes": [_norm_outcome(o) for o in m.get("outcomes", [])]}
            base = base_market(m["key"])
            if base == m["key"] and C.book(bm["key"], bm.get("title"))["kind"] == "dfs":
                # where a pick'em line was listed: PrizePicks puts a discounted promo line in the main market, its
                # ordinary goblins in the alternates (discounts.py reads the mark)
                m["outcomes"] = [{**o, "_main": True} for o in m["outcomes"]]
            if base in mk_map:
                mk_map[base]["outcomes"] = mk_map[base]["outcomes"] + m["outcomes"]
            else:
                mk_map[base] = {**m, "key": base}
        merged.append({**bm, "markets": list(mk_map.values())})
    bms = merged
    markets = sorted({m["key"] for bm in bms for m in bm.get("markets", [])})
    docs = {}
    for mk in markets:
        def keyfn(o):
            player = o.get("description") or "?"
            pt = o.get("point")
            return (f"{player}|{pt}", o["name"], pt)
        grouped = _collect(bms, mk, keyfn)
        by_player = {}
        for lid, L in grouped.items():
            player = lid.split("|")[0]
            names = set()
            for q in L["quotes"].values():
                names.update(q["dec"].keys())
            if {"Over", "Under"} & names:
                outcomes = ["Over", "Under"]
            elif {"Yes", "No"} >= names:
                outcomes = ["Yes", "No"] if "No" in names else ["Yes"]
            else:
                outcomes = sorted(names)
            quotes = [q for q in L["quotes"].values() if q["book"]["kind"] != "dfs"]
            dfs = [q for q in L["quotes"].values() if q["book"]["kind"] == "dfs"]
            line = {"player": player, "point": L["point"], "dfs": [
                {"book": q["book"]["key"], "name": q["book"]["name"], "point": L["point"],
                 "dec": C.dfs_dec(q["book"]["key"], q["dec"]),
                 **({"pp": q["pp"]} if q.get("pp") else {}),
                 **({"inMain": True} if q.get("main") else {}),
                 **({"feedDec": q["dec"], "payEst": True} if q["book"]["key"] in C.DFS_PRICE_SCALE else {})} for q in dfs]}
            if quotes:
                _finish_line(line, quotes, outcomes)
                if len(outcomes) == 1:
                    line["fair"] = None  # one-sided market: no honest de-vig
                    line["fairAm"] = None
            else:
                line.update({"outcomes": outcomes, "fair": None, "quotes": [], "nBooks": 0,
                             "best": {}, "bestVenue": {}})
            by_player.setdefault(player, []).append(line)

        allp = [l for pl in by_player.values() for l in pl]
        os_fair = _one_sided_fair(allp, mk, margins)
        for l in allp:
            if id(l) in os_fair:
                fy, w = os_fair[id(l)]
                _reprice(l, {"Yes": fy}, "field de-vig" if mk in FIELD_MARKETS else "one-sided est.", w)
                l["oneSided"] = True
        rows = []
        for player, plines in by_player.items():
            two_sided = [l for l in plines if l.get("fair") and "Over" in l["fair"]]
            main = max(two_sided, key=lambda l: (l["fairWeight"], l["nBooks"]), default=None)
            mean = mean_s = None
            if main and main["point"] is not None:
                mean = mean_from_line(mk, main["point"], main["fair"]["Over"], ev["sport_key"])
                mean_s = None if live else short_mean(mk, main["point"], main["fair"]["Over"], ev["sport_key"], mean)
                main["isMain"] = True
            std_line = {(player, d["book"]): l["point"] for l in plines for d in l["dfs"]
                        if {"Over", "Under"} <= set(d.get("dec") or {}) and l["point"] is not None}
            for l in plines:
                # judge every pick'em line and every thin alt line from the main line's sharp fair
                if mean is not None and l["point"] is not None:
                    po = p_over(mk, mean, l["point"], ev["sport_key"]) if mean_s is None else p_over_short(mk, mean_s, l["point"], ev["sport_key"])
                    thin = l is not main and l.get("fairWeight", 0) < 0.6 * main["fairWeight"]
                    if (thin or not l.get("fair")) and l.get("quotes") and l["outcomes"] == ["Over", "Under"]:
                        _reprice(l, {"Over": po, "Under": 1 - po}, "model from main line", main["fairWeight"])
                        l["modelFair"] = True
                    for d in l["dfs"]:
                        d["fairOver"], d["fairUnder"] = _r(po), _r(1 - po)
                        # judge only the sides the app actually offers (goblins / demons are Over-only) against that
                        # side's own payout: the feed's price is the per-leg payout, so break-even = 1 / price
                        best = None
                        # PrizePicks / Pick6 list goblin and demon lines as Over-only with a placeholder price, so only
                        # their two-sided (standard) lines are judged; Underdog quotes real per-side payouts; Dabble's are converted (config.DFS_PRICE_SCALE)
                        if d["book"] in ("prizepicks", "pick6") and not {"Over", "Under"} <= set(d["dec"]):
                            # goblin (below the standard line: easier, pays less) or demon (above: harder, pays more);
                            # the feed carries no real payout, so show our chance and let the app's payout decide
                            ref = std_line.get((player, d["book"]), main["point"] if main else None)
                            if ref is not None and l["point"] != ref:
                                d["alt"] = "goblin" if l["point"] < ref else "demon"
                                d["std"] = ref
                                # a discounted promo line, not an ordinary goblin: one-sided and below the app's own
                                # line but listed in its MAIN market (PrizePicks, Dec 17: McCaffrey 46.5 rush yards
                                # beside the 62.5), or a Pick6 yardage number off its x4.5 / x9.5 ladder (its Stat Slices)
                                if d["alt"] == "goblin" and (d.get("inMain") or (
                                        d["book"] == "pick6" and "yds" in mk and round(l["point"] % 5, 1) != 4.5)):
                                    d["disc"] = "main" if d.get("inMain") else "ladder"
                            else:
                                d["alt"] = True
                            d["pOver"] = _r(po)
                            d["minMult"] = {"Over": _r(min_mult(po))}
                            continue
                        # PrizePicks standard (two-sided) lines pay the fixed power/flex table: a known price.
                        # DK Pick6 sets a multiplier per pick (0.6x on a heavy favorite) that the feed doesn't carry;
                        # it follows DraftKings' own price, so the multiplier is estimated from DraftKings' no-vig
                        # chance of that side (standard 1x up to the 2-pick break-even, scaled down past it, with a
                        # little margin) and the edge is judged at that estimate. No DraftKings price: not judged.
                        flex = d["book"] in FLEX_PAYOUT and d["book"] != "prizepicks"
                        est = {}
                        if d["book"] == "pick6":
                            dk = next((q for q in l.get("quotes") or [] if q["book"] == "draftkings"), None)
                            if dk and {"Over", "Under"} <= set(dk.get("prices") or {}):
                                # Pick6 follows DraftKings' own price, margin included (what Vince sees in the app),
                                # not the no-vig chance: break-even over DraftKings' implied chance, capped at 1x
                                for s_ in ("Over", "Under"):
                                    q = 1 / dk["prices"][s_]["dec"]
                                    est[s_] = _r(max(0.35, min(1.0, C.DFS_BREAKEVEN / q)))
                            d["estMult"] = est or None
                        if flex:
                            # the smallest multiplier worth taking for each side, to check against what the app shows
                            d["minMult"] = {s_: _r(min_mult(ps_)) for s_, ps_ in (("Over", po), ("Under", 1 - po)) if s_ in d["dec"]}
                        for side, ps in (("Over", po), ("Under", 1 - po)):
                            if side not in d["dec"] or not (0.15 <= ps <= 0.85):
                                continue
                            if flex and side not in est:
                                continue        # no way to know this pick's multiplier
                            px = d["dec"][side]
                            be = C.DFS_BREAKEVEN / est[side] if flex else (C.DFS_BREAKEVEN if d["book"] == "prizepicks" else (1 / px if px and px > 1 else C.DFS_BREAKEVEN))
                            e = ps - be
                            if best is None or e > best[2]:
                                best = (side, ps, e, be)
                        if best:
                            d["side"], d["p"], d["edge"], d["be"] = best[0], _r(best[1]), _r(best[2]), _r(best[3])
                            d["flex"] = flex
                            if flex:
                                d["mult"] = est.get(best[0])      # the estimated multiplier the edge was judged at
                rows.append(l)
            if mean is not None:
                for l in plines:
                    l["mean"] = round(mean, 2)
                    if mean_s is not None:
                        l["meanS"] = round(mean_s, 3)
        if rows:
            docs[mk] = {"links": venue_links(ev), "id": ev["id"], "sport": ev["sport_key"], "league": label,
                        "home": ev["home_team"], "away": ev["away_team"],
                        "commence": ev["commence_time"], "market": mk, "rows": rows}
    return docs


# ---------------------------------------------------------------------------
# Edge list across everything

_PERIODS = {"q1": "1Q", "q2": "2Q", "q3": "3Q", "q4": "4Q", "h1": "1H", "h2": "2H", "p1": "1P", "p2": "2P", "p3": "3P",
            "1st_1_innings": "1st inn", "1st_3_innings": "F3", "1st_5_innings": "F5", "1st_7_innings": "F7",
            "s1": "1st set", "s2": "2nd set"}


def market_qual(mk):
    """unit qualifier for markets that are not counted in points/goals/runs"""
    return " corners" if mk.endswith("_corners") else " cards" if mk.endswith("_cards") else " sets" if "_set_" in mk else ""


def market_period(mk):
    for k, v in _PERIODS.items():
        if mk.endswith("_" + k):
            return v + " "
    return ""


DFS_BE = C.DFS_BREAKEVEN


def support_band(r):
    """model position between the venue price (0) and our fair (1)"""
    return "below" if r < 0 else "between" if r < 1.0 else "near" if r < 1.5 else "beyond"


def edges(game_docs, prop_docs, min_edge=C.EDGE_LEAN, min_weight=2.0):
    out = []

    def scan(doc, line, label):
        if not line.get("fair") or line.get("fairWeight", 0) < min_weight:
            return
        if line.get("modelFair") and min(line["fair"].values()) < 0.15:
            return  # far-tail alt lines: the stat model is not trusted that far out
        for q in line["quotes"]:
            if not q["venue"] or q["stale"]:
                continue
            for o, pe in q["prices"].items():
                e = pe.get("edge")
                if e is not None and e >= min_edge:
                    mp = (line.get("model") or {}).get(o)
                    logic = None if mp is None else "agrees" if mp >= pe["cost"] + 0.01 else "disagrees" if mp < pe["cost"] - 0.02 else "neutral"
                    pt = line.get("point")
                    if pt is not None and "spreads" in (line.get("market") or "") and o == doc.get("away"):
                        pt = -pt            # the away side's own handicap
                    out.append({"modelP": mp, "logic": logic,
                        "gameId": doc["id"], "league": doc["league"], "commence": doc["commence"],
                        "matchup": f"{doc['away']} @ {doc['home']}", "market": line.get("market") or doc.get("market"),
                        "side": o, "point": pt, "team": line.get("team"),
                        "label": label(o), "book": q["book"], "bookName": q["name"], "avail": pe.get("avail"),
                        **C.venue_ids(pe, q["prices"], o),
                        **({"vl": doc["links"][q["book"]]} if (doc.get("links") or {}).get(q["book"]) else {}),
                        "am": pe.get("allInAm", pe["am"]), "cost": pe.get("cost"), "fair": line["fair"][o],
                        "fairAm": line["fairAm"][o], "edge": e, "ev": pe.get("ev"),
                        "fairWeight": line["fairWeight"], "model": bool(line.get("modelFair")), "est": bool(line.get("oneSided")),
                        "main": bool(line.get("isMain")) or line.get("point") is None,
                        **({"fairShift": line["fairShift"], "fairRaw": line["fairRaw"].get(o)} if line.get("fairShift") else {}),
                    })

    for g in game_docs:
        for l in g["lines"]:
            mk = l["market"]
            pre = market_period(mk)
            if mk == "h2h":
                scan(g, l, lambda o: f"{o} ML")
            elif mk == "h2h_3way":
                scan(g, l, lambda o: f"{o} (regulation)")
            elif "spreads" in mk:
                scan(g, l, lambda o, l=l, g=g, pre=pre, q=market_qual(mk): f"{pre}{o} {(l['point'] if o == g['home'] else -l['point']):+g}{q}")
            elif "team_totals" in mk:
                scan(g, l, lambda o, l=l, pre=pre, q=market_qual(mk): f"{pre}{l.get('team')} {o} {l['point']:g}{q}")
            elif "totals" in mk:
                scan(g, l, lambda o, l=l, pre=pre, q=market_qual(mk): f"{pre}{o} {l['point']:g}{q}")
            else:
                scan(g, l, lambda o, l=l, pre=pre, mk=mk: f"{pre}{mk.replace('_', ' ')}: {o}" + (f" {l['point']:g}" if l.get("point") is not None else ""))
    for p in prop_docs:
        for l in p["rows"]:
            n0 = len(out)
            mname = re.sub(r"^(player|batter|pitcher)_", "", p["market"]).replace("_", " ")
            scan(p, l, lambda o, l=l, mname=mname: f"{l['player']} {o} {l['point']:g} {mname}" if l.get("point") is not None
                 else f"{l['player']} {mname}" + ("" if o == "Yes" else f": {o}"))
            for x in out[n0:]:
                x["player"], x["headshot"], x["last10"], x["point"] = l["player"], l.get("headshot"), l.get("last10"), l.get("point")
            for d in l.get("dfs", []):
                if d.get("edge") is not None and d["edge"] >= 0.02 and C.book(d["book"]).get("venue"):     # an app he can use where he is (config.REGION)
                    mp = (l.get("model") or {}).get(d["side"])
                    be = d.get("be") or C.DFS_BREAKEVEN
                    logic = None if mp is None else "agrees" if mp >= be + 0.01 else "disagrees" if mp < be - 0.02 else "neutral"
                    out.append({"modelP": mp, "logic": logic,
                        "gameId": p["id"], "league": p["league"], "commence": p["commence"],
                        "matchup": f"{p['away']} @ {p['home']}", "market": p["market"],
                        "label": f"{l['player']} {d['side']} {d['point']} {p['market'].replace('player_', '').replace('_', ' ')}", "side": d["side"],
                        "book": d["book"], "bookName": d["name"], "am": None, "pickem": True,
                        "player": l["player"], "headshot": l.get("headshot"), "last10": l.get("last10"), "point": d["point"],
                        "fair": d["p"], "edge": d["edge"], "fairWeight": l.get("fairWeight"), "be": d.get("be"),
                        "minMult": (d.get("minMult") or {}).get(d["side"]), "flex": d.get("flex"), "estMult": d.get("mult"), "payEst": d.get("payEst"),
                        **({"pp": d["pp"][d["side"]]} if (d.get("pp") or {}).get(d["side"]) else {}),
                    })
    # support ratio: where the model sits between the venue's price (0) and our fair (1). Between the two, both sources say the
    # price is cheap and the model is the cautious one; past 1.5 the model is more bullish than the fair, which on our own
    # data (5%+ edges, Oct-Nov 2026) marks a shared error (model-shaped alt fairs), not support: -8 to -11 pts vs fair.
    for x in out:
        mp, fair = x.get("modelP"), x.get("fair")
        cost = (x.get("be") or DFS_BE) if x.get("pickem") else x.get("cost")
        if mp is None or fair is None or cost is None or fair - cost < 0.005:
            continue
        x["support"] = round((mp - cost) / (fair - cost), 3)
        x["supBand"] = support_band(x["support"])
    # rank: model-derived fairs (alt lines, pick'em lines) count half until backtests earn them more trust
    for x in out:
        w = 0.5 if x.get("model") or x.get("pickem") or x.get("est") else 1.0
        if not x.get("player") and not x.get("pickem"):
            pass        # game lines: the model's side has done worse than the market when it disagrees (Nov 20): no vote
        elif x.get("supBand"):
            w *= {"below": 0.4, "between": 1.5, "near": 1.2, "beyond": 0.6}[x["supBand"]]
        else:
            w *= {"agrees": 1.5, "disagrees": 0.4}.get(x.get("logic"), 1.0)
        x["score"] = round(x["edge"] * w, 4)
    out.sort(key=lambda x: -x["score"])
    return out
