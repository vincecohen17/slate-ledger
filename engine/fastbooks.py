"""Fast books: keep the exchange prices on the board current between engine runs.

The full run prices everything about every 5 minutes. In between, the prices that move fastest are the ones other bettors
set: Kalshi, Novig, ProphetX. Each published edge and arb leg at those venues carries the venue's own ids (config.venue_ids),
so one pass can re-read just those books (a handful of calls, a few seconds, no Odds API credits) and publish the price a
taker pays now, the dollars on offer and the edge against the same fair. READ-ONLY: GET requests, nothing is placed.

  source(edges, opps)   what to re-read, built by the full run -> RTDB pre/fastsrc
  price(src, books)     {key: {c all-in cost, am, av dollars, e edge, ev} | 0 when the venue no longer offers it}
  Loop.step()           one pass: fetch the source when it changed, read the books, publish RTDB pre/fast (+ pre/fastAt)

Runs from the watcher once a minute (run.py _fast_pass) and, when there is an always-on box, from mode fastloop every
FAST_EVERY_S seconds; the watcher stands down while another writer's pre/fastAt is fresh. The site lays pre/fast over
S.edges and S.opps (store.js applyFast) while it is newer than the board and under 3 minutes old.
"""
import base64
import json
import os
import time
import zlib
from datetime import datetime, timedelta, timezone

import build
import oddsmath as M
import config as C
import direct

VENUES = ("kalshi", "novig", "prophetx", "polymarket_us")
EVERY_S = int(os.environ.get("FAST_EVERY_S") or 20)
COOL_S = 300                    # a venue that refused us (429 / repeated errors) is left alone this long


def key(e):
    """the site's key for an edge (views/takes.js keyOf): numbers written as JavaScript writes them"""
    pt = e.get("point")
    return "|".join([e.get("gameId") or "", e.get("market") or "", str(e.get("side") or ""), "" if pt is None else f"{pt:g}",
                     e.get("player") or "", e.get("book") or ""])


TAKE_MIN = 0.005                # an exchange price this far under the fair is a take (the Live takes page's floor)
DEPTH_KEEP_S = 200              # a book read this long ago still stands (its top is checked against the price read now)
LV_MAX = 6


def is_take(e):
    """an exchange price a taker could act on: a market-set fair (not our model, not an estimate), not a feed error"""
    return bool(e.get("book") in VENUES and not e.get("pickem") and not e.get("model") and not e.get("est") and not e.get("live")
                and (e.get("fairWeight") or 0) >= 2 and TAKE_MIN <= (e.get("edge") or 0) < 0.25)


def with_takes(edges, n=400, extra=300):
    """the first n edges plus every take past them: the published list is cut by rank, and muted takes rank low"""
    return list(edges[:n]) + [e for e in edges[n:] if is_take(e)][:extra]


def _eid(link):
    t = direct._tail(link).split("-")[-1]
    return int(t) if t.isdigit() else None


def source(edges, opps, now_iso=None, watch=None, bv_off=False):
    """the rows to re-read; with now_iso, edges on games that have started are left out (their books are live). watch = arbscan.watch
    rows: exchange sides that are close to an arb with another venue, re-read so the minute scan can see one open (row["w"])"""
    rows = []

    def add(k, x):
        v = x.get("book")
        r = {"k": k, "v": v, "f": x.get("fair")}
        if v == "kalshi" and x.get("kt"):
            r["kt"] = x["kt"]
        elif v == "novig" and x.get("nid") and x.get("onid"):
            r["nid"], r["onid"] = x["nid"], x["onid"]
            ev = direct._tail(x.get("vl"))
            if len(ev) > 20:                 # Novig's own event id: read just that game when the window read missed it
                r["ev"] = ev
        elif v == "prophetx" and x.get("lid") and _eid(x.get("vl")):
            r["lid"], r["eid"] = x["lid"], _eid(x["vl"])
        elif v == "polymarket_us" and x.get("pm"):
            r["pm"] = x["pm"]
        else:
            return
        rows.append(r)

    for e in edges or []:
        if not e.get("pickem") and not e.get("live") and not (now_iso and (e.get("commence") or "9") <= now_iso):
            n = len(rows)
            add(key(e), e)
            if len(rows) > n and is_take(e):           # t: a take (its edge, for ordering): the pass reads the book behind it too
                rows[-1]["t"] = round(e["edge"], 4)        # ... and the words and link a phone alert needs (take_alerts)
                rows[-1].update({a: e[b] for a, b in (("lb", "label"), ("mu", "matchup"), ("cm", "commence"), ("lg", "league"), ("vl", "vl")) if e.get(b)})
                if e.get("muted"):
                    rows[-1]["mt"], rows[-1]["pol"] = str(e["muted"])[:80], bool(e.get("policy"))
    for o in opps or []:
        for i, l in enumerate(o.get("legs") or []):
            if o.get("key"):
                n = len(rows)
                add(f"{o['key']}#{i}", l)
                if len(rows) > n and l.get("book") == "polymarket_us":
                    rows[-1]["d"] = 1          # d: read this leg's book too (Polymarket's bulk read has no size; Dec 27)
    for x in watch or []:
        n = len(rows)
        add(x["k"], x)
        if len(rows) > n:
            rows[-1]["w"] = x["w"]
    # bvOff: cfg bovadaDirect false, carried here because the always-on box has no data repo to read the setting from
    return {"rows": rows, "eids": sorted({r["eid"] for r in rows if r.get("eid")}), **({"bvOff": True} if bv_off else {})}


