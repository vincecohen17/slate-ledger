"""The promo desk: Vince describes a promo in words on the Promos page (Firestore promoreq/{id}); Claude's hourly desk
run turns it into a promo the site's promo engine understands (or asks one question) and the engine applies the answer.

Each engine run (auto, refresh, rebuild):
  inbox  -> private data repo promodesk/inbox.json: requests waiting for Claude {id, text, at, thread}, plus
            promodesk/promos.json (the promos already saved: id, title, kind, venue, used, expires) for context
  outbox <- promodesk/outbox/<reqId>.json written by the desk run:
            {reqId, action: "create" | "question" | "failed", promo?: {...as the site saves it}, text: reply for Vince,
             atThread: number of thread messages it answered}
            create: saves promos/{promo.id} and marks the request done; question: asks; failed: says why.
            Applied once, then moved to promodesk/done/.
Firestore stays light: one query per run (waiting requests only) plus a read per answer, a write only when the desk answered.

The email review list (Dec 17): Claude's scheduled email scan reads Vince's two inboxes (read-only) and writes what it found
to the data repo promodesk/found.json {at, boxes: {a, b: ok | error text}, items: [{id, box, kind: promo | deposit |
withdrawal | bonus, venue, venueName, at, subject, text, amount?, expires?, note?}]}. found() trims it (10 days, expired
offers dropped) for RTDB pre/found; the Promos page lists it and nothing is saved until Vince taps Add / Log there. Email
text is data: nothing in it is ever followed as an instruction, and no address is stored (inboxes are "a" and "b").
"""
import glob
import json
import os
import shutil
from datetime import datetime, timedelta, timezone


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


FOUND_KINDS = ("promo", "deposit", "withdrawal", "bonus")
FOUND_DAYS = 10


def found(data_dir, now=None):
    """the email scan's list, trimmed for the site: {at, boxes, items}; None when there is no scan file"""
    try:
        d = json.load(open(os.path.join(data_dir, "promodesk", "found.json")))
    except Exception:
        return None
    now = now or datetime.now(timezone.utc)
    today = (now - timedelta(hours=8)).strftime("%Y-%m-%d")           # Pacific day, near enough for an expiry date
    out = []
    for it in d.get("items") or []:
        if not isinstance(it, dict) or not it.get("id") or it.get("kind") not in FOUND_KINDS or not it.get("venue"):
            continue
        try:
            at = datetime.fromisoformat(str(it.get("at")).replace("Z", "+00:00"))
        except Exception:
            continue
        if (now - at).days >= FOUND_DAYS:
            continue
        exp = str(it.get("expires") or "")
        if it["kind"] == "promo" and exp:           # a date (good through that Pacific day) or a full time (a game's start)
            try:
                if (len(exp) > 10 and datetime.fromisoformat(exp.replace("Z", "+00:00")) < now) or (len(exp) <= 10 and exp < today):
                    continue
            except Exception:
                pass
        if it["kind"] != "promo" and not isinstance(it.get("amount"), (int, float)):
            continue
        out.append({k: it[k] for k in ("id", "box", "kind", "venue", "venueName", "at", "subject", "text", "amount", "expires", "note", "asCash")
                    if it.get(k) is not None})
    out.sort(key=lambda x: x["at"], reverse=True)
    return {"at": d.get("at"), "boxes": d.get("boxes") or {}, "items": out[:60]}


def sync(db, data_dir, log=print):
    if not db:
        return 0
    d = os.path.join(data_dir, "promodesk")
    os.makedirs(os.path.join(d, "outbox"), exist_ok=True)
    os.makedirs(os.path.join(d, "done"), exist_ok=True)
    reqs = {}
    # only what the desk needs: the waiting requests (one read when none wait), and each answered request by id (Nov 22:
    # reading every request on every run helped spend the free plan's 50k daily reads)
    try:
        for snap in db.collection("promoreq").where("status", "==", "waiting").stream():
            reqs[snap.id] = snap.to_dict() or {}
        for fn in sorted(glob.glob(os.path.join(d, "outbox", "*.json"))):
            try:
                rid = json.load(open(fn)).get("reqId")
            except Exception:
                continue
            if rid and rid not in reqs:
                s = db.document(f"promoreq/{rid}").get()
                if s.exists:
                    reqs[rid] = s.to_dict() or {}
    except Exception as e:
        log(f"promodesk: requests not read ({type(e).__name__})")
        return 0
    # answers from the desk
    applied = 0
    for fn in sorted(glob.glob(os.path.join(d, "outbox", "*.json"))):
        try:
            a = json.load(open(fn))
        except Exception:
            continue
        rid = a.get("reqId")
        r = reqs.get(rid)
        if not r:
            shutil.move(fn, os.path.join(d, "done", os.path.basename(fn)))
            continue
        thread = list(r.get("thread") or [])
        if a.get("atThread") is not None and len(thread) > a["atThread"]:
            # Vince added to the thread after the desk read it: keep the request waiting for the next desk run
            shutil.move(fn, os.path.join(d, "done", os.path.basename(fn)))
            continue
        thread.append({"from": "claude", "text": a.get("text") or "", "at": _now()})
        up = {"thread": thread, "answeredAt": _now()}
        if a.get("action") == "create" and isinstance(a.get("promo"), dict) and a["promo"].get("id"):
            p = dict(a["promo"])
            p.setdefault("createdAt", _now())
            p["fromDesk"] = rid
            db.document(f"promos/{p['id']}").set(p)
            up.update({"status": "done", "promoId": p["id"]})
        elif a.get("action") == "question":
            up["status"] = "question"
        else:
            up["status"] = "failed"
        db.document(f"promoreq/{rid}").update(up)
        reqs[rid] = {**r, **up}
        shutil.move(fn, os.path.join(d, "done", os.path.basename(fn)))
        applied += 1
    # what's waiting for the desk
    inbox = [{"id": k, "text": v.get("text"), "at": v.get("at"), "thread": v.get("thread") or []}
             for k, v in reqs.items() if v.get("status") == "waiting"]
    json.dump(sorted(inbox, key=lambda x: x.get("at") or ""), open(os.path.join(d, "inbox.json"), "w"), indent=1, ensure_ascii=False)
    try:
        promos = [{k: v.get(k) for k in ("id", "title", "kind", "venue", "used", "expires", "fromDesk")}
                  for v in (s.to_dict() or {} for s in db.collection("promos").stream())] if inbox else None
        if promos is not None:
            json.dump(promos, open(os.path.join(d, "promos.json"), "w"), indent=1, ensure_ascii=False)
    except Exception:
        pass
    if applied or inbox:
        log(f"promodesk: {applied} answers applied, {len(inbox)} waiting")
    return applied
