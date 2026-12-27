"""Model report card and self-tuning.

Every run snapshots our model's probability and the sharp fair for each line and prop of games that have not
started (the last snapshot before first pitch / puck drop / tip is the closing view). After games end, the
snapshots are graded against box scores. Per market (e.g. NBA player points, NHL totals) we then fit:
  * a calibration of the model:  P = sigmoid(a + b * logit(model))   (b < 1 = the model was too confident)
  * the blend weight w of model vs market that predicted best:  sigmoid(w * logit(model_cal) + (1 - w) * logit(fair))
The calibration is applied to every model probability on the board, so 'logic agrees' tightens as results come in,
and the report card on the Reports page shows how the model is doing against the closing market.

Files in the data repo:
  track/open/<gameId>.json      latest pre-game snapshot
  track/graded/<sport>.jsonl    one row per graded line: group, model p, fair p, result
  calib/params.json             fitted a, b, w per group (plus pooled fallbacks); "main" / "alt" (a, b) per group fit
                                on rows whose raw fair is within 0.4-0.6 / outside it (applied by the row's own fair)
"""
import glob
import gzip
import json
import math
import os
from datetime import datetime, timedelta, timezone

import stats as ST

MIN_GROUP, MIN_POOL = 150, 400
FIT_VERSION = 4          # bump to refit calib/params.json on the next run (2: main / alt strata, Nov 17; 3: near / far alt, Nov 26;
                         # 4: abstain rows left out, Dec 1)
ABSTAIN_SPORTS = ("americanfootball_nfl", "basketball_nba")   # sports whose prop model now abstains (Nov 12 NFL, Nov 13 NBA)
LG = {"basketball_nba": "nba", "basketball_wnba": "wnba", "icehockey_nhl": "nhl", "americanfootball_nfl": "nfl",
      "americanfootball_ncaaf": "cfb", **{v[1]: k for k, v in ST.SOCCER.items()}}
ALIAS = {"UTAH": "UTA", "GSW": "GS", "NOP": "NO", "SAS": "SA", "NYK": "NY", "WAS": "WSH", "UTH": "UTA"}


def _lg(p):
    return math.log(min(0.999, max(0.001, p)) / (1 - min(0.999, max(0.001, p))))


def _sig(x):
    return 1 / (1 + math.exp(-max(-30, min(30, x))))


def _norm(s):
    import refs as R
    return R.norm(s or "")


def _split(mk):
    import matchup as MU
    base, per = MU.split_market(mk)
    return base + (f"_{per}" if per else "")


def group(sport, kind, market):
    return f"{sport}|{kind}|{_split(market) if kind == 'line' else market.replace('_alternate', '')}"


def _canon_line(g, l):
    """the side we track for a game line, or None (3-way and odd markets are skipped)"""
    base = _split(l["market"]).split("_")[0]
    outs = l.get("outcomes") or []
    if len(outs) != 2:
        return None
    if "Over" in outs:
        return "Over"
    if "Yes" in outs:
        return "Yes"
    if g["home"] in outs and base in ("h2h", "spreads"):
        return g["home"]
    return None


# ---------------------------------------------------------------------------
# snapshot

def _feat(l, side):
    """market-anchored features kept with each graded row for the residual model (does the model's gap to the market,
    the move since open, how much the books disagree or how deep the market is say anything about the result?)"""
    x = {}
    if l.get("mean") is not None:
        x["mm"] = l["mean"]                                    # market-implied mean at this line
    m = l.get("model") or {}
    if m.get("mean") is not None:
        x["md"] = m["mean"]                                    # model mean (after its shift to the market level)
    if m.get("raw") is not None:
        x["mr"] = m["raw"]                                     # model mean before the shift
    o = (l.get("open") or {}).get(side)
    if o is not None:
        x["op"] = o
        if l.get("openPt") is not None and l.get("openPt") != l.get("point"):
            x["opPt"] = l["openPt"]
    if l.get("nBooks"):
        x["nb"] = l["nBooks"]
    if l.get("fairWeight"):
        x["fw"] = l["fairWeight"]
    nv = []
    other = next((o_ for o_ in (l.get("outcomes") or []) if o_ != side), None)
    for q in l.get("quotes") or []:
        if not isinstance(q, dict):
            continue
        a_, b_ = (q.get("prices") or {}).get(side) or {}, (q.get("prices") or {}).get(other) or {}
        if a_.get("cost") and b_.get("cost"):
            nv.append(a_["cost"] / (a_["cost"] + b_["cost"]))
    if len(nv) >= 3:
        mu = sum(nv) / len(nv)
        x["disp"] = round((sum((v - mu) ** 2 for v in nv) / (len(nv) - 1)) ** 0.5, 4)   # books' no-vig spread
    return x or None