def books(src, now, skip=(), log=print):
    """read the top of book for just the markets in the source"""
    bk = direct.Books()
    rows = src.get("rows") or []
    tick = sorted({r["kt"].rsplit(":", 1)[0] for r in rows if r.get("kt")})
    jobs = (("kalshi", bool(tick), lambda: bk.load_kalshi(tick)),
            ("novig", any(r["v"] == "novig" for r in rows), lambda: bk.load_novig(now, [], hours=50, budget=10)),
            ("prophetx", bool(src.get("eids")), lambda: bk.load_prophetx(src["eids"])),
            ("polymarket_us", any(r.get("pm") for r in rows), lambda: bk.load_polymarket_markets([r["pm"].rsplit(":", 1)[0] for r in rows if r.get("pm")])))
    for name, want, fn in jobs:
        if not want or name in skip:
            continue
        try:
            fn()
        except Exception as e:
            log(f"fast {name} failed: {type(e).__name__}: {str(e)[:100]}")
    if "novig" not in skip and bk.ok.get("novig"):
        import novig
        miss = list(dict.fromkeys(r["ev"] for r in rows if r["v"] == "novig" and r.get("ev") and r["nid"] not in bk.n_seen))
        for ev in miss[:12]:
            if novig.STATE.get("stop"):
                break
            try:
                d = novig.get("/v3/catalog/markets", {"event": ev, "limit": 2000})
                bk._novig_items(d.get("items") if isinstance(d, dict) else None)
            except Exception as e:
                log(f"fast novig event failed: {type(e).__name__}: {str(e)[:80]}")
                break
    return bk


DUST = 1.0                      # dollars: a price holding less than this is not a price anyone can bet (Dec 27)


def fold(levels, min_d=DUST):
    """[(price, $1 contracts)] best first -> the same book with every price that holds under min_d dollars folded into the next
    one (its contracts counted at that dearer price: the safe side). Polymarket's best offer is often a cent or two left from
    a part fill, with the real money several cents away; priced at the top, such a row showed an edge nobody could bet.
    Dust with nothing behind it stays as it is."""
    out, carry = [], 0.0
    for i, (p, n) in enumerate(levels):
        n += carry
        if p * n < min_d and i < len(levels) - 1:
            carry = n
            continue
        out.append((p, round(n, 4)))
        carry = 0.0
    return out


