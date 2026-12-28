"""Discounted pick'em lines (Dec 17): the promo lines the apps cut for a game (PrizePicks' discounted projections, DK Pick6's
Stat Slices), which the feed carries as ordinary one-sided "goblin" rows with no price.

build.build_props marks them (dfs row disc): a one-sided line under the app's own standard line that sits in the app's main
market ("main": PrizePicks lists its ordinary goblins in the alternates), or a Pick6 yardage number off its x4.5 / x9.5 ladder
("ladder"). Each is priced from the player's sharp mean (the row's pOver: build.p_over at that number) against the break-even
of a standard two-pick entry (config.DFS_BREAKEVEN, 57.7% a pick). The feed does not say what the line pays: a true
discount pays the standard multiplier, a goblin pays less, so the site says to check the payout in the app. Pick6's Stat
Slices need 3+ picks and cap the entry at $20 (its promo terms, Dec 17).

find(prop_docs, now) -> rows for RTDB pre/disc and latest/discounts.json; the site's Today screen lists them.
"""
import config as C

MIN_EDGE = 0.02
APP_NOTE = {"pick6": "Stat Slice: 3+ picks, $20 max entry"}


def find(prop_docs, now_iso):
    out = []
    for doc in prop_docs.values() if isinstance(prop_docs, dict) else prop_docs:
        if (doc.get("commence") or "") <= now_iso:
            continue
        for l in doc.get("rows") or []:
            for d in l.get("dfs") or []:
                p = d.get("pOver")
                if not d.get("disc") or p is None or d.get("std") is None or not C.book(d["book"]).get("venue"):
                    continue
                edge = round(p - C.DFS_BREAKEVEN, 4)
                if edge < MIN_EDGE:
                    continue
                out.append({"gameId": doc["id"], "league": doc.get("league"), "commence": doc.get("commence"),
                            "matchup": f"{doc.get('away')} @ {doc.get('home')}", "market": doc["market"], "player": l["player"],
                            "book": d["book"], "bookName": d.get("name"), "point": l["point"], "std": d["std"], "side": "Over",
                            "p": p, "be": C.DFS_BREAKEVEN, "edge": edge, "how": d["disc"], "mean": l.get("mean"),
                            **({"note": APP_NOTE[d["book"]]} if d["book"] in APP_NOTE else {}),
                            **({"pp": d["pp"]["Over"]} if (d.get("pp") or {}).get("Over") else {})})
    out.sort(key=lambda x: -x["edge"])
    return out[:40]
