"""Balances from the apps' own APIs -> automatic wallet check-ins (Dec 17, Vince: "balances should be auto synced").

Read-only: every call here is a signed GET (ProphetX: its login POST, then GETs). Nothing places, changes or cancels an
order or moves money. Keys: the same GitHub secrets the shadow and direct-book reads use.

  Kalshi       GET /portfolio/balance          balance_dollars (cash; open positions are apart)
  Polymarket   GET /v1/account/balances        currentBalance (cash to trade with, a deposit still "available soon" and
                                               bonus included: Vince logs its bonus as cash)
  Novig        GET /v3/account/balance         balance (the cash wallet, a decimal string)
  ProphetX     GET /mm/get_balance             data.balance (cash; matched_wager_balance is what sits in open bets)

Each balance becomes a wallet check-in the site's wallet replays from (site/js/wallet.js): Firestore
wallet/auto-<venue>-<Pacific day> {venue, type "balance", cash, bonus null, auto true, at}. One entry an app a day, rewritten
when the cash changed, the day turned, or the last write is REFRESH_MIN old (a bet that settles in the app a few minutes
before the ledger grades it would otherwise leave the wallet off until the next change). bonus null = cash only: the site
leaves the bonus balance as replayed. State latest/acctsync_state.json; balances are read at most every READ_MIN.

Novig also lists its own deposits and withdrawals (GET /v3/account/transactions, kinds DEPOSIT / WITHDRAWAL), so those log
themselves: wallet/nv-<transactionId>, from the first run on (earlier ones were logged by hand), skipped when an entry
logged by hand already has that kind and amount within 36 hours. The other apps' deposits come from the email review list.
Logs print counts only.
"""
import json
import os
import urllib.parse
from datetime import datetime, timedelta, timezone

READ_MIN = 10
REFRESH_MIN = 60
VENUES = ("kalshi", "polymarket_us", "novig", "prophetx")
H36 = 36 * 3600


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pt_day(dt):
    try:
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
    except Exception:
        return (dt - timedelta(hours=8)).strftime("%Y-%m-%d")


def _num(x):
    try:
        v = float(x)
        return v if v == v and abs(v) < 1e9 else None
    except (TypeError, ValueError):
        return None


# ---- the four reads (each returns cash in dollars, or None) ---------------------------------------------------------

def kalshi_cash():
    import acctprobe as A
    kid, pem = os.environ.get("KALSHI_KEY_ID"), os.environ.get("KALSHI_PRIVATE_KEY")
    if not (kid and pem):
        return None
    for h in A.KALSHI_HOSTS:
        st, body = A._fetch(h + A.KALSHI_ROOT + "/portfolio/balance", A.kalshi_headers(kid.strip(), pem, "/portfolio/balance"))
        if st == 200 and isinstance(body, dict):
            v = _num(body.get("balance_dollars"))
            return v if v is not None else (_num(body.get("balance")) or 0) / 100 if body.get("balance") is not None else None
    return None


def polymarket_cash():
    import acctprobe as A
    kid, sec = os.environ.get("POLYMARKET_KEY_ID"), os.environ.get("POLYMARKET_SECRET_KEY")
    if not (kid and sec):
        return None
    path = "/v1/account/balances"
    st, body = A._fetch(A.POLY_HOST + path, A.poly_headers(kid.strip(), sec, path))
    if st != 200 or not isinstance(body, dict):
        return None
    for b in body.get("balances") or []:
        if (b.get("currency") or "USD") == "USD":
            return _num(b.get("currentBalance"))
    return None


def novig_cash():
    import novig
    if not novig.have_key():
        return None
    d = novig._get("/v3/account/balance", None, 8)
    if isinstance(d, dict) and d.get("_error"):
        NOTE["novig"] = str(d["_error"])          # the status code only, for the log
    return _num(d.get("balance")) if isinstance(d, dict) and not d.get("_error") else None


def prophetx_cash():
    import prophetx
    if prophetx.mode() != "trading":
        return None
    hdr, mm, _ = prophetx._auth()
    if not hdr:
        return None
    d = prophetx._req(mm + "/get_balance", headers=hdr)
    return _num((d.get("data") or {}).get("balance")) if isinstance(d, dict) and not d.get("_error") else None


NOTE = {}       # venue -> why its balance was not read this run
READS = {"kalshi": kalshi_cash, "polymarket_us": polymarket_cash, "novig": novig_cash, "prophetx": prophetx_cash}


def read_balances(log=print):
    out = {}
    for v, fn in READS.items():
        try:
            c = fn()
        except Exception as e:
            log(f"acct sync: {v} not read ({type(e).__name__})")
            c = None
        if c is not None:
            out[v] = round(c, 2)
        elif NOTE.get(v):
            log(f"acct sync: {v} not read ({NOTE.pop(v)})")
    return out


# ---- what to write ---------------------------------------------------------------------------------------------------