def price(src, bk, depth=None):
    """depth = {row key: [(price, $1 contracts)]} for take rows whose book was read: published all-in as lv [[cost, dollars]],
    with dust folded away (fold), so the first level is the price and the size a taker really gets (Polymarket's bulk read
    carries no size). t0 = the raw top's cost where folding moved the price (the site matches books on it). A book whose top
    no longer matches the price just read is stale and left out; levels dearer than the fair are not sent."""
    out = {}
    for r in src.get("rows") or []:
        v = r["v"]
        if not bk.ok.get(v):
            continue
        t = bk.take(v, {k: r[k] for k in ("kt", "nid", "lid", "pm") if r.get(k)}, {"nid": r.get("onid")}, r.get("eid"))
        if t is None:              # this market wasn't in what we read: say nothing about it
            continue
        p, dollars = t
        lv = (depth or {}).get(r["k"]) if r.get("t") or r.get("d") else None
        if lv and (p is None or abs(lv[0][0] - p) > (0.0101 if v == "polymarket_us" else 0.0006)):
            lv = None
        top = lv[0][0] if lv else None
        if lv:
            lv = fold(lv)
            p, dollars = lv[0][0], lv[0][0] * lv[0][1]
        if p is None:
            out[r["k"]] = 0
            continue
        fee, fair = C.book(v).get("fee"), r.get("f")
        pe = build._price_entry(1 / p, fee, fair)
        out[r["k"]] = {"c": pe["cost"], "am": pe.get("allInAm", pe["am"]), **({"av": int(dollars)} if dollars is not None else {}),
                       **({"e": pe["edge"], "ev": pe["ev"]} if "edge" in pe else {})}
        if lv:
            rows = [[build._price_entry(1 / lp, fee, None)["cost"], round(lp * lq, 2)] for lp, lq in lv]
            out[r["k"]]["lv"] = [x for i, x in enumerate(rows) if i == 0 or fair is None or x[0] <= fair + 1e-9][:LV_MAX]
            if abs(top - p) > 1e-9:
                out[r["k"]]["t0"] = build._price_entry(1 / top, fee, None)["cost"]
    return out


# ---- phone alerts for new takes (Dec 27). Pure: the watcher posts what this returns and keeps the state.
TAKE_EDGE, TAKE_SIZE = 0.05, 10.0       # the bar: points over the fair, and dollars on offer while the price is still that far under it
TAKE_A_PASS, TAKE_DAY_MAX, TAKE_AGAIN_H = 3, 40, 12
TAKE_AHEAD_H = 3                        # only games starting this soon (Dec 27, Vince: big edges from the night before are gone by game time)


def _odds3(p):
    am, dec = M.american_from_prob(p), 1 / p
    return f"{'+' if am > 0 else ''}{am} · {100 * p:.1f}% · {dec:.2f}x"