def snapshot(data_dir, game_docs, prop_docs, now):
    d = os.path.join(data_dir, "track", "open")
    os.makedirs(d, exist_ok=True)
    # when these prices were pulled (not when the run happened): the close's age at the start is what CLV can trust
    try:
        rs = json.load(open(os.path.join(data_dir, "latest", "refresh_state.json")))
    except Exception:
        rs = {}
    props = {}
    for p in prop_docs:
        props.setdefault(p["id"], []).append(p)
    n = 0
    for g in game_docs:
        if datetime.fromisoformat(g["commence"].replace("Z", "+00:00")) <= now:
            continue        # started: keep the last pre-game snapshot
        rows = []
        for l in g["lines"]:
            side = _canon_line(g, l)
            m, f = l.get("model") or {}, l.get("fairRaw") or l.get("fair") or {}      # raw fair: fairadj fits on it
            pm = m.get("_raw", {}).get(side) if isinstance(m.get("_raw"), dict) else m.get(side)
            # main lines are kept even without a model number: the ledger needs every closing fair
            if side and f.get(side) is not None and (pm is not None or l.get("isMain")):
                rows.append({"g": group(g["sport"], "line", l["market"]), "mk": l["market"], "pt": l.get("point"), "team": l.get("team"),
                             "side": side, "p": round(pm, 4) if pm is not None else None, "f": f[side], "w": l.get("fairWeight"), "x": _feat(l, side),
                             **({"fa": l["fair"][side]} if l.get("fairRaw") else {})})
        for doc in props.get(g["id"], []):
            for r in doc["rows"]:
                m, f = r.get("model") or {}, r.get("fairRaw") or r.get("fair") or {}
                side = "Over" if "Over" in m else "Yes" if "Yes" in m else None
                if not side and r.get("isMain") and "Over" in f:
                    side = "Over"
                pm = (m.get("_raw") or {}).get(side, m.get(side)) if side else None
                if side and f.get(side) is not None and (pm is not None or r.get("isMain")):
                    rows.append({"g": group(g["sport"], "prop", doc["market"]), "mk": doc["market"], "pt": r.get("point"),
                                 "player": r["player"], "side": side, "p": round(pm, 4) if pm is not None else None, "f": f[side], "w": r.get("fairWeight"),
                                 "x": _feat(r, side), **({"fa": r["fair"][side]} if r.get("fairRaw") else {})})
        if not rows:
            continue
        snap = {"id": g["id"], "sport": g["sport"], "commence": g["commence"], "home": g["home"], "away": g["away"],
                "ha": (g.get("homeRef") or {}).get("abbr"), "aa": (g.get("awayRef") or {}).get("abbr"), "rows": rows,
                "linesAt": (rs.get("lines") or {}).get(g["sport"]), "eventAt": (rs.get("events") or {}).get(g["id"])}
        fn = os.path.join(d, f"{g['id']}.json")
        s = json.dumps(snap, separators=(",", ":"), sort_keys=True)
        try:
            if open(fn).read() == s:
                continue
        except Exception:
            pass
        open(fn, "w").write(s)
        n += 1
    return n


def close_age(snap, is_prop):
    """minutes between the price pull behind this snapshot and the start (None when unknown). Props and alternates come
    from the event pull, main lines from the sport's line pull (or the event pull when that is fresher)."""
    try:
        start = datetime.fromisoformat(snap["commence"].replace("Z", "+00:00"))
    except Exception:
        return None
    ts = [snap.get("eventAt")] if is_prop else [snap.get("linesAt"), snap.get("eventAt")]
    ts = [datetime.fromisoformat(t.replace("Z", "+00:00")) for t in ts if t]
    ts = [t for t in ts if t <= start]
    if not ts:
        return None
    return round((start - max(ts)).total_seconds() / 60, 1)


# ---------------------------------------------------------------------------
# results

def _same_start(gdate, commence, hours=12):
    """a stats-file game's start (ESPN date) within `hours` of our snapshot's commence; unknown start counts as a match"""
    if not gdate:
        return True
    try:
        a = datetime.fromisoformat(str(gdate).replace("Z", "+00:00"))
        b = datetime.fromisoformat(commence.replace("Z", "+00:00"))
    except Exception:
        return True
    if a.tzinfo is None:
        a = a.replace(tzinfo=timezone.utc)
    return abs((a - b).total_seconds()) <= hours * 3600


