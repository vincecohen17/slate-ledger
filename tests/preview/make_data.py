"""Build the preview's rt.json / fs.json from a local copy of the data repo's files (private: keep the output out of git).
    python tests/preview/make_data.py <src dir> <out dir> [--empty]
<src dir> holds latest/{board,props,edges,opps,matchups,pickslive,market}.json, latest/audit/{bets,promos,wallet,settings}.json,
stats/*.json and picks/<date>.json, whichever exist."""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine"))
import rt  # noqa: E402

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)


def load(*p, default=None):
    try:
        return json.load(open(os.path.join(src, *p)))
    except Exception:
        return default


def rows(x, *keys):
    if isinstance(x, list):
        return x
    for k in keys:
        if isinstance((x or {}).get(k), list):
            return x[k]
    return []


def nest(flat):
    tree = {}
    for path, v in flat.items():
        node, parts = tree, path.split("/")
        for k in parts[:-1]:
            node = node.setdefault(k, {})
        node[parts[-1]] = v
    return tree


if "--empty" in sys.argv:
    json.dump({"pre": {"status": json.dumps({"updated": "2026-01-01T00:00:00Z"})}}, open(os.path.join(out, "rt.json"), "w"))
    json.dump({}, open(os.path.join(out, "fs.json"), "w"))
    sys.exit(0)

board = load("latest", "board.json", default={})
games = rows(board, "games")
props = rows(load("latest", "props.json", default=[]), "props", "docs")
edges = rows(load("latest", "edges.json", default=[]), "edges", "items")
status = (board.get("status") if isinstance(board, dict) else None) or {"updated": (board.get("updated") if isinstance(board, dict) else None), "plan": "5m"}
rep = {}
for name in ("methods", "playbook", "edgecard", "marketcard", "opps_report", "changes"):
    d = load("stats", name + ".json")
    if d is not None:
        rep[{"opps_report": "oppreport"}.get(name, name)] = d
mups = load("latest", "matchups.json")
flat = rt.pre_pieces(games, props, edges, status, mups if isinstance(mups, dict) else None, rep or None, None)
for key, fn in (("opps", "opps.json"), ("pickslive", "pickslive.json"), ("mkt", "market.json")):
    d = load("latest", fn)
    if d is not None:
        flat[key] = rt.z({"items": rows(d, "opps", "items")} if key == "opps" else d)
json.dump({"pre": nest(flat)}, open(os.path.join(out, "rt.json"), "w"))

fs = {}
for col in ("bets", "promos", "wallet"):
    d = load("latest", "audit", col + ".json", default=[])
    items = rows(d, col, "items") or (list(d.values()) if isinstance(d, dict) else [])
    fs[col] = {str(x.get("id") or i): x for i, x in enumerate(items) if isinstance(x, dict)}
st = load("latest", "audit", "settings.json")
if isinstance(st, dict):
    fs["settings"] = {"owner": st.get("owner") or st}
picks = {}
for fn in sorted(glob.glob(os.path.join(src, "picks", "*.json")))[-4:]:
    for p in json.load(open(fn)):
        picks[p["id"]] = {"payload": json.dumps(p)}
fs["picks"] = picks
json.dump(fs, open(os.path.join(out, "fs.json"), "w"))
print(f"preview data: {len(games)} games, {len(props)} prop docs, {len(edges)} edges, {len(fs['bets'])} bets, {len(fs['wallet'])} wallet, {len(picks)} picks")