def take_alerts(rows, q, state, now, min_edge=TAKE_EDGE, min_size=TAKE_SIZE, mute=False, ahead_h=TAKE_AHEAD_H):
    """rows = the fast source's take rows, q = the pass's prices, state = {d Pacific day, n sent today, s {key hash: when}},
    now = epoch seconds. Returns ([{k, title, body, link, stake, edge}], new state). A take alerts once (again after
    TAKE_AGAIN_H) when min_size+ dollars sit min_edge+ under the fair and its game starts 5+ minutes from now and inside
    ahead_h hours (0 = any start). The edge it reports is at the blended price of those dollars, not the top of the book.
    Unread size never alerts. An empty state (the first look) or mute (quiet hours) only marks what is there."""
    first = not state or mute                          # never run before, or told to stay quiet: mark, send nothing
    day = datetime.fromtimestamp(now - 8 * 3600, timezone.utc).strftime("%Y-%m-%d")
    st = {"d": day, "n": (state or {}).get("n", 0) if (state or {}).get("d") == day else 0,
          "s": {h: t for h, t in ((state or {}).get("s") or {}).items() if now - t < TAKE_AGAIN_H * 3600}}
    soon = datetime.fromtimestamp(now + 300, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    late = datetime.fromtimestamp(now + ahead_h * 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ahead_h else "9"
    cands = []
    for r in rows or []:
        x = (q or {}).get(r.get("k"))
        f = r.get("f")
        if not r.get("t") or not isinstance(x, dict) or not f or (r.get("cm") or "9") <= soon or (ahead_h and (r.get("cm") or "9") > late):
            continue
        lv = x.get("lv") or ([[x["c"], x["av"]]] if x.get("av") else [])
        ok = [l for l in lv if f - l[0] >= min_edge - 1e-9]
        stake = round(sum(l[1] for l in ok), 2)
        if stake < min_size:
            continue
        avg = stake / sum(l[1] / l[0] for l in ok)           # dollars over contracts: the price those dollars get
        cands.append((f - avg, r, x, ok, stake))
    out = []
    for edge, r, x, ok, stake in sorted(cands, key=lambda c: -c[0]):
        h = rt_hash(r["k"])
        if h in st["s"]:
            continue
        if first:
            st["s"][h] = now                           # the first look marks what is already there and sends nothing
            continue
        if len(out) >= TAKE_A_PASS or st["n"] >= TAKE_DAY_MAX:
            continue                                   # past this pass's or the day's cap: left for a later pass
        st["s"][h] = now
        name = C.book(r["v"]).get("name") or r["v"]
        lab = r.get("lb") or r["k"]
        avg = r["f"] - edge
        body = (f"{lab} at {name}: {_odds3(avg)}, fair {100 * r['f']:.1f}%. "
                f"${stake:,.0f} sits {100 * min_edge:.0f}+ pts under the fair" + (f" over {len(ok)} prices (best {_odds3(ok[0][0])})" if len(ok) > 1 else "") + ". "
                + (f"{r['mu']}" if r.get("mu") else "") + (f", {_pt_time(r['cm'])}." if r.get("cm") else ".")
                + (f" {'Off by rule' if r.get('pol') else 'Has lost to its fair'}: {r['mt']}." if r.get("mt") else ""))
        ref = {"book": r["v"], **{a: r[a] for a in ("kt", "nid", "lid", "vl") if r.get(a)}}
        link = C.open_link(ref, stake, phone=True)
        out.append({"k": r["k"], "title": f"TAKE +{100 * edge:.1f} pts: {lab} ({name})", "body": body, "link": link, "name": name,
                    "button": f"{name} slip" if C.slip_link(ref, stake, phone=True) else f"Open {name}",
                    "stake": stake, "edge": edge})
        st["n"] += 1
    return out, st


def rt_hash(k):
    import hashlib
    return hashlib.sha1(k.encode()).hexdigest()[:12]


def _pt_time(iso_s):
    from zoneinfo import ZoneInfo
    try:
        t = datetime.fromisoformat(iso_s.replace("Z", "+00:00")).astimezone(ZoneInfo("America/Los_Angeles"))
        return t.strftime("%a %-I:%M %p PT")
    except Exception:
        return ""


def public(q):
    """the prices the site lays over its edges and arbs: the minute scan's watch rows ("w|...") stay out of that download"""
    return {k: v for k, v in q.items() if not k.startswith("w|")}


def unz(s):
    if not s:
        return None
    return json.loads(zlib.decompress(base64.b64decode(s[2:])) if s.startswith("z:") else s)


def tally(by, why=None):
    """"kalshi 5/5, novig 0/144 (451 on markets)": priced / asked a venue, with the reason beside one that read nothing"""
    return ", ".join(f"{v} {a}/{b}" + (f" ({why[v]})" if not a and (why or {}).get(v) else "") for v, (a, b) in by.items() if b)


class Loop:
    """state between passes: the cached source, venues cooling off, what was last sent"""

    def __init__(self, data_dir, log=print, who="watch"):
        self.data_dir, self.log, self.who = data_dir, log, who
        self.src, self.src_at, self.cool = None, None, {}
        self.arbs, self.last_q, self.last_q_at = [], None, 0
        self.dcache, self.dseen, self.depth_s = {}, {}, (20 if who == "watch" else 8)     # books read for take rows: {key: (when, levels)}
        self.bv = {}                    # Bovada game pages read for the minute scan (arbscan.own_pages state)

    def _ref(self, path):
        import rt
        return rt.ref(path, self.data_dir)

    def other_writer(self, within_s=50):
        """another fast writer (the always-on box) published in the last within_s seconds"""
        try:
            v = self._ref("pre/fastAt").get() or ""
            who, at = v.split("|", 1)
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(at.replace("Z", "+00:00"))).total_seconds()
            return who != self.who and age < within_s
        except Exception:
            return False

    def _stale(self, path, max_s):
        """nobody ELSE refreshed this piece in the last max_s seconds. Our own stamp counts as stale: we are its keeper, so we
        write it again this pass (Dec 27: the watcher read its own 60 s old stamp as fresh and scanned every other minute)"""
        try:
            who, at = (self._ref(path).get() or "|").split("|", 1)
            return who == self.who or (datetime.now(timezone.utc) - datetime.fromisoformat(at.replace("Z", "+00:00"))).total_seconds() > max_s
        except Exception:
            return True

    def scan_stale(self, max_s=90):
        """the minute scan's piece (pre/arbfast) is ours to keep"""
        return self._stale("pre/arbfastAt", max_s)

    def takes_stale(self, max_s=90):
        """the takes' books (pre/takes) are ours to keep: the main writer is not publishing them"""
        return self._stale("pre/takesAt", max_s)

    def load_src(self):
        """the rows the last full run published (re-read only when its stamp changed); False when there are none"""
        at = self._ref("pre/fastsrcAt").get()
        if not at:
            return False
        if at != self.src_at or self.src is None:
            self.src, self.src_at = unz(self._ref("pre/fastsrc").get()) or {"rows": []}, at
        return bool(self.src.get("rows"))

    def prices(self, max_s=150):
        """the newest prices for the alert step: this loop's own last pass, else what the other writer published (pre/fast)"""
        if self.last_q is not None and time.time() - self.last_q_at < max_s:
            return self.last_q
        try:
            got = unz(self._ref("pre/fast").get()) or {}
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(got["at"].replace("Z", "+00:00"))).total_seconds()
            return got.get("q") if age < max_s else None
        except Exception:
            return None

    def step(self, scan_only=False):
        """one pass; returns (sides priced, sides gone, seconds, "venue read/asked, ...") or None when there was nothing to do.
        scan_only: read just the minute scan's watched rows and write just its piece (another writer keeps pre/fast)"""
        import novig
        import rt
        t0 = time.time()
        if not self.load_src():
            return None
        if novig.STATE.get("stop") and "novig" not in self.cool:
            self.cool["novig"] = time.time() + COOL_S
        for v in [v for v, until in self.cool.items() if time.time() >= until]:
            del self.cool[v]
            if v == "novig":
                novig.STATE.update(stop=False, errors=0)
        now = datetime.now(timezone.utc)
        # scan only: the watched rows and the takes (another writer keeps pre/fast, e.g. the box on code from before either existed)
        src = self.src if not scan_only else {**self.src, "rows": [r for r in self.src["rows"] if r.get("w") or r.get("t") or r.get("d")]}
        src = src if not scan_only else {**src, "eids": sorted({r["eid"] for r in src["rows"] if r.get("eid")})}
        if not src["rows"]:
            return None
        bk = books(src, now, skip=tuple(self.cool), log=self.log)
        if getattr(bk, "_pm_stop", False):            # the Polymarket gateway said slow down
            self.cool["polymarket_us"] = time.time() + COOL_S
        take, n_dp = [r for r in src["rows"] if r.get("t")], 0
        legs = [r for r in src["rows"] if r.get("d")]            # Polymarket arb legs: their books are read after the takes'
        if take or legs:                        # the book behind each take (Live takes): never-read and oldest-read first, biggest edge first
            soon = (now + timedelta(hours=TAKE_AHEAD_H)).strftime("%Y-%m-%dT%H:%M:%SZ")
            # a game starting soon counts as read two minutes earlier than it was: its books go first when a venue's calls run short
            order = sorted(take, key=lambda r: (self.dseen.get(r["k"], 0) - (120 if (r.get("cm") or "9") <= soon else 0), -(r.get("t") or 0)))
            try:
                got = bk.load_depth(order + legs, budget=self.depth_s, skip=tuple(self.cool))
            except Exception as e:
                got = {}
                self.log(f"fast books: depth not read ({type(e).__name__}: {str(e)[:80]})")
            tn = time.time()
            for k in getattr(bk, "depth_tried", ()):
                self.dseen[k] = tn
            for k, lv in got.items():
                self.dcache[k] = (tn, lv)
            live = {r["k"] for r in take + legs}
            self.dcache = {k: x for k, x in self.dcache.items() if k in live and (k in got or tn - x[0] < DEPTH_KEEP_S)}
            self.dseen = {k: x for k, x in self.dseen.items() if k in live}
            n_dp = len(got)
            if getattr(bk, "_pm_stop", False):
                self.cool["polymarket_us"] = time.time() + COOL_S
        q = price(src, bk, depth={k: x[1] for k, x in self.dcache.items()})
        tq = {r["k"]: q[r["k"]] for r in take + legs if r["k"] in q}   # the takes' (and Polymarket arb legs') own prices, with their books
        self.last_q, self.last_q_at = (tq if scan_only else q), time.time()
        iso = now.isoformat().replace("+00:00", "Z")
        import arbscan
        own, n_bv = {}, 0
        try:                            # Bovada's own page for the watched games (Dec 23): its price this minute, not the last pull's
            own, n_bv = arbscan.own_pages(src, q, self.bv, time.time())
        except Exception as e:
            self.log(f"fast books: Bovada pages not read ({type(e).__name__})")
        self.arbs = arbscan.candidates(src, q, now.strftime("%Y-%m-%dT%H:%M:%SZ"), own=own)[:30]      # watched rows that cross now (minute scan)
        # its own small piece: the watcher reads it every minute to re-check and alert (arbscan.run_watch)
        scan = {"arbfast": rt.z({"at": iso, "by": self.who, "n": len([1 for r in src["rows"] if r.get("w")]), "arbs": self.arbs}),
                "arbfastAt": f"{self.who}|{iso}"}
        # written every pass: the time moves, and the site shows how fresh the read is
        if scan_only and (take or legs):          # the takes as their own piece: the site lays it over the other writer's prices
            scan.update({"takes": rt.z({"at": iso, "by": self.who, "q": tq}), "takesAt": f"{self.who}|{iso}"})
        self._ref("pre").update(scan if scan_only else {
            "fast": rt.z({"at": iso, "src": self.src_at, "by": self.who, "ok": [v for v in VENUES if bk.ok.get(v)], "q": public(q)}), **scan,
            "fastAt": f"{self.who}|{iso}"})
        rows = src["rows"]
        by = {v: [len([1 for r in rows if r["v"] == v and r["k"] in q]), len([1 for r in rows if r["v"] == v])] for v in VENUES}
        why = {}
        if by.get("novig", [0, 0])[1] and not by["novig"][0] and (novig.STATE.get("last") or novig.STATE.get("stop")):
            why["novig"] = novig.why()
        detail = tally(by, why)
        if take:
            detail += f"; {len([1 for r in take if isinstance(q.get(r['k']), dict) and q[r['k']].get('lv')])} of {len(take)} takes with their book ({n_dp} read this pass)"
            detail += "; " + real_size(take, q)
        if legs:
            detail += f"; {len([1 for r in legs if isinstance(q.get(r['k']), dict) and q[r['k']].get('av') is not None])} of {len(legs)} Polymarket arb legs sized"
        nw = len([1 for r in rows if r.get("w")])
        if nw:
            detail += f"; minute scan {nw} watched, {len(self.arbs)} crossing" + (" (scan only)" if scan_only else "")
            if n_bv or own:
                detail += f"; Bovada {n_bv} page(s) read, {len(own)} sides at its own price"
        return len([1 for x in q.values() if x]), len([1 for x in q.values() if not x]), round(time.time() - t0, 1), detail


