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
from datetime import datetime, timezone

import build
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
            add(key(e), e)
    for o in opps or []:
        for i, l in enumerate(o.get("legs") or []):
            if o.get("key"):
                add(f"{o['key']}#{i}", l)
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


def price(src, bk):
    out = {}
    for r in src.get("rows") or []:
        v = r["v"]
        if not bk.ok.get(v):
            continue
        t = bk.take(v, {k: r[k] for k in ("kt", "nid", "lid", "pm") if r.get(k)}, {"nid": r.get("onid")}, r.get("eid"))
        if t is None:              # this market wasn't in what we read: say nothing about it
            continue
        p, dollars = t
        if p is None:
            out[r["k"]] = 0
            continue
        pe = build._price_entry(1 / p, C.book(v).get("fee"), r.get("f"))
        out[r["k"]] = {"c": pe["cost"], "am": pe.get("allInAm", pe["am"]), **({"av": int(dollars)} if dollars is not None else {}),
                       **({"e": pe["edge"], "ev": pe["ev"]} if "edge" in pe else {})}
    return out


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
        self.arbs = []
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

    def scan_stale(self, max_s=90):
        """nobody refreshed the minute scan's piece (pre/arbfast) in the last max_s seconds"""
        try:
            at = (self._ref("pre/arbfastAt").get() or "|").split("|", 1)[1]
            return (datetime.now(timezone.utc) - datetime.fromisoformat(at.replace("Z", "+00:00"))).total_seconds() > max_s
        except Exception:
            return True

    def step(self, scan_only=False):
        """one pass; returns (sides priced, sides gone, seconds, "venue read/asked, ...") or None when there was nothing to do.
        scan_only: read just the minute scan's watched rows and write just its piece (another writer keeps pre/fast)"""
        import novig
        import rt
        t0 = time.time()
        at = self._ref("pre/fastsrcAt").get()
        if not at:
            return None
        if at != self.src_at or self.src is None:
            self.src, self.src_at = unz(self._ref("pre/fastsrc").get()) or {"rows": []}, at
        if not self.src.get("rows"):
            return None
        if novig.STATE.get("stop") and "novig" not in self.cool:
            self.cool["novig"] = time.time() + COOL_S
        for v in [v for v, until in self.cool.items() if time.time() >= until]:
            del self.cool[v]
            if v == "novig":
                novig.STATE.update(stop=False, errors=0)
        now = datetime.now(timezone.utc)
        src = self.src if not scan_only else {**self.src, "rows": [r for r in self.src["rows"] if r.get("w")]}
        src = src if not scan_only else {**src, "eids": sorted({r["eid"] for r in src["rows"] if r.get("eid")})}
        if not src["rows"]:
            return None
        bk = books(src, now, skip=tuple(self.cool), log=self.log)
        if getattr(bk, "_pm_stop", False):            # the Polymarket gateway said slow down
            self.cool["polymarket_us"] = time.time() + COOL_S
        q = price(src, bk)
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
        self._ref("pre").update(scan if scan_only else {
            "fast": rt.z({"at": iso, "src": at, "by": self.who, "ok": [v for v in VENUES if bk.ok.get(v)], "q": public(q)}), **scan,
            "fastAt": f"{self.who}|{iso}"})
        rows = src["rows"]
        by = {v: [len([1 for r in rows if r["v"] == v and r["k"] in q]), len([1 for r in rows if r["v"] == v])] for v in VENUES}
        why = {}
        if by.get("novig", [0, 0])[1] and not by["novig"][0] and (novig.STATE.get("last") or novig.STATE.get("stop")):
            why["novig"] = novig.why()
        detail = tally(by, why)
        nw = len([1 for r in rows if r.get("w")])
        if nw:
            detail += f"; minute scan {nw} watched, {len(self.arbs)} crossing" + (" (scan only)" if scan_only else "")
            if n_bv or own:
                detail += f"; Bovada {n_bv} page(s) read, {len(own)} sides at its own price"
        return len([1 for x in q.values() if x]), len([1 for x in q.values() if not x]), round(time.time() - t0, 1), detail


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
