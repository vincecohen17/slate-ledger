"""Region switch (Dec 28): the site's "where am I" setting reaches the engine through the data repo.

The site saves settings/owner.region ("CA" | "NV"). Each auto / refresh / rebuild run copies a change to the data repo's
config/region.json, which config.py reads when the next run starts (config.REGION): from then on only that region's books
are venues. A job already running (the watcher, up to 50 minutes) keeps the region it started with.
"""
import json
import os

import config as C


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def saved(data_dir):
    try:
        d = json.load(open(os.path.join(data_dir, "config", "region.json")))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def sync(db, data_dir, now, log=print):
    """copy the site's switch to config/region.json when it changed; returns the new region, or None when nothing was written"""
    if not db:
        return None
    want = str(((db.document("settings/owner").get(timeout=20).to_dict() or {}).get("region")) or "").upper()
    if want not in C.REGIONS:
        return None
    have = saved(data_dir)
    if str(have.get("region") or "CA").upper() == want and (have or want == "CA"):
        return None
    os.makedirs(os.path.join(data_dir, "config"), exist_ok=True)
    json.dump({"region": want, "at": _iso(now), "by": "site"}, open(os.path.join(data_dir, "config", "region.json"), "w"))
    log(f"region: {C.REGIONS[want]['name']} from the site's switch; the next run uses it")
    return want


def status(since, region):
    """what the site shows about the region the engine is running in"""
    venues = (C.REGIONS.get(region) or {}).get("venues")
    if not venues:
        return {"region": "CA"}
    return {"region": region, "regionName": C.REGIONS[region]["name"], "regionSince": since,
            "regionVenues": [C.BOOKS.get(k, {}).get("name") or k for k in venues]}


def stamp(st, data_dir, region=None):
    """put the running region on a status doc (and take a past region's fields off it)"""
    for k in ("regionName", "regionSince", "regionVenues"):
        st.pop(k, None)
    st.update(status(saved(data_dir).get("at"), C.REGION if region is None else region))
    return st


def note(region=None):
    """a line for phone alerts sent away from California: the feed's price for a state-licensed book is its national one"""
    r = C.REGION if region is None else region
    venues = (C.REGIONS.get(r) or {}).get("venues")
    if not venues:
        return ""
    names = " / ".join(C.BOOKS.get(k, {}).get("name") or k for k in venues)
    return f"{C.REGIONS[r]['name']} mode: this is {names}'s price in the feed, which can differ in the {C.REGIONS[r]['name']} app. Check it there first."