def _espn_game(data_dir, snap):
    lg = LG.get(snap["sport"])
    if not lg:
        return None
    t = datetime.fromisoformat(snap["commence"].replace("Z", "+00:00")) - timedelta(hours=7)
    if not snap.get("ha") or not snap.get("aa"):        # a team ESPN names differently (older snapshots): resolve from refs
        import refs as R
        snap = dict(snap, ha=snap.get("ha") or R.abbr_of(snap["sport"], snap["home"], data_dir),
                    aa=snap.get("aa") or R.abbr_of(snap["sport"], snap["away"], data_dir))
        if not snap["ha"] or not snap["aa"]:
            return None
    want = {ALIAS.get(snap.get("ha"), snap.get("ha")), ALIAS.get(snap.get("aa"), snap.get("aa"))}
    for dd in (0, -1, 1):
        day = (t + timedelta(days=dd)).strftime("%Y-%m-%d")
        for fn in glob.glob(os.path.join(data_dir, "stats", lg, "*", f"{day}.json")):
            try:
                games = json.load(open(fn))["games"]
            except Exception:
                continue
            for g in games:
                have = {ALIAS.get(g["home"]["abbr"], g["home"]["abbr"]), ALIAS.get(g["away"]["abbr"], g["away"]["abbr"])}
                # the same two teams on back-to-back nights (NBA/NHL two-game sets): the box score must be this game's,
                # not the night before's (Nov 11: a pick graded on the previous night's rebounds)
                if have == want and not _same_start(g.get("date"), snap["commence"]):
                    continue
                if have == want and g["home"].get("score") is not None:
                    swap = ALIAS.get(g["home"]["abbr"], g["home"]["abbr"]) != ALIAS.get(snap.get("ha"), snap.get("ha"))
                    hs, as_ = g["home"]["score"], g["away"]["score"]
                    if swap:
                        hs, as_ = as_, hs
                    return {"hs": hs, "as": as_, "players": {_norm(p["name"]): p for p in g.get("players", [])}}
    return None


def _mlb_game(data_dir, snap):
    sched = ST.load_json(data_dir, "stats/mlb/schedule.json") or {}
    people = ST.load_json(data_dir, "stats/mlb/people.json") or {}
    t = datetime.fromisoformat(snap["commence"].replace("Z", "+00:00"))
    for d in sched.get("dates", []):
        for g in d.get("games", []):
            if (g.get("status") or {}).get("abstractGameState") != "Final":
                continue
            th, ta = g["teams"]["home"], g["teams"]["away"]
            if _norm(th["team"]["name"]) != _norm(snap["home"]) or _norm(ta["team"]["name"]) != _norm(snap["away"]):
                continue
            if abs((datetime.fromisoformat(g["gameDate"].replace("Z", "+00:00")) - t).total_seconds()) > 12 * 3600:
                continue
            day = g.get("officialDate")
            players = {}
            for p in people.values():
                for kind in ("hit", "pit"):
                    for r in p.get(kind) or []:
                        if r.get("date") == day:
                            players.setdefault(_norm(p["name"]), {}).update({("p_" if kind == "pit" else "b_") + k: v for k, v in r.items()})
            return {"hs": th.get("score"), "as": ta.get("score"), "players": players}
    return None


def _v(p, k, i=None):
    v = p.get(k)
    if isinstance(v, list):
        v = v[i or 0]
    return float(v) if v is not None else None


def _sum(p, *ks):
    vals = [_v(p, k) for k in ks]
    return None if all(v is None for v in vals) else sum(v or 0 for v in vals)