def checkin(venue, cash, now):
    day = _pt_day(now)
    return {"id": f"auto-{venue}-{day}", "venue": venue, "type": "balance", "cash": cash, "bonus": None, "auto": True, "at": _iso(now),
            "note": "from the app's own API"}


def plan(st, balances, now):
    """the check-ins to write: a balance that changed, a new Pacific day, or a last write REFRESH_MIN old"""
    out = []
    for v, cash in balances.items():
        p = (st.get("v") or {}).get(v)
        if p:
            try:
                age = (now - datetime.fromisoformat(p["at"].replace("Z", "+00:00"))).total_seconds() / 60
            except Exception:
                age = 1e9
            if abs(p.get("cash", 1e18) - cash) < 0.005 and p.get("day") == _pt_day(now) and age < REFRESH_MIN:
                continue
        out.append(checkin(v, cash, now))
    return out


def novig_rows(st, now):
    """Novig's own deposit and withdrawal rows since the last look (none on the first run: it only sets the mark)"""
    import novig
    if not novig.have_key():
        return []
    since = st.get("novigSince")
    if not since:
        st["novigSince"] = int(now.timestamp() * 1000)
        return []
    rows = []
    for kind in ("DEPOSIT", "WITHDRAWAL"):
        d = novig._get("/v3/account/transactions", {"kind": kind, "startsAfter": since, "limit": 100}, 8)
        if not isinstance(d, dict) or d.get("_error"):
            return []                # try again next time from the same mark
        rows += [r for r in d.get("items") or [] if r.get("kind") == kind]
    return rows


def novig_entries(rows, existing):
    """wallet entries for Novig's rows; one already logged by hand (same kind and amount within 36 h) is skipped.
    Returns (entries, matched ids)."""
    out, matched, used = [], [], set()
    for r in sorted(rows, key=lambda r: r.get("ts") or 0):
        amt, ts = _num(r.get("amount")), r.get("ts")
        if amt is None or not ts or not r.get("transactionId"):
            continue
        typ, amt = ("deposit" if r["kind"] == "DEPOSIT" else "withdrawal"), round(abs(amt), 2)
        at = datetime.fromtimestamp(ts / 1000, timezone.utc)
        hit = None
        for w in existing:
            if w.get("id") in used or w.get("auto") or w.get("type") != typ or abs((_num(w.get("amount")) or 0) - amt) >= 0.005:
                continue
            try:
                wt = datetime.fromisoformat(str(w.get("at")).replace("Z", "+00:00"))
            except Exception:
                continue
            if abs((wt - at).total_seconds()) <= H36:
                hit = w
                break
        if hit:
            used.add(hit.get("id"))
            matched.append(r["transactionId"])
            continue
        out.append({"id": f"nv-{r['transactionId']}", "venue": "novig", "type": typ, "amount": amt, "at": _iso(at), "auto": True,
                    "note": "from Novig's own records"})
    return out, matched


def run(db, data_dir, now=None, log=print):
    if not db:
        return None
    now = now or datetime.now(timezone.utc)
    fn = os.path.join(data_dir, "latest", "acctsync_state.json")
    try:
        st = json.load(open(fn))
    except Exception:
        st = {}
    try:
        last = datetime.fromisoformat(st.get("readAt", "").replace("Z", "+00:00"))
        if (now - last).total_seconds() < READ_MIN * 60:
            return None
    except Exception:
        pass
    st["readAt"] = _iso(now)
    balances = read_balances(log)
    todo = plan(st, balances, now)
    wrote = 0
    for e in todo:
        try:
            db.document(f"wallet/{e['id']}").set(e)
            st.setdefault("v", {})[e["venue"]] = {"cash": e["cash"], "at": e["at"], "day": _pt_day(now)}
            wrote += 1
        except Exception as ex:
            log(f"acct sync: {e['venue']} check-in not written ({type(ex).__name__})")
    n_new = n_match = 0
    try:
        rows = [r for r in novig_rows(st, now) if r.get("transactionId") not in set(st.get("novigDone") or [])]
        if rows:
            existing = [{**(s.to_dict() or {}), "id": s.id} for s in db.collection("wallet").where("venue", "==", "novig").stream()]
            entries, matched = novig_entries(rows, existing)
            for e in entries:
                db.document(f"wallet/{e['id']}").set(e)
            n_new, n_match = len(entries), len(matched)
            st["novigDone"] = (list(st.get("novigDone") or []) + [r["transactionId"] for r in rows])[-200:]
            st["novigSince"] = max([st.get("novigSince") or 0] + [int(r.get("ts") or 0) - 1 for r in rows])
    except Exception as ex:
        log(f"acct sync: Novig deposits not read ({type(ex).__name__})")
    os.makedirs(os.path.dirname(fn), exist_ok=True)
    json.dump(st, open(fn, "w"), indent=1)
    log(f"acct sync: {len(balances)} of {len(READS)} balances read, {wrote} check-ins written"
        + (f", Novig: {n_new} deposits / withdrawals logged, {n_match} already logged by hand" if n_new or n_match else ""))
    return {"read": len(balances), "wrote": wrote, "novig": n_new}
