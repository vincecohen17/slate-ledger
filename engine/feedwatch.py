"""A venue dropping out of the odds feed (Dec 22).

On Dec 21 The Odds API sent no Novig bookmaker on any line pull from 16:47Z to 23:48Z and nothing said so: Novig was just missing
from main lines (the direct read can only re-price quotes the feed lists). Each pre-game run now counts, per league, how many
pre-game games each of Vince's venues quotes on a main line; a venue that was on a league's board in the last SEEN_H hours and is
on none of them now, for DOWN_MIN minutes, is listed in status.feedDown (site header) and alerted once (alerts.feed).

State: latest/feedwatch_state.json {seen: {venue: {league: {at, n}}}, down: {venue: {since, leagues, alerted}}}."""
import json
import os
from datetime import datetime, timedelta

import config as C

MAIN = {"h2h", "spreads", "totals"}
FRESH_MIN = 45      # a league counts only while its line pull is this recent
DOWN_MIN = 30       # missing this long before it is called
SEEN_H = 6          # ... having been on that league's board within this many hours
MIN_ON = 3          # "on a league's board" = this many games, or half of them
ONE_LEAGUE_GAMES = 5    # one league alone calls it only with this many pre-game games (a slate running off is not an outage)


def venues():
    return [k for k, b in C.BOOKS.items() if b.get("venue") and b.get("kind") != "dfs"]


def _dt(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def collect(game_docs, lines_at, now):
    """{league: {"games": n pre-game games with a fresh line pull, "books": {book: games it quotes a main line on}}}"""
    fresh = set()
    for sport, at in (lines_at or {}).items():
        try:
            if (now - _dt(at)).total_seconds() <= FRESH_MIN * 60:
                fresh.add(C.label(sport))
        except Exception:
            pass
    start = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}
    for g in game_docs:
        lg = g.get("league")
        if lg not in fresh or (g.get("commence") or "") <= start:
            continue
        books = {q.get("book") for l in g.get("lines") or [] if l.get("market") in MAIN for q in l.get("quotes") or []}
        if not books:
            continue
        d = out.setdefault(lg, {"games": 0, "books": {}})
        d["games"] += 1
        for b in books:
            d["books"][b] = d["books"].get(b, 0) + 1
    return out


def step(state, seen, now, watch=None):
    """-> (state, down [{venue, name, leagues, since}], events [("down" | "back", entry)])"""
    st = {"seen": dict((state or {}).get("seen") or {}), "down": dict((state or {}).get("down") or {})}
    t, events, down = now.isoformat(), [], []
    for v in (watch or venues()):
        sv = dict(st["seen"].get(v) or {})
        here = []
        for lg, d in seen.items():
            n = d["books"].get(v, 0)
            if n:
                here.append(lg)
            if n >= MIN_ON or (n and n * 2 >= d["games"]):
                sv[lg] = {"at": t, "n": n}
        sv = {lg: x for lg, x in sv.items() if now - _dt(x["at"]) <= timedelta(hours=SEEN_H)}
        st["seen"][v] = sv
        was = [lg for lg in sv if lg in seen and seen[lg]["games"] >= MIN_ON]            # leagues it should be on right now
        last = max((x["at"] for x in sv.values()), default=None)
        gone = bool(was) and not here and last and now - _dt(last) >= timedelta(minutes=DOWN_MIN) and (
            len(was) >= 2 or seen[was[0]]["games"] >= ONE_LEAGUE_GAMES)
        cur = st["down"].get(v)
        if gone:
            if not cur:
                cur = st["down"][v] = {"since": min(sv[lg]["at"] for lg in was), "leagues": sorted(was)}
                events.append(("down", {"venue": v, "name": C.book(v)["name"], **cur}))
            else:
                cur["leagues"] = sorted(set(cur.get("leagues") or []) | set(was))
            down.append({"venue": v, "name": C.book(v)["name"], "leagues": cur["leagues"], "since": cur["since"]})
        elif cur and here:
            events.append(("back", {"venue": v, "name": C.book(v)["name"], **cur, "back": t}))
            st["down"].pop(v, None)
        elif cur:
            down.append({"venue": v, "name": C.book(v)["name"], "leagues": cur["leagues"], "since": cur["since"]})   # nothing fresh to judge by
    return st, down, events


def run(game_docs, lines_at, data_dir, now, log=print):
    """one run's check; returns (down, events) and keeps the state file"""
    path = os.path.join(data_dir, "latest", "feedwatch_state.json")
    try:
        state = json.load(open(path))
    except Exception:
        state = {}
    state, down, events = step(state, collect(game_docs, lines_at, now), now)
    json.dump(state, open(path, "w"))
    for kind, e in events:
        log(f"feed watch: {e['name']} {'missing from' if kind == 'down' else 'back on'} the odds feed ({', '.join(e['leagues'])})")
    return down, events