def stat(sport, market, p):
    m = market.replace("_alternate", "")
    if sport in ("basketball_nba", "basketball_wnba", "basketball_ncaab"):
        three = lambda: _v(p, "threePointFieldGoalsMade-threePointFieldGoalsAttempted", 0)
        tens = lambda: sum(1 for k in ("points", "rebounds", "assists", "steals", "blocks") if (_v(p, k) or 0) >= 10)
        return {"player_points": lambda: _v(p, "points"), "player_rebounds": lambda: _v(p, "rebounds"), "player_assists": lambda: _v(p, "assists"),
                "player_threes": three, "player_blocks": lambda: _v(p, "blocks"), "player_steals": lambda: _v(p, "steals"),
                "player_turnovers": lambda: _v(p, "turnovers"), "player_points_rebounds_assists": lambda: _sum(p, "points", "rebounds", "assists"),
                "player_points_rebounds": lambda: _sum(p, "points", "rebounds"), "player_points_assists": lambda: _sum(p, "points", "assists"),
                "player_rebounds_assists": lambda: _sum(p, "rebounds", "assists"), "player_blocks_steals": lambda: _sum(p, "blocks", "steals"),
                "player_plus_minus": lambda: _v(p, "plusMinus"),
                "player_field_goals": lambda: _v(p, "fieldGoalsMade-fieldGoalsAttempted", 0),
                "player_frees_made": lambda: _v(p, "freeThrowsMade-freeThrowsAttempted", 0),
                "player_frees_attempts": lambda: _v(p, "freeThrowsMade-freeThrowsAttempted", 1),
                "player_double_double": lambda: 1.0 if tens() >= 2 else 0.0, "player_triple_double": lambda: 1.0 if tens() >= 3 else 0.0,
                "player_fantasy_points": lambda: _sum(p, "points") + 1.2 * (_v(p, "rebounds") or 0) + 1.5 * (_v(p, "assists") or 0)
                + 3 * (_v(p, "blocks") or 0) + 3 * (_v(p, "steals") or 0) - (_v(p, "turnovers") or 0)}.get(m, lambda: None)()
    if sport == "icehockey_nhl":
        return {"player_points": lambda: _sum(p, "goals", "assists"), "player_goals": lambda: _v(p, "goals"), "player_assists": lambda: _v(p, "assists"),
                "player_shots_on_goal": lambda: _v(p, "shotsTotal"), "player_blocked_shots": lambda: _v(p, "blockedShots"),
                "player_total_saves": lambda: _v(p, "saves"), "player_goal_scorer_anytime": lambda: _v(p, "goals"),
                "player_faceoffs_won": lambda: _v(p, "faceoffsWon"), "player_time_on_ice": lambda: _v(p, "timeOnIce"),
                # pick'em-only markets (Chalkboard / PrizePicks / Underdog): hits, goalie goals against / shots against,
                # takeaways, giveaways, penalty minutes (Dec 12 audit: hits and goals-against legs never graded)
                "player_hits": lambda: _v(p, "hits"), "player_goals_against": lambda: _v(p, "goalsAgainst"),
                "player_shots_against": lambda: _v(p, "shotsAgainst"), "player_takeaways": lambda: _v(p, "takeaways"),
                "player_giveaways": lambda: _v(p, "giveaways"), "player_penalty_minutes": lambda: _v(p, "penaltyMinutes"),
                # Underdog plus-minus picks (Dec 27 audit: three Dec 26 legs had no stat, so their entries never graded)
                "player_plus_minus": lambda: _v(p, "plusMinus"),
                # not in ESPN's box score: counted from the game's power-play scoring plays (stats.add_pp_points)
                "player_power_play_points": lambda: _v(p, "powerPlayPoints")}.get(m, lambda: None)()
    if sport in ("americanfootball_nfl", "americanfootball_ncaaf"):
        tds = lambda: _sum(p, "rushing.rushingTouchdowns", "receiving.receivingTouchdowns")
        return {"player_pass_yds": lambda: _v(p, "passing.passingYards"), "player_pass_tds": lambda: _v(p, "passing.passingTouchdowns"),
                "player_pass_completions": lambda: _v(p, "passing.completions/passingAttempts", 0),
                "player_pass_attempts": lambda: _v(p, "passing.completions/passingAttempts", 1),
                "player_pass_interceptions": lambda: _v(p, "passing.interceptions"), "player_rush_yds": lambda: _v(p, "rushing.rushingYards"),
                "player_rush_attempts": lambda: _v(p, "rushing.rushingAttempts"), "player_receptions": lambda: _v(p, "receiving.receptions"),
                "player_reception_yds": lambda: _v(p, "receiving.receivingYards"),
                "player_rush_reception_yds": lambda: _sum(p, "rushing.rushingYards", "receiving.receivingYards"),
                "player_pass_rush_yds": lambda: _sum(p, "passing.passingYards", "rushing.rushingYards"),
                "player_pass_rush_reception_yds": lambda: _sum(p, "passing.passingYards", "rushing.rushingYards", "receiving.receivingYards"),
                "player_anytime_td": tds, "player_tds_over": tds, "player_tds": tds, "player_rush_reception_tds": tds,
                "player_rush_tds": lambda: _v(p, "rushing.rushingTouchdowns"), "player_reception_tds": lambda: _v(p, "receiving.receivingTouchdowns"),
                "player_rush_longest": lambda: _v(p, "rushing.longRushing"), "player_reception_longest": lambda: _v(p, "receiving.longReception"),
                "player_sacks": lambda: _v(p, "defensive.sacks"), "player_tackles_assists": lambda: _v(p, "defensive.totalTackles"),
                # assisted tackles (the books' "assists" on football): ESPN gives total and solo only
                "player_assists": lambda: None if _v(p, "defensive.totalTackles") is None
                else _v(p, "defensive.totalTackles") - (_v(p, "defensive.soloTackles") or 0),
                "player_solo_tackles": lambda: _v(p, "defensive.soloTackles"), "player_kicking_points": lambda: _v(p, "kicking.totalKickingPoints"),
                "player_field_goals": lambda: _v(p, "kicking.fieldGoalsMade/fieldGoalAttempts", 0),
                "player_pats": lambda: _v(p, "kicking.extraPointsMade/extraPointAttempts", 0),
                # pick'em fantasy score (PrizePicks scoring, also used for Polymarket's fantasy markets): 0.04 a passing yard,
                # 4 a passing TD, -1 an interception, 0.1 a rushing / receiving yard, 1 a catch, 6 a rushing / receiving TD,
                # -1 a fumble lost
                "player_fantasy_points": lambda: None if all(_v(p, k) is None for k in (
                    "passing.passingYards", "rushing.rushingYards", "receiving.receptions")) else round(
                    0.04 * (_v(p, "passing.passingYards") or 0) + 4 * (_v(p, "passing.passingTouchdowns") or 0)
                    - (_v(p, "passing.interceptions") or 0) + 0.1 * (_v(p, "rushing.rushingYards") or 0)
                    + 0.1 * (_v(p, "receiving.receivingYards") or 0) + (_v(p, "receiving.receptions") or 0)
                    + 6 * (tds() or 0) - (_v(p, "fumbles.fumblesLost") or 0), 2)}.get(m, lambda: None)()
    if sport.startswith("soccer_"):
        # rows from live.soccer_box (ESPN summary rosters); minutes = played at all when the sub minute can't be read
        mins = lambda: _v(p, "minutes") if p.get("minutes") is not None else (None if p.get("appeared") is None else _v(p, "appeared"))
        return {"player_shots": lambda: _v(p, "shots"), "player_shots_on_target": lambda: _v(p, "shotsOnTarget"),
                "player_goal_scorer_anytime": lambda: _v(p, "goals"), "player_goals": lambda: _v(p, "goals"),
                "player_assists": lambda: _v(p, "assists"), "player_goals_assists": lambda: _sum(p, "goals", "assists"),
                "player_fouls": lambda: _v(p, "fouls"), "player_goalie_saves": lambda: _v(p, "saves"),
                "player_saves": lambda: _v(p, "saves"), "player_minutes": mins}.get(m, lambda: None)()
    if sport == "baseball_mlb":
        if m.startswith("batter_"):
            k = {"hits": "h", "total_bases": "tb", "home_runs": "hr", "rbis": "rbi", "runs_scored": "r", "hits_runs_rbis": "hrr", "singles": "s1",
                 "doubles": "d2", "triples": "d3", "walks": "bb", "strikeouts": "k", "stolen_bases": "sb"}.get(m[7:])
            return _v(p, "b_" + k) if k else None
        k = {"pitcher_strikeouts": "k", "pitcher_outs": "outs", "pitcher_hits_allowed": "h", "pitcher_walks": "bb", "pitcher_earned_runs": "er"}.get(m)
        return _v(p, "p_" + k) if k else None
    return None


