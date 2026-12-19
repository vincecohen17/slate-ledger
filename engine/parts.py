"""Record files that only grow, kept under GitHub's 100 MB a file limit (Dec 19 audit).

One file past the limit makes GitHub refuse the whole snapshot push, grading included (it happened Nov 24 with the maker
log; on Dec 19 the NBA model record was at 90 MB and growing 4-5 MB a game day). Before a run appends, each record past
MAX_MB is renamed to the next numbered part: basketball_nba.jsonl -> basketball_nba.p1.jsonl, and the writers start a new
basketball_nba.jsonl. Parts are never rolled again. Readers glob *.jsonl and take the sport as the name before the first
dot, so a part reads as the same sport."""
import glob
import json
import os
import re

MAX_MB = 60
WHERE = (("track", "graded"), ("track", "edgecard"), ("track", "methods"), ("track", "market", "graded"))
_PART = re.compile(r"\.p(\d+)\.jsonl$")


def roll(data_dir, max_mb=MAX_MB, log=None):
    """files renamed to a part"""
    n = 0
    for where in WHERE:
        for fn in glob.glob(os.path.join(data_dir, *where, "*.jsonl")):
            if _PART.search(fn) or os.path.getsize(fn) <= max_mb * 2 ** 20:
                continue
            stem = fn[: -len(".jsonl")]
            used = [int(_PART.search(p).group(1)) for p in glob.glob(glob.escape(stem) + ".p*.jsonl") if _PART.search(p)]
            os.rename(fn, f"{stem}.p{max(used, default=0) + 1}.jsonl")
            n += 1
    if n and log:
        log(f"parts: {n} record files past {max_mb} MB started a new part")
    return n


# ---------- the saved board and props files (latest/board.json, latest/props.json) ----------
# Dec 18's background refresh keeps every game's alternates loaded: props.json reached 86 MB that day, and an NBA slate
# on top of a Sunday NFL board passes 100. These files are the pick runs' copy (the site reads the Realtime Database).

SLIM_MB, CAP_MB = 70, 90
_Q_DROP = ("name", "kind", "venue", "wx", "stale")        # on every quote; config.BOOKS / quote weight say the same


def fit_docs(docs, rows_key, slim_mb=SLIM_MB, cap_mb=CAP_MB, log=None, label=""):
    """the docs as a JSON list string small enough for GitHub. Under slim_mb nothing changes. Over it each quote loses its
    repeated labels (a stale quote keeps its flag) and headshots go; still over cap_mb, the games that start last lose
    their alternate rows, then all but the main numbers' best prices, until the rest fits. The caller's docs are not touched."""
    ser = lambda d: json.dumps(d, separators=(",", ":"))
    mb = 2 ** 20
    txt = [ser(d) for d in docs]
    size = sum(len(t) + 1 for t in txt)
    if size <= slim_mb * mb:
        return "[" + ",".join(txt) + "]"
    was = size

    def slim(r):
        r = {k: v for k, v in r.items() if k != "headshot"}
        if r.get("quotes"):
            r["quotes"] = [{k: v for k, v in q.items() if k not in _Q_DROP or (k == "stale" and v)} for q in r["quotes"]]
        return r
    docs = [dict(d, **{rows_key: [slim(r) for r in d.get(rows_key) or []]}) for d in docs]
    txt = [ser(d) for d in docs]
    size = sum(len(t) + 1 for t in txt)
    cut = 0
    last_first = sorted(range(len(docs)), key=lambda i: str(docs[i].get("commence") or ""), reverse=True)
    for keep in (lambda rs: [r for r in rs if r.get("isMain")],
                 lambda rs: [{k: v for k, v in r.items() if k != "quotes"} for r in rs if r.get("isMain")]):
        for i in last_first:
            if size <= cap_mb * mb:
                break
            docs[i] = dict(docs[i], **{rows_key: keep(docs[i][rows_key])}, trimmed=True)
            t = ser(docs[i])
            size += len(t) - len(txt[i])
            txt[i] = t
            cut += 1
    if log:
        log(f"parts: {label} saved at {size / mb:.0f} MB (was {was / mb:.0f}), {cut} far docs without alternates")
    return "[" + ",".join(txt) + "]"
