"""Polymarket US order-book depth (Dec 14): the dollars actually on offer behind a Polymarket price.

The Odds API sends bet limits for Kalshi, Novig and ProphetX on nearly every quote, but for Polymarket US only on main
lines (70 of 1,319 outcomes on one NFL game), so alt lines and props showed prices that held only a few cents (Vince
hit two the same night). Polymarket's own public gateway has the books:

    GET https://gateway.polymarket.us/v1/events/slug/{event slug}   every market of the event: slug, sportsMarketType,
                                                                    sportsMarketTypeV2, line, question, marketSides
                                                                    [{description, long, team {name}}]
    GET https://gateway.polymarket.us/v1/markets/{market slug}/book {marketData: {bids, offers: [{px {value}, qty}]}}

Each market is one YES ("long") contract: the long side is bought at the offers, the other side (No, Under, the
opposing team, the minus spread) is bought by selling long, at 1 - bid. qty is shares ($1 payout each), so the dollars at
a level are qty x price. The event slug comes from the Odds API's bookmaker link (includeLinks), e.g.
https://polymarket.us/event/nfl-pit-jax-2026-12-14. The gateway sits behind Cloudflare: one call every 2 s, and a 429 is
waited out. No login, nothing placed.

Player props are "N+" markets: the Odds API's Over x.5 is the gateway's line x + 0.5, Yes; Under is No.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

import oddsmath as M

GW = "https://gateway.polymarket.us"
UA = {"User-Agent": "Mozilla/5.0 (slate-ledger)", "Accept": "application/json"}
GAP = 2.0                 # seconds between gateway calls
TOL = 0.01                # dollars a leg can take within 1c of the best price also count (avail1c)

PROP = {"player_points": "player_points", "player_rebounds": "player_rebounds", "player_assists": "player_assists",
        "player_threes": "player_threes", "player_points_rebounds_assists": "player_points_rebounds_assists",
        "player_steals": "player_steals", "player_blocks": "player_blocks", "player_double_double": "player_double_double",
        "player_triple_double": "player_triple_double",
        "player_reception_yds": "player_receiving_yards", "player_receptions": "player_receptions",
        "player_rush_yds": "player_rushing_yards", "player_pass_yds": "player_passing_yards",
        "player_pass_attempts": "player_passing_attempts", "player_pass_completions": "player_passing_completions",
        "player_rush_attempts": "player_rushing_attempts", "player_pass_tds": "player_passing_touchdowns",
        "player_pass_interceptions": "player_interceptions_thrown", "player_anytime_td": "player_touchdowns",
        "player_reception_longest": "player_longest_reception", "player_rush_reception_yds": "player_scrimmage_yards",
        "player_goals": "player_goals", "player_shots_on_goal": "player_shots_on_goal", "player_total_saves": "player_saves",
        "player_power_play_points": "player_power_play_points"}
PERIOD = {"h1": "first_half", "h2": "second_half", "q1": "first_quarter", "q2": "second_quarter", "q3": "third_quarter",
          "q4": "fourth_quarter", "p1": "first_period", "p2": "second_period", "p3": "third_period"}
PERIOD_WORDS = tuple(PERIOD.values())


def _norm(s):
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower().replace(".", "").replace("'", "")).strip()


class Gateway:
    def __init__(self, max_calls=40, log=print):
        self.max_calls, self.calls, self.log = max_calls, 0, log
        self._last, self._events, self._books = 0.0, {}, {}

    def _get(self, path):
        if self.calls >= self.max_calls:
            return None
        w = self._last + GAP - time.time()
        if w > 0:
            time.sleep(w)
        for attempt in range(3):
            self._last = time.time()
            self.calls += 1
            try:
                with urllib.request.urlopen(urllib.request.Request(GW + path, headers=UA), timeout=20) as r:
                    return json.loads(r.read().decode() or "null")
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 2:
                    time.sleep(min(15, int(e.headers.get("Retry-After") or 10) + 1))
                    continue
                return None
            except Exception:
                return None
        return None

    def event(self, slug):
        if slug not in self._events:
            body = self._get(f"/v1/events/slug/{slug}") or {}
            evs = body.get("events") or ([body["event"]] if body.get("event") else [])
            self._events[slug] = (evs[0].get("markets") or []) if evs else []
        return self._events[slug]

    def book(self, mslug):
        if mslug not in self._books:
            self._books[mslug] = ((self._get(f"/v1/markets/{mslug}/book") or {}).get("marketData")) or None
        return self._books[mslug]


def slug_from_payload(payload):
    """the Polymarket US event slug from an Odds API event payload fetched with includeLinks"""
    for bm in (payload or {}).get("bookmakers") or []:
        if bm.get("key") == "polymarket_us" and bm.get("link"):
            return bm["link"].rstrip("/").split("/")[-1].split("?")[0]
    return None


def slug_for_game(data_dir, gid):
    try:
        return slug_from_payload(json.load(open(os.path.join(data_dir, "latest", "raw", f"event_{gid}.json"))))
    except Exception:
        return None


def _period(mkey):
    m = re.search(r"_(h[12]|q[1-4]|p[1-3])$", mkey or "")
    return PERIOD.get(m.group(1)) if m else None


def _base(mkey):
    m = (mkey or "")
    m = m[len("alternate_"):] if m.startswith("alternate_") else m
    return m[:-len("_alternate")] if m.endswith("_alternate") else m


def find(markets, leg, player=None):
    """(market, long) for one leg {market, side, point, team?} or (None, None)"""
    mk = _base(leg.get("market"))
    side, pt = leg.get("side"), leg.get("point")
    per = _period(mk)
    root = re.sub(r"_(h[12]|q[1-4]|p[1-3])$", "", mk)

    def per_ok(t):
        return (per in t) if per else not any(w in t for w in PERIOD_WORDS)

    def teams(m):
        return [((s.get("team") or {}).get("name"), s) for s in m.get("marketSides") or []]

    for m in markets:
        t, v2, line = m.get("sportsMarketType") or "", m.get("sportsMarketTypeV2") or "", m.get("line")
        if root == "h2h" and v2.endswith("MONEYLINE") and per_ok(t):
            for name, s in teams(m):
                if name == side:
                    return m, bool(s.get("long"))
        elif root == "spreads" and v2.endswith("SPREAD") and per_ok(t) and pt is not None and line is not None \
                and abs(float(line) - abs(pt)) < 1e-6:
            for name, s in teams(m):
                d = (s.get("description") or "").strip()
                if name == side and d[:1] == ("-" if pt < 0 else "+"):
                    return m, bool(s.get("long"))
        elif root in ("totals", "team_totals") and v2.endswith("TOTAL") and per_ok(t) and pt is not None and line is not None \
                and abs(float(line) - pt) < 1e-6:
            tn = [n for n, _ in teams(m) if n]
            if (root == "totals") != (not tn):
                continue
            if root == "team_totals" and leg.get("team") not in tn:
                continue
            for _, s in teams(m):
                if (s.get("description") or "") == side:
                    return m, bool(s.get("long"))
        elif root in PROP and v2.endswith("PROP") and t.endswith(PROP[root]) and player \
                and _norm(player) in _norm(m.get("question")):
            if root in ("player_anytime_td", "player_double_double", "player_triple_double"):
                want_line = 1 if root == "player_anytime_td" else None
                yes = side in ("Yes", "Over")
            else:
                if pt is None:
                    continue
                want_line, yes = pt + 0.5, side == "Over"
            if want_line is not None and (line is None or abs(float(line) - want_line) > 1e-6):
                continue
            return m, yes
    return None, None


def depth(book, long, need=None):
    """{px, cost, avail, avail1c} for buying the given side of a book, or None if that side is empty. With need (dollars) and
    less than that at the best price, the leg is priced where `need` actually fills: px / cost / am are the worst level
    reached, avail the dollars up to it, walked True and top {px, avail, am} what the top of book was (Dec 23: the top price
    of a Polymarket prop often holds a share or two, and every "arb" built on it failed its re-check)"""
    if not book:
        return None
    lv = []
    if long:
        for o in book.get("offers") or []:
            try:
                lv.append((float(o["px"]["value"]), float(o["qty"])))
            except Exception:
                pass
    else:
        for b in book.get("bids") or []:
            try:
                lv.append((1 - float(b["px"]["value"]), float(b["qty"])))
            except Exception:
                pass
    lv = sorted(x for x in lv if 0 < x[0] < 1 and x[1] > 0)
    if not lv:
        return None
    px = lv[0][0]
    at = sum(q * p for p, q in lv if p <= px + 1e-9)
    near = sum(q * p for p, q in lv if p <= px + TOL + 1e-9)
    cost = M.all_in_prob(px, "polymarket")
    out = {"px": round(px, 4), "cost": round(cost, 4), "am": M.american_from_prob(cost), "avail": int(at), "avail1c": int(near)}
    if need and at < need and len(lv) > 1:
        cum, last = 0.0, px
        for p, q in lv:
            cum, last = cum + q * p, p
            if cum >= need:
                break
        if last > px + 1e-9:
            c2 = M.all_in_prob(last, "polymarket")
            out.update(px=round(last, 4), cost=round(c2, 4), am=M.american_from_prob(c2), avail=int(cum), walked=True,
                       top={"px": round(px, 4), "avail": int(at), "am": M.american_from_prob(cost)})
    return out


def leg_depth(gw, slug, leg, player=None, need=None):
    """the book behind one Polymarket leg: {px, cost, am, avail, avail1c, mslug} or None (no slug / no match / no book)"""
    if not slug:
        return None
    m, long = find(gw.event(slug), leg, player)
    if not m:
        return None
    d = depth(gw.book(m["slug"]), long, need)
    if d:
        d["mslug"] = m["slug"]
    return d


def pm_depth(gw, pm, need=None):
    """the same from a leg's own id ("<market slug>:long|short", stamped by the direct read): no event lookup, one book call"""
    slug, _, side = (pm or "").rpartition(":")
    return depth(gw.book(slug), side == "long", need) if slug else None