def _grade_line(snap, row, res):
    hs, as_ = res["hs"], res["as"]
    base = row["mk"].replace("alternate_", "")
    if "_q" in base or "_h" in base[-3:] or "_p" in base[-3:] or "innings" in base:
        return None          # period results are not stored yet
    pt = row.get("pt")
    if base == "h2h":
        return None if hs == as_ else float(hs > as_)
    if base == "spreads":
        d = hs + pt - as_
        return None if d == 0 else float(d > 0)
    if base == "totals":
        return None if hs + as_ == pt else float(hs + as_ > pt)
    if base == "team_totals":
        sc = hs if _norm(row.get("team")) == _norm(snap["home"]) else as_ if _norm(row.get("team")) == _norm(snap["away"]) else None
        return None if sc is None or sc == pt else float(sc > pt)
    return None


def grade(data_dir, now):
    """grade finished games; returns number of rows graded"""
    n = 0
    for fn in glob.glob(os.path.join(data_dir, "track", "open", "*.json")):
        try:
            snap = json.load(open(fn))
        except Exception:
            os.remove(fn)
            continue
        start = datetime.fromisoformat(snap["commence"].replace("Z", "+00:00"))
        if now - start < timedelta(hours=4):
            continue
        res = _mlb_game(data_dir, snap) if snap["sport"] == "baseball_mlb" else _espn_game(data_dir, snap)
        if not res:
            if now - start > timedelta(days=3):
                os.remove(fn)       # never found a result: drop it
            continue
        out = []
        for r in snap["rows"]:
            if r.get("p") is None:
                continue        # kept only for the ledger's closing line value
            if "player" in r:
                import refs as R
                p = R.find_player(res["players"], r["player"])
                if not p or p.get("dnp"):
                    continue
                v = stat(snap["sport"], r["mk"], p)
                if v is None:
                    continue
                if r["side"] == "Yes":
                    y = float(v >= (1 if r.get("pt") is None else r["pt"] + 0.5))
                elif r.get("pt") is None or v == r["pt"]:
                    continue
                else:
                    y = float(v > r["pt"])
            else:
                y = _grade_line(snap, r, res)
                if y is None:
                    continue
                if r["side"] not in ("Over", "Yes") and r["side"] != snap["home"]:
                    continue
            o_ = {"d": snap["commence"][:10], "g": r["g"], "p": r["p"], "f": r["f"], "y": y, "gid": snap["id"][:12]}
            if r.get("x"):
                o_["x"] = r["x"]
            if r.get("pt") is not None:
                o_["pt"] = r["pt"]
            if "player" in r and v is not None:
                o_["v"] = v
            out.append(o_)
        if out:
            gd = os.path.join(data_dir, "track", "graded")
            os.makedirs(gd, exist_ok=True)
            with open(os.path.join(gd, f"{snap['sport']}.jsonl"), "a") as f:
                for o in out:
                    f.write(json.dumps(o, separators=(",", ":")) + "\n")
            n += len(out)
        # keep the closing snapshot (sharp fair at the close) for the ledger's closing line value, three weeks
        cd = os.path.join(data_dir, "track", "closed")
        os.makedirs(cd, exist_ok=True)
        snap["result"] = {"hs": res["hs"], "as": res["as"]}
        json.dump(snap, open(os.path.join(cd, os.path.basename(fn)), "w"), separators=(",", ":"))
        os.remove(fn)
    cut = (now - timedelta(days=21)).timestamp()
    for fn in glob.glob(os.path.join(data_dir, "track", "closed", "*.json")):
        if os.path.getmtime(fn) < cut:
            os.remove(fn)
    return n