def real_size(take, q, bar=TAKE_EDGE, size=TAKE_SIZE):
    """counts for the log: of the takes whose book was read, how many hold size+ dollars bar+ points under the fair, how many
    had their top price folded away as dust, by venue (v: real / dust-topped / read)"""
    by = {}
    for r in take:
        x = q.get(r["k"])
        if not isinstance(x, dict) or not x.get("lv") or not r.get("f"):
            continue
        b = by.setdefault(r["v"], [0, 0, 0])
        b[2] += 1
        b[1] += 1 if x.get("t0") else 0
        b[0] += 1 if sum(l[1] for l in x["lv"] if r["f"] - l[0] >= bar - 1e-9) >= size else 0
    return f"${size:.0f}+ at {100 * bar:.0f}+ pts: " + (", ".join(f"{v} {a} (dust on top {d}) of {n}" for v, (a, d, n) in sorted(by.items())) or "none read")


def publish_source(edges, opps, data_dir, now_iso, log=print, watch=None):
    """the full run's part: what the fast passes should re-read (written only when it changed)"""
    import rt
    try:
        import alerts
        bv_off = (alerts._cfg(data_dir) or {}).get("bovadaDirect") is False
    except Exception:
        bv_off = False
    src = source(edges, opps, now_iso, watch=watch, bv_off=bv_off)
    fn = os.path.join(data_dir, "latest", "fastsrc_state.json")
    h = rt._h(json.dumps(src, sort_keys=True))
    try:
        old = json.load(open(fn)).get("h")
    except Exception:
        old = None
    if h != old:
        rt.ref("pre", data_dir).update({"fastsrc": rt.z(src), "fastsrcAt": now_iso})
        json.dump({"h": h, "at": now_iso, "rows": len(src["rows"])}, open(fn, "w"))
    return len(src["rows"])