def annotate_edges(edges, data_dir, now, gw=None, top=12, log=print):
    """the biggest sharp-priced Polymarket edges (unmuted first) get their real size from the book (e['avail'], availSrc
    'book'); edges whose book can't be read are marked sizeUnknown. Only pre-game ones starting within 12 h, top 12 a
    run, to stay inside the gateway's rate limit."""
    from datetime import datetime
    gw = gw or Gateway(max_calls=top * 2 + 6, log=log)
    pm = []
    for e in edges:
        if e.get("book") != "polymarket_us" or e.get("live") or e.get("avail") is not None or e.get("pickem") or e.get("model") \
                or e.get("est") or (e.get("fairWeight") or 0) < 2 or not (0.02 <= (e.get("edge") or 0) < 0.25):
            continue        # the ones the Take orders tab and alerts can show: sharp-priced, 2%+ (muted kinds included)
        try:
            hrs = (datetime.fromisoformat(e["commence"].replace("Z", "+00:00")) - now).total_seconds() / 3600
        except Exception:
            continue
        if 0 < hrs < 12:
            pm.append(e)
    pm.sort(key=lambda e: (bool(e.get("muted")), -(e.get("edge") or 0)))
    n = 0
    for e in pm[:top]:
        d = leg_depth(gw, slug_for_game(data_dir, e.get("gameId")), e, e.get("player"))
        if d:
            e["avail"], e["availSrc"], e["bookCost"] = d["avail"], "book", d["cost"]
            n += 1
        else:
            e["sizeUnknown"] = True
    if pm:
        log(f"polymarket depth: {n} of {min(top, len(pm))} top edges sized from the book ({gw.calls} gateway calls)")
    return n