# ---------------------------------------------------------------------------
# fit

def _ll(ps, ys):
    return -sum(y * math.log(max(1e-6, p)) + (1 - y) * math.log(max(1e-6, 1 - p)) for p, y in zip(ps, ys)) / max(1, len(ys))


def _obj_ab(a, b, xs, ys, lam):
    """ridge logistic objective (the one _fit_ab minimizes)"""
    o = 0.5 * lam * (a * a + (b - 1) ** 2)
    for x, y in zip(xs, ys):
        z = max(-30.0, min(30.0, a + b * x))
        o += (z if z > 0 else 0.0) + math.log1p(math.exp(-abs(z))) - y * z
    return o


def _fit_ab(xs, ys, lam=20.0, lo=0.2, hi=1.5):
    """ridge logistic: y ~ sigmoid(a + b x), shrunk toward a=0, b=1, with b kept in [lo, hi].
    Damped Newton (step halving until the objective drops): the plain Newton step oscillated and diverged when the
    model's logits are heavy-tailed (NFL pass yds, Nov 2026: a = -85.9, every Over calibrated to ~0). When the best b
    falls outside [lo, hi], b is held at the bound and a is refit for it (the old code clamped b but kept a from the
    unclamped fit)."""
    xs, ys = list(xs), list(ys)
    a, b = 0.0, 1.0
    f = _obj_ab(a, b, xs, ys, lam)
    for _ in range(50):
        ga = gb = haa = hab = hbb = 0.0
        for x, y in zip(xs, ys):
            p = _sig(a + b * x)
            r, w = p - y, p * (1 - p)
            ga += r; gb += r * x
            haa += w; hab += w * x; hbb += w * x * x
        ga += lam * a; gb += lam * (b - 1); haa += lam; hbb += lam
        det = haa * hbb - hab * hab
        if abs(det) < 1e-12:
            break
        da, db = (hbb * ga - hab * gb) / det, (haa * gb - hab * ga) / det
        t = 1.0
        while t > 1e-6:
            fn = _obj_ab(a - t * da, b - t * db, xs, ys, lam)
            if fn <= f:
                break
            t /= 2
        if t <= 1e-6:
            break
        a, b, f = a - t * da, b - t * db, fn
        if abs(t * da) + abs(t * db) < 1e-7:
            break
    if lo <= b <= hi:
        return a, b
    b = max(lo, min(hi, b))
    f = _obj_ab(a, b, xs, ys, lam)
    for _ in range(50):
        ga, h = lam * a, lam
        for x, y in zip(xs, ys):
            p = _sig(a + b * x)
            ga += p - y; h += p * (1 - p)
        da, t = ga / h, 1.0
        while t > 1e-6:
            fn = _obj_ab(a - t * da, b, xs, ys, lam)
            if fn <= f:
                break
            t /= 2
        if t <= 1e-6:
            break
        a, f = a - t * da, fn
        if abs(t * da) < 1e-8:
            break
    return a, b


def fit(data_dir, force=False):
    """refits only when the graded files changed (the backtest files are large); otherwise returns the saved fit"""
    files = sorted(glob.glob(os.path.join(data_dir, "track", "graded", "*.jsonl")) + glob.glob(os.path.join(data_dir, "track", "graded", "*.jsonl.gz")))
    sig = [["fitVersion", FIT_VERSION]] + [[os.path.basename(f), os.path.getsize(f)] for f in files]
    sp = os.path.join(data_dir, "calib", "fit_sig.json")
    if not force and ST.load_json(data_dir, "calib/fit_sig.json") == sig:
        params, report = load_params(data_dir), ST.load_json(data_dir, "calib/report.json")
        if params and report is not None:
            return params, report
    params, report = _fit(data_dir, files)
    json.dump(sig, open(sp, "w"))
    return params, report


def _abstain_row(r, sport, bt):
    """a live NFL / NBA prop row the current model would abstain on: its model mean is a near-zero placeholder
    (md < 0.05 x the market mean mm), or, for NFL passing markets before Nov 6 (no tracker features), a model chance
    more than 6 logits from the fair. Left out of the calibration fit (Dec 1 lab, walk-forward Nov 21-30 on NFL + NBA
    props: +0.88 mnats/row, t 3.5 clustered by game; NFL props +4.3, t 4.5; pass + rush yds b 0.2 floor -> fit)"""
    if bt or sport not in ABSTAIN_SPORTS or r.get("g", "").split("|")[1:2] != ["prop"]:
        return False
    x = r.get("x") or {}
    md, mm = x.get("md"), x.get("mm")
    if md is not None and mm:
        return md < 0.05 * mm
    if sport == "americanfootball_nfl" and r["g"].split("|")[2].startswith("player_pass") and r.get("d", "") < "2026-11-06":
        lg6 = lambda q: math.log(min(1 - 1e-6, max(1e-6, q)) / (1 - min(1 - 1e-6, max(1e-6, q))))
        return abs(lg6(r["p"]) - lg6(r["f"])) > 6
    return False


def _fit(data_dir, files):
    rows = []
    for fn in files:
        sport = os.path.basename(fn).split(".")[0]
        bt = sport.startswith("bt_")
        sport = sport[3:] if bt else sport      # backtest rows (gzipped)
        for line in (gzip.open(fn, "rt") if fn.endswith(".gz") else open(fn)):
            try:
                r = json.loads(line)
                if r.get("p") is None or r.get("f") is None or _abstain_row(r, sport, bt):
                    continue
                r["sport"] = sport
                rows.append(r)
            except Exception:
                pass
    groups = {}
    for r in rows:
        groups.setdefault(r["g"], []).append(r)
        kind = r["g"].split("|")[1]
        groups.setdefault(f"{r['sport']}|{kind}|*", []).append(r)
    params, report = {}, []
    for gk, rs in groups.items():
        pooled = gk.endswith("|*")
        if len(rs) < (MIN_POOL if pooled else MIN_GROUP):
            report.append({"group": gk, "n": len(rs)})
            continue
        xs, ys, fs = [_lg(r["p"]) for r in rs], [r["y"] for r in rs], [r["f"] for r in rs]
        a, b = _fit_ab(xs, ys)
        cal = [_sig(a + b * x) for x in xs]
        best = (1e9, 0.0)
        for i in range(21):
            w = i / 20
            ll = _ll([_sig(w * _lg(c) + (1 - w) * _lg(f)) for c, f in zip(cal, fs)], ys)
            best = min(best, (ll, w))
        params[gk] = {"a": round(a, 4), "b": round(b, 4), "w": best[1], "n": len(rs)}
        # main-like vs alt rows get their own (a, b) (Nov 17 lab: one fit is a compromise between bt mains and live ladders)
        # alt rows split again into near (fair 0.2-0.4 / 0.6-0.8) and far (under 0.2 / over 0.8): Nov 26 lab
        for st in ("main", "alt", "near", "far"):
            sub = [(x, y) for x, y, f in zip(xs, ys, fs) if _stratum(f) == st or (st in ("near", "far") and _stratum3(f) == st)]
            if len(sub) >= (MIN_POOL if pooled else MIN_GROUP):
                sa, sb = _fit_ab([x for x, _ in sub], [y for _, y in sub])
                params[gk][st] = {"a": round(sa, 4), "b": round(sb, 4), "n": len(sub)}
        report.append({"group": gk, "n": len(rs), "llModel": round(_ll([r["p"] for r in rs], ys), 4), "llCal": round(_ll(cal, ys), 4),
                       "llMarket": round(_ll(fs, ys), 4), "llBlend": round(best[0], 4), "a": round(a, 3), "b": round(b, 3), "w": best[1],
                       "hit": round(sum(ys) / len(ys), 3)})
    os.makedirs(os.path.join(data_dir, "calib"), exist_ok=True)
    json.dump(params, open(os.path.join(data_dir, "calib", "params.json"), "w"), indent=0)
    report.sort(key=lambda r: -r["n"])
    json.dump(report, open(os.path.join(data_dir, "calib", "report.json"), "w"), indent=0)
    return params, report


# ---------------------------------------------------------------------------
# apply to the board

def load_params(data_dir):
    return ST.load_json(data_dir, "calib/params.json") or {}


def _stratum(f):
    """main-like (the raw sharp fair of the tracked side within 0.4-0.6) or alt; None when there is no fair"""
    if f is None:
        return None
    return "main" if abs(f - 0.5) <= 0.1 else "alt"


def _stratum3(f):
    """main / near (0.1 < |f - 0.5| <= 0.3) / far (|f - 0.5| > 0.3); None when there is no fair"""
    if f is None:
        return None
    d = abs(f - 0.5)
    return "main" if d <= 0.1 else ("near" if d <= 0.3 else "far")


def _cal(params, gk, p, f=None):
    """calibrated model chance: the (group, stratum) fit, else the pooled sport|kind|* stratum fit, else the group's
    single fit, else the pooled one. Strata by the raw fair (Nov 17 lab, walk-forward on live rows: +8.7 mnats/row,
    t 6.0 clustered by game; mains +15.0, alts +7.5)."""
    sport, kind = gk.split("|")[:2]
    g0, g1 = params.get(gk), params.get(f"{sport}|{kind}|*")
    if p is None:
        return p
    st = _stratum(f)
    pr = (st and ((g0 or {}).get(st) or (g1 or {}).get(st))) or g0 or g1
    # alt rows: the near / far fit (group, then pooled) when there is one, else the alt chain above (Nov 26 lab, walk-forward
    # Nov 18-26 live rows: +1.74 mnats/row, t 4.7 clustered by game; far alts +3.0, near +0.4)
    s3 = _stratum3(f) if st == "alt" else None
    if s3:
        pr = (g0 or {}).get(s3) or (g1 or {}).get(s3) or pr
    if not pr:
        return p
    return _sig(pr["a"] + pr["b"] * _lg(p))


def _fair_of(r, side):
    f = r.get("fairRaw") or r.get("fair") or {}
    v = f.get(side) if isinstance(f, dict) else None
    return v if isinstance(v, (int, float)) else None


def apply(params, game_docs, prop_docs):
    """calibrate every two-way model probability in place; raw values stay in model['_raw']"""
    if not params:
        return 0
    n = 0
    for g in game_docs:
        for l in g["lines"]:
            m, side = l.get("model"), _canon_line(g, l)
            if not m or not side or side not in m:
                continue
            other = next((o for o in l["outcomes"] if o != side), None)
            c = _cal(params, group(g["sport"], "line", l["market"]), m[side], _fair_of(l, side))
            if c is not None and other:
                m["_raw"] = {side: m[side]}
                m[side], m[other] = round(c, 4), round(1 - c, 4)
                n += 1
    for d in prop_docs:
        for r in d["rows"]:
            m = r.get("model")
            if not m:
                continue
            side, other = ("Over", "Under") if "Over" in m else ("Yes", "No") if "Yes" in m else (None, None)
            if not side:
                continue
            c = _cal(params, group(d["sport"], "prop", d["market"]), m[side], _fair_of(r, side))
            if c is not None:
                m["_raw"] = {side: m[side]}
                m[side], m[other] = round(c, 4), round(1 - c, 4)
                n += 1
    return n
