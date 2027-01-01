import json
"""Self-tests on synthetic data (no real odds in this public repo)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["SL_REGION"] = "CA"          # the tests are written for the California venues, whatever the data repo's region file says (the workflow runs them beside it)
import build, oddsmath as M
import config as C

T = "2026-10-27T20:00:00Z"
def bm(key, markets, t=T):
    return {"key": key, "last_update": t, "markets": [{"key": k, "last_update": t, "outcomes": o} for k, o in markets.items()]}

def test_math():
    assert M.american_from_decimal(2.5) == 150 and M.american_from_decimal(1.5) == -200
    assert abs(M.kalshi_fee(0.40) - 0.0168) < 1e-9        # 0.07 p (1 - p), no cent-a-contract ceiling
    assert abs(25 * M.kalshi_fee(0.55) - 0.4332) < 1e-3 and abs(16 * M.kalshi_fee(0.16) - 0.1506) < 1e-3      # Vince's fills
    assert abs(39.28 * M.polymarket_fee(0.82) - 0.64) < 0.005 and abs(50 * M.polymarket_fee(0.62) - 1.30) < 0.005
    assert abs(sum(M.no_vig([0.55, 0.50])) - 1) < 1e-12

def test_game():
    ev = {"id": "g1", "sport_key": "basketball_nba", "commence_time": T, "home_team": "H", "away_team": "A",
          "bookmakers": [
            bm("pinnacle", {"h2h": [{"name": "H", "price": 1.60}, {"name": "A", "price": 2.45}],
                            "spreads": [{"name": "H", "price": 1.92, "point": -4.5}, {"name": "A", "price": 1.92, "point": 4.5}],
                            "totals": [{"name": "Over", "price": 1.95, "point": 221.5}, {"name": "Under", "price": 1.89, "point": 221.5}]}),
            bm("draftkings", {"h2h": [{"name": "H", "price": 1.55}, {"name": "A", "price": 2.95}]}),
            bm("kalshi", {"h2h": [{"name": "H", "price": 1.64}, {"name": "A", "price": 2.50}]}),
            bm("fanduel", {"h2h": [{"name": "H", "price": 1.50}, {"name": "A", "price": 2.40}]}, t="2026-10-27T19:00:00Z"),
          ]}
    g = build.build_game(ev, "NBA")
    ml = [l for l in g["lines"] if l["market"] == "h2h"][0]
    assert ml["fairSource"] == "sharp" and abs(sum(ml["fair"].values()) - 1) < 1e-3
    dk = [q for q in ml["quotes"] if q["book"] == "draftkings"][0]
    assert dk["prices"]["A"]["edge"] > 0.02                 # +195 vs a ~+150 fair, after the app's fee
    # DK Predictions and FanDuel Predicts add a flat 2 cents a contract to the sportsbook's price (Vince's slips, Dec 25:
    # 54% cost 56c, 87% cost 89c; FanDuel $0.96 on 48.08 contracts): the venue cost is all-in, the quote in the fair is not
    assert abs(dk["prices"]["A"]["cost"] - (1 / 2.95 + 0.02)) < 2e-4 and abs(dk["prices"]["H"]["cost"] - (1 / 1.55 + 0.02)) < 2e-4
    assert dk["prices"]["A"]["am"] == 195 and dk["prices"]["A"]["allInAm"] < 195
    fdq = [q for q in ml["quotes"] if q["book"] == "fanduel"][0]
    assert abs(fdq["prices"]["A"]["cost"] - (1 / 2.40 + 0.02)) < 2e-4
    assert abs(M.all_in_prob(0.5, "pred2c") - 0.52) < 1e-9 and abs(M.all_in_prob(0.19, "pred2c") - 0.21) < 1e-9
    fd = [q for q in ml["quotes"] if q["book"] == "fanduel"][0]
    assert fd["stale"]
    ks = [q for q in ml["quotes"] if q["book"] == "kalshi"][0]
    assert ks["prices"]["A"]["cost"] > 0.40                 # fee added
    assert any(l.get("isMain") for l in g["lines"] if l["market"] == "spreads")
    e = build.edges([g], [])
    assert e and e[0]["book"] == "draftkings"

def test_three_way_kept_apart():
    ev = {"id": "g2", "sport_key": "icehockey_nhl", "commence_time": T, "home_team": "H", "away_team": "A",
          "bookmakers": [bm("pinnacle", {"h2h": [{"name": "H", "price": 1.85}, {"name": "A", "price": 2.05}]}),
                         bm("unibet_se", {"h2h": [{"name": "H", "price": 2.38}, {"name": "A", "price": 2.7}, {"name": "Draw", "price": 4.2}]})]}
    g = build.build_game(ev, "NHL")
    ml = [l for l in g["lines"] if l["market"] == "h2h"][0]
    assert ml["outcomes"] == ["A", "H"] and abs(sum(ml["fair"].values()) - 1) < 1e-3 and ml["fair"]["H"] > 0.5
    assert any(l["market"] == "h2h_3way" for l in g["lines"])

def test_extra_markets_and_alt_props():
    ev = {"id": "g3", "sport_key": "basketball_nba", "commence_time": T, "home_team": "H", "away_team": "A",
          "bookmakers": [bm("pinnacle", {
              "alternate_spreads": [{"name": "H", "price": 2.6, "point": -9.5}, {"name": "A", "price": 1.5, "point": 9.5}],
              "team_totals": [{"name": "Over", "description": "H", "price": 1.9, "point": 112.5}, {"name": "Under", "description": "H", "price": 1.9, "point": 112.5}],
              "h2h_q1": [{"name": "H", "price": 1.8}, {"name": "A", "price": 2.0}],
              "player_points": [{"name": "Over", "description": "P1", "price": 1.9, "point": 24.5}, {"name": "Under", "description": "P1", "price": 1.9, "point": 24.5}],
              "player_points_alternate": [{"name": "Over", "description": "P1", "price": 3.0, "point": 29.5}]})]}
    g = {"lines": []}
    build.add_extra_lines(ev, g)
    mk = {l["market"] for l in g["lines"]}
    assert {"alternate_spreads", "team_totals", "h2h_q1"} <= mk and "player_points" not in mk
    tt = [l for l in g["lines"] if l["market"] == "team_totals"][0]
    assert tt["team"] == "H" and abs(sum(tt["fair"].values()) - 1) < 1e-3
    docs = build.build_props(ev, "NBA")
    assert list(docs) == ["player_points"] and {r["point"] for r in docs["player_points"]["rows"]} == {24.5, 29.5}

def test_props():
    def ou(p, line, over, under, who="P1"):
        return [{"name": "Over", "description": who, "price": over, "point": line},
                {"name": "Under", "description": who, "price": under, "point": line}]
    ev = {"id": "g1", "sport_key": "basketball_nba", "commence_time": T, "home_team": "H", "away_team": "A",
          "bookmakers": [
            bm("fanduel", {"player_points": ou(0, 24.5, 1.87, 1.95)}),
            bm("draftkings", {"player_points": ou(0, 24.5, 1.91, 1.91)}),
            bm("novig", {"player_points": ou(0, 24.5, 1.95, 2.0)}),
            bm("prizepicks", {"player_points": [{"name": "Over", "description": "P1", "price": 1.0, "point": 22.5},
                                                {"name": "Under", "description": "P1", "price": 1.0, "point": 22.5}]}),
          ]}
    docs = build.build_props(ev, "NBA")
    rows = docs["player_points"]["rows"]
    main = [r for r in rows if r.get("isMain")][0]
    assert 23.5 < main["mean"] < 26
    dfs_row = [r for r in rows if r["dfs"]][0]
    d = dfs_row["dfs"][0]
    assert d["side"] == "Over" and d["p"] > 0.58          # 2 points under the market line
    e = build.edges([], [docs["player_points"]])
    assert any(x.get("pickem") for x in e)


def test_live_flag_needs_a_started_game():
    import ledger, tracker
    legs = [{"gameId": "g1", "commence": "2026-11-05T03:10:00Z"}]
    assert not ledger.is_live({"live": True, "createdAt": "2026-11-05T02:44:14Z", "legs": legs}, "/nonexistent")
    assert ledger.is_live({"live": True, "createdAt": "2026-11-05T03:30:00Z", "legs": legs}, "/nonexistent")
    assert not ledger.is_live({"live": False, "createdAt": "2026-11-05T03:30:00Z", "legs": legs}, "/nonexistent")
    p = {"rushing.rushingTouchdowns": 0, "receiving.receivingTouchdowns": 1}
    assert tracker.stat("americanfootball_nfl", "player_tds", p) == 1
    # a live bet's estimated fair is its live close (liveCheck), never the pre-game close
    g = {"closeFair": 0.5184}
    assert ledger.live_fair_at_log({"liveCheck": {"fair": 0.34}}, True, g) == 0.34
    assert ledger.live_fair_at_log({}, True, g) is None
    assert ledger.live_fair_at_log({}, False, g) == 0.5184


def test_calibration_fit_stays_bounded():
    """heavy-tailed, overconfident model logits made the plain Newton fit diverge (a = -85.9 on NFL pass yds)"""
    import random, tracker, modelstats, numpy as np
    rnd = random.Random(7)
    xs, ys = [], []
    for _ in range(4000):
        x = rnd.choice([-6.9, 6.9]) if rnd.random() < 0.1 else rnd.gauss(0, 2.5)
        xs.append(x)
        ys.append(1.0 if rnd.random() < 1 / (1 + 2.718281828 ** (-0.05 * x)) else 0.0)
    for a, b in (tracker._fit_ab(xs, ys), modelstats._fit_ab(np.array(xs), np.array(ys))):
        assert abs(a) < 1 and 0.2 <= b <= 1.5, (a, b)
        assert b == 0.2           # the best b is under the floor: held there with a refit for it

def test_team_names_match_espn():
    """sportsbook team names that ESPN spells differently still resolve (their games never graded before)"""
    import refs
    mk = lambda i, ab, name, short: {"id": i, "abbr": ab, "name": name, "short": short}
    recs = [mk("1", "LAC", "LA Clippers", "LA Clippers"), mk("2", "LAL", "Los Angeles Lakers", "Lakers"),
            mk("3", "KSU", "Kansas State Wildcats", "Kansas St"), mk("4", "KU", "Kansas Jayhawks", "Kansas"),
            mk("5", "SLP", "Slavia Prague", "Slavia Prague"), mk("6", "BOU", "AFC Bournemouth", "Bournemouth"),
            mk("7", "LA", "LA Galaxy", "LA"), mk("8", "LAFC", "LAFC", "LAFC")]
    teams = {refs.norm(r["name"]): r for r in recs}
    want = {"Los Angeles Clippers": "LAC", "Los Angeles Lakers": "LAL", "Kansas St Wildcats": "KSU", "Kansas Jayhawks": "KU",
            "Slavia Praha": "SLP", "Bournemouth": "BOU", "Los Angeles FC": "LAFC", "Duke Blue Devils": None}
    for name, ab in want.items():
        t = refs.find(teams, name)
        assert (t and t["abbr"]) == ab, (name, t)


def test_box_score_names_match_bet_names():
    import refs
    rows = [("Matt Hibner", "BAL"), ("Bryan Thomas Jr.", "JAX"), ("Chris Rodriguez Jr.", "JAX"), ("Mike Smith", "A"), ("Michael Smith", "B")]
    box = {refs.norm(n): {"name": n, "team": t} for n, t in rows}
    want = [("Matthew Hibner", None, "Matt Hibner"), ("Brian Thomas Jr", "JAX", None), ("Christopher Rodriguez", "JAX", "Chris Rodriguez Jr."),
            ("Mikey Smith", None, None), ("Michael Smith", "B", "Michael Smith"), ("Matthew Hibner", "JAX", None)]
    for name, team, hit in want:
        p = refs.find_player(box, name, team)
        assert (p and p["name"]) == hit, (name, team, p)


def test_football_zero_stat_markets():
    import ledger
    assert ledger._football_counting("americanfootball_nfl", "player_reception_yds")
    assert ledger._football_counting("americanfootball_nfl", "player_rush_attempts")
    assert not ledger._football_counting("americanfootball_nfl", "player_1st_td")


def test_parlay_lost_leg_settles_early():
    import ledger
    lost, won = {"y": 0.0, "void": False}, {"y": 1.0, "void": False}
    assert ledger.early_lost({"2": lost, "3": won}, {})
    assert not ledger.early_lost({"3": won}, {})
    assert not ledger.early_lost({"2": {"y": None, "void": True}}, {})
    # a promo might still pay with exactly one miss (parlay insurance): wait for a second lost leg
    assert not ledger.early_lost({"2": lost}, {"promoId": "x"})
    assert ledger.early_lost({"1": lost, "2": lost}, {"promoId": "x"})
    assert ledger.early_lost({"2": lost}, {"promoId": "wb-draftkings"})     # wallet bonus funds: no insurance


def test_dispatch_sees_its_own_fresh_rebuild():
    import io, json as J, urllib.request as U
    import run
    posted = []
    def fake(req, timeout=None):
        if req.get_method() == "POST":
            posted.append(J.loads(req.data)["inputs"]["mode"])
            return io.BytesIO(b"")
        return io.BytesIO(b'{"workflow_runs": []}')       # GitHub doesn't list a just-queued run yet
    old, oldtok = U.urlopen, os.environ.get("GITHUB_TOKEN")
    U.urlopen, os.environ["GITHUB_TOKEN"] = fake, "x"
    run._DISPATCHED.clear()
    try:
        assert run._dispatch("rebuild", "grade finals")
        assert not run._dispatch("auto", "hot refresh")    # would cancel the waiting rebuild
        assert posted == ["rebuild"], posted
    finally:
        U.urlopen = old
        run._DISPATCHED.clear()
        if oldtok is None:
            os.environ.pop("GITHUB_TOKEN", None)
        else:
            os.environ["GITHUB_TOKEN"] = oldtok


def test_nba_points_shape():
    # NBA points / PRA use the wider Nov 6 shape pre-game; WNBA, NCAAB and in-play keep the old one
    assert build.DISPERSION["basketball_nba"]["player_points"] == 2.8
    assert build.DISPERSION["basketball_wnba"]["player_points"] == 2.0 and build.DISPERSION["basketball_ncaab"]["player_points_rebounds_assists"] == 2.5
    wide, old = build.p_over("player_points", 20, 26.5, "basketball_nba"), build.p_over("player_points", 20, 26.5, "basketball_wnba")
    assert wide > old
    assert abs(build.p_over("player_points", 20, 26.5, "basketball_nba", inplay=True) - old) < 1e-12
    assert abs(build.p_over("player_steals", 2, 2.5, "basketball_nba", inplay=True) - build.p_over("player_steals", 2, 2.5, "basketball_nba")) < 1e-12


def test_nba_assists_market_shape():
    # Nov 22: NBA assists priced from the main line use k 1.2; the model, in-play and WNBA / NCAAB keep 1.5
    assert build.DISPERSION["basketball_nba"]["player_assists"] == 1.2
    assert build.DISPERSION["basketball_wnba"]["player_assists"] == 1.5
    mkt = build.p_over("player_assists", 5, 8.5, "basketball_nba")
    old = build.p_over("player_assists", 5, 8.5, "basketball_wnba")
    assert mkt < old
    assert abs(build.p_over("player_assists", 5, 8.5, "basketball_nba", model=True) - old) < 1e-12
    assert abs(build.p_over("player_assists", 5, 8.5, "basketball_nba", inplay=True) - old) < 1e-12


def test_nba_short_nights():
    # Dec 19: NBA ladders priced from the main line allow for a short night; p_over itself (model, in-play, WNBA, NHL) is unchanged
    sp, mk = "basketball_nba", "player_points"
    ms = build.short_mean(mk, 24.5, 0.5, sp)
    assert abs(build.p_over_short(mk, ms, 24.5, sp) - 0.5) < 1e-4                     # the main line keeps its fair
    plain = lambda pt: build.p_over(mk, build.mean_from_line(mk, 24.5, 0.5, sp), pt, sp)
    assert build.p_from_main(mk, 24.5, 0.5, 9.5, sp) < plain(9.5) - 0.015             # low rungs: the Over comes down
    ladder = [build.p_from_main(mk, 24.5, 0.5, x, sp) for x in (4.5, 9.5, 14.5, 15, 19.5, 24.5, 29.5, 39.5)]
    assert all(a > b for a, b in zip(ladder, ladder[1:])) and 0 < ladder[-1] and ladder[0] < 1
    for f0 in (0.03, 0.3, 0.9, 0.97):                                                 # lopsided mains still solve
        assert abs(build.p_over_short(mk, build.short_mean(mk, 12.5, f0, sp), 12.5, sp) - f0) < 1e-3
    assert build.short_mean("player_steals", 1.5, 0.5, sp) is None and build.short_mean(mk, 12.5, 0.5, "basketball_wnba") is None
    assert build.p_from_main("player_shots_on_goal", 2.5, 0.5, 3.5, "icehockey_nhl") == build.p_over(
        "player_shots_on_goal", build.mean_from_line("player_shots_on_goal", 2.5, 0.5, "icehockey_nhl"), 3.5, "icehockey_nhl")
    q = lambda n, pr, pt: {"name": n, "description": "X Y", "price": pr, "point": pt}
    ev = {"id": "g9", "sport_key": sp, "commence_time": T, "home_team": "H", "away_team": "A", "bookmakers": [
        bm("pinnacle", {mk: [q("Over", 1.9, 24.5), q("Under", 1.9, 24.5)]}), bm("draftkings", {mk: [q("Over", 1.9, 24.5), q("Under", 1.9, 24.5)]}),
        bm("fanduel", {mk + "_alternate": [q("Over", 1.05, 9.5)]})]}
    rows = {r["point"]: r for r in build.build_props(ev, "NBA")[mk]["rows"]}
    live = {r["point"]: r for r in build.build_props(ev, "NBA", live=True)[mk]["rows"]}
    assert abs(rows[9.5]["fair"]["Over"] - build.p_from_main(mk, 24.5, 0.5, 9.5, sp)) < 1e-3 and rows[9.5]["meanS"] > rows[9.5]["mean"]
    assert abs(live[9.5]["fair"]["Over"] - plain(9.5)) < 1e-3 and "meanS" not in live[9.5] and live[9.5]["mean"] == rows[9.5]["mean"]


def test_ncaab_short_nights():
    # Dec 21: NCAAB ladders take the NBA's short-night shape; mean, p_over and in-play keep the old one; WNBA is unchanged
    sp, mk = "basketball_ncaab", "player_points"
    assert build.p_from_main(mk, 14.5, 0.5, 6.5, sp) == build.p_over_short(mk, build.short_mean(mk, 14.5, 0.5, "basketball_nba",
                                                                           build.mean_from_line(mk, 14.5, 0.5, sp)), 6.5, "basketball_nba")
    assert build.p_from_main(mk, 14.5, 0.5, 6.5, sp) < build.p_over(mk, build.mean_from_line(mk, 14.5, 0.5, sp), 6.5, sp) - 0.03
    assert build.DISPERSION[sp][mk] == 2.0 and build.short_mean(mk, 14.5, 0.5, "basketball_wnba") is None
    q = lambda n, pr, pt: {"name": n, "description": "X Y", "price": pr, "point": pt}
    ev = {"id": "g8", "sport_key": sp, "commence_time": T, "home_team": "H", "away_team": "A", "bookmakers": [
        bm("pinnacle", {mk: [q("Over", 1.9, 14.5), q("Under", 1.9, 14.5)]}), bm("draftkings", {mk: [q("Over", 1.9, 14.5), q("Under", 1.9, 14.5)]}),
        bm("fanduel", {mk + "_alternate": [q("Over", 1.05, 6.5)]})]}
    rows = {r["point"]: r for r in build.build_props(ev, "NCAAB")[mk]["rows"]}
    live = {r["point"]: r for r in build.build_props(ev, "NCAAB", live=True)[mk]["rows"]}
    assert abs(rows[6.5]["fair"]["Over"] - build.p_from_main(mk, 14.5, 0.5, 6.5, sp)) < 1e-3 and rows[6.5]["meanS"] > rows[6.5]["mean"]
    assert "meanS" not in live[6.5] and live[6.5]["mean"] == rows[6.5]["mean"] and live[6.5]["fair"]["Over"] > rows[6.5]["fair"]["Over"] + 0.03


def test_nba_rebounds_market_vs_model_shape():
    # Nov 7: market pricing of NBA rebounds (from the sharp mean) is narrower (1.3); the stat model, in-play and WNBA keep 1.5
    assert build.DISPERSION["basketball_nba"]["player_rebounds"] == 1.3
    assert build.DISPERSION["basketball_wnba"]["player_rebounds"] == 1.5
    mkt = build.p_over("player_rebounds", 8, 11.5, "basketball_nba")
    mdl = build.p_over("player_rebounds", 8, 11.5, "basketball_nba", model=True)
    old = build.p_over("player_rebounds", 8, 11.5, "basketball_wnba")
    assert mkt < mdl and abs(mdl - old) < 1e-12
    assert abs(build.p_over("player_rebounds", 8, 11.5, "basketball_nba", inplay=True) - old) < 1e-12
    assert abs(build.p_over("player_points", 20, 26.5, "basketball_nba", model=True) - build.p_over("player_points", 20, 26.5, "basketball_nba")) < 1e-12


def test_fairadj_gate_needs_applied_shifts():
    # a sport scored only on days before any shift was fit must not pass the gate on float noise (UEL, Nov 7)
    import fairadj
    live = [{"d": "2026-11-05", "g": "soccer_x|line|totals", "f": 0.3 + 0.004 * i, "y": float(i % 2), "gid": f"g{i % 8}"} for i in range(120)]
    import tempfile, json
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "track", "graded"))
    with open(os.path.join(d, "track", "graded", "soccer_x.jsonl"), "w") as fh:
        for r in live:
            fh.write(json.dumps(r) + "\n")
    res = fairadj.compute(d, log=lambda *a: None)
    assert not res["shifts"] and not any(e["on"] for e in res["eval"].values())


def test_fairadj_market_gate():
    # Nov 24: one market can turn its shift on alone (t >= MARKET_T, 100+ games) while its sport|kind stays off
    import fairadj, tempfile, json, random
    rnd = random.Random(7)
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "track", "graded"))
    with open(os.path.join(d, "track", "graded", "basketball_x.jsonl"), "w") as fh:
        for day in range(1, 21):
            for gm in range(8):
                gid = f"g{day}-{gm}"
                for j in range(4):      # Yes priced at 0.20, hits 0.12
                    fh.write(json.dumps({"d": f"2026-11-{day:02d}", "g": "basketball_x|prop|player_dd", "f": 0.2, "y": float(rnd.random() < 0.12), "gid": gid}) + "\n")
                for j in range(4):      # a fair market next to it
                    fh.write(json.dumps({"d": f"2026-11-{day:02d}", "g": "basketball_x|prop|player_pts", "f": 0.5, "y": float(rnd.random() < 0.5), "gid": gid}) + "\n")
    res = fairadj.compute(d, log=lambda *a: None)
    assert res["evalMarket"]["basketball_x|prop|player_dd"]["on"]
    assert "basketball_x|prop|player_dd" in res["shifts"] and res["shifts"]["basketball_x|prop|player_dd"] < 0
    assert "basketball_x|prop|player_pts" not in res["shifts"] and "basketball_x|prop|*" not in res["shifts"]


def test_suspended_tennis_is_not_final():
    import finals, json, tempfile
    from datetime import datetime, timezone
    now = datetime(2026, 11, 6, 20, 0, tzinfo=timezone.utc)
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "finals"))
    day = "2026-11-05"
    susp = {"tennis": True, "home": {"name": "A B", "winner": False, "score": 1}, "away": {"name": "C D", "winner": False, "score": 0}}
    wo = {"tennis": True, "home": {"name": "E F", "winner": False, "score": 0}, "away": {"name": "G H", "winner": True, "score": 0}}
    json.dump({"tennis_atp_x|1": susp, "tennis_atp_x|2": wo}, open(os.path.join(d, "finals", f"{day}.json"), "w"))
    json.dump({"v": 2, "at": now.isoformat(), "done": {f"tennis/atp|{day}": True}}, open(os.path.join(d, "finals", "state.json"), "w"))
    out = finals.collect(d, [], [], now, log=lambda *a: None)
    assert "tennis_atp_x|1" not in out and "tennis_atp_x|2" in out
    assert not json.load(open(os.path.join(d, "finals", "state.json"))).get("done", {}).get(f"tennis/atp|{day}")


def test_final_waits_for_its_score():
    """Dec 21 audit: ESPN said "Final/OT" with the overtime goal not yet in the score (3-3), and the tie was kept"""
    import finals, json, tempfile
    from datetime import datetime, timezone
    now = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc)
    def comp(h, a, state="post", detail="Final/OT"):
        return {"status": {"type": {"state": state, "shortDetail": detail, "name": "STATUS_FINAL"}},
                "competitors": [{"homeAway": "home", "score": str(h), "team": {"displayName": "Home Club", "abbreviation": "HOM"}},
                                {"homeAway": "away", "score": str(a), "team": {"displayName": "Away Club", "abbreviation": "AWY"}}]}
    board, summ, calls = [comp(3, 3)], [comp(3, 3)], []
    def get(url):
        if "scoreboard" in url:
            return {"events": [{"id": "9", "date": "2026-12-21T00:00Z", "competitions": [board[0]]}]} if "20261220" in url else {"events": []}
        calls.append(url)
        return {"header": {"competitions": [summ[min(len(calls), len(summ)) - 1]]}}
    old, slp = finals.LV._get, finals.time.sleep
    finals.LV._get, finals.time.sleep = get, lambda s: None
    quiet = lambda *a: None
    try:
        d = tempfile.mkdtemp()
        st = lambda: json.load(open(os.path.join(d, "finals", "state.json")))
        assert finals.collect(d, ["icehockey_nhl"], [], now, log=quiet) == {} and "at" not in st()       # level: left for the next run
        calls.clear(); summ[:] = [comp(3, 3), comp(4, 3)]; board[0] = comp(4, 3)
        out = finals.collect(d, ["icehockey_nhl"], [], now, log=quiet)                                    # settles on the re-read
        assert out["icehockey_nhl|9"]["home"]["score"] == 4 and "at" in st()
        # one kept level by the old code is dropped and read again
        fn = os.path.join(d, "finals", "2026-12-20.json")
        x = json.load(open(fn)); x["icehockey_nhl|9"]["home"]["score"] = 3; json.dump(x, open(fn, "w"))
        assert finals.collect(d, ["icehockey_nhl"], [], now, log=quiet)["icehockey_nhl|9"]["home"]["score"] == 4
        doc = lambda sport, h, a, status, when="2026-12-21T00:00:00Z": {"sport": sport, "commence": when, "status": status, "home": {"score": h}, "away": {"score": a}}
        assert not finals._level(doc("soccer_epl", 2.0, 2.0, "FT"), now)
        assert finals._level(doc("americanfootball_nfl", 13.0, 13.0, "Final/OT"), now)                    # 3 h in: maybe a lagging score
        assert not finals._level(doc("americanfootball_nfl", 13.0, 13.0, "Final/OT", "2026-12-20T18:00:00Z"), now)
        d1 = doc("basketball_nba", 95.0, 103.0, "End of 4th")
        ev = {"competitions": [comp(95, 103)]}
        assert finals._lagging(ev, {"header": {"competitions": [comp(95, 103, "in", "End of 4th")]}}, d1, now)
        assert finals._lagging(ev, {"header": {"competitions": [comp(95, 101)]}}, dict(d1, away={"score": 101.0}), now)
        assert not finals._lagging(ev, {"header": {"competitions": [comp(95, 103)]}}, d1, now)
    finally:
        finals.LV._get, finals.time.sleep = old, slp


def test_tennis_replaced_match_is_void():
    import ledger, json, tempfile
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "track", "open"))
    snap = {"id": "tw1", "sport": "tennis_wta_finals", "commence": "2026-11-13T20:00:00Z", "home": "Mirra Andreeva",
            "away": "Karolina Muchova", "rows": []}
    json.dump(snap, open(os.path.join(d, "track", "open", "tw1.json"), "w"))
    alt = {"gameId": "tw2", "sport": "tennis_wta_finals", "status": "Final", "commence": "2026-11-13T20:10:00Z",
           "home": {"name": "Mirra Andreeva", "score": 2}, "away": {"name": "Diana Shnaider", "score": 0}}
    leg = {"gameId": "tw1", "market": "h2h", "side": "Karolina Muchova"}
    g = ledger.grade_leg(d, leg, {"tw2": alt})
    assert g and g.get("void") and g["y"] is None                       # Muchova withdrew; an alternate played Andreeva
    other = dict(alt, home={"name": "Aryna Sabalenka", "score": 2})
    assert ledger.grade_leg(d, leg, {"tw2": other}) is None             # neither player: no evidence, stays open


def test_period_lines_grade_from_line_score():
    import ledger, json, tempfile
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "track", "open"))
    snap = {"id": "pg1", "sport": "basketball_nba", "commence": "2026-11-06T03:10:00Z", "home": "Home Team", "away": "Away Team", "rows": []}
    json.dump(snap, open(os.path.join(d, "track", "open", "pg1.json"), "w"))
    fin = {"pg1": {"gameId": "pg1", "home": {"name": "Away Team", "score": 104, "line": ["29", "24", "23", "28"]},
                   "away": {"name": "Home Team", "score": 119, "line": ["26", "27", "38", "28"]}}}      # ESPN lists them the other way
    g = lambda mk, side, pt=None: ledger.grade_leg(d, {"gameId": "pg1", "market": mk, "side": side, "point": pt}, fin)
    assert g("alternate_totals_q2", "Under", 53.5)["y"] == 1.0          # 27 + 24 = 51
    assert g("totals_q3", "Over", 63.5)["y"] == 0.0                     # 38 + 23 = 61
    assert g("spreads_h2", "Home Team", -6.5)["y"] == 1.0              # 66 - 51
    assert g("spreads_q1", "Away Team", -3.5)["y"] == 0.0              # won the 1Q by 3 (29-26)
    assert g("h2h_q4", "Home Team")["y"] is None                        # 28-28: two-way period line pushes
    assert g("h2h_3_way_h1", "Draw")["y"] == 1.0 and g("h2h_3_way_h1", "Home Team")["y"] == 0.0     # 53-53
    fin["pg1"]["home"]["line"].append("10"); fin["pg1"]["away"]["line"].append("8")
    assert g("totals_q4", "Over", 50.5) is None and g("totals_h2", "Over", 100.5) is None      # overtime: house rules differ
    assert g("totals_h1", "Over", 100.5)["y"] == 1.0


def test_soccer_moneyline_is_three_way():
    """soccer h2h is 3-way over 90 minutes: a draw loses both teams' sides and wins Draw (graded as a push until Dec 21)"""
    import ledger, json, tempfile
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "track", "open"))
    snap = {"id": "sc1", "sport": "soccer_epl", "commence": "2026-11-06T20:00:00Z", "home": "Home Town", "away": "Away City", "rows": []}
    json.dump(snap, open(os.path.join(d, "track", "open", "sc1.json"), "w"))

    def g(hl, al, mk, side, pt=None):
        ledger._res_cache.clear()
        fin = {"sc1": {"gameId": "sc1", "status": "FT", "home": {"name": "Home Town", "score": sum(hl[:4]), "line": [str(x) for x in hl]},
                       "away": {"name": "Away City", "score": sum(al[:4]), "line": [str(x) for x in al]}}}
        r = ledger.grade_leg(d, {"gameId": "sc1", "market": mk, "side": side, "point": pt}, fin)
        return r and r["y"]
    assert [g([1, 1], [2, 0], "h2h", x) for x in ("Home Town", "Away City", "Draw")] == [0.0, 0.0, 1.0]
    assert [g([0, 0], [1, 0], "h2h", x) for x in ("Home Town", "Away City", "Draw")] == [0.0, 1.0, 0.0]
    assert [g([2, 0], [1, 0], "h2h", x) for x in ("Home Town", "Away City", "Draw")] == [1.0, 0.0, 0.0]
    # extra time and penalties don't count: 1-1 after 90 minutes, 2-1 after extra time
    assert [g([1, 0, 1, 0], [0, 1, 0, 0], "h2h", x) for x in ("Home Town", "Draw")] == [0.0, 1.0]
    assert g([1, 0, 1, 0], [0, 1, 0, 0], "totals", "Under", 2.5) == 1.0
    assert g([1, 0], [0, 1], "spreads", "Away City", 0.0) is None          # a handicap still pushes on its number
    assert g([0], [0], "h2h", "Draw") is None                              # suspended at the half: not a result


def test_finals_match_neutral_and_loose_names():
    import finals
    from datetime import datetime, timezone
    when = datetime(2026, 11, 7, 0, 0, tzinfo=timezone.utc)
    snaps = [{"id": "g1", "sport": "basketball_ncaab", "home": "Saint Louis Billikens", "away": "Missouri Tigers", "ha": "SLU", "aa": "MIZ",
              "commence": "2026-11-07T00:00:00Z", "rows": []},
             {"id": "g2", "sport": "basketball_ncaab", "home": "Florida Int'l Golden Panthers", "away": "West Florida Argonauts", "ha": None,
              "aa": "UWF", "commence": "2026-11-07T00:00:00Z", "rows": []},
             {"id": "g3", "sport": "basketball_ncaab", "home": "Florida Gators", "away": "Duke Blue Devils", "ha": "FLA", "aa": "DUKE",
              "commence": "2026-11-07T00:00:00Z", "rows": []}]
    m = lambda h, a: finals._match(snaps, [], "basketball_ncaab", h, a, when)
    gid, _, sw = m({"name": "Missouri Tigers", "abbr": "MIZ"}, {"name": "Saint Louis Billikens", "abbr": "SLU"})
    assert gid == "g1" and sw                                       # neutral site: ESPN's home team is the books' away team
    gid, _, sw = m({"name": "Florida International Panthers", "abbr": "FIU"}, {"name": "West Florida Argonauts", "abbr": "UWF"})
    assert gid == "g2" and not sw                                   # one team exact, the other a name our refs can't resolve
    assert m({"name": "Florida State Seminoles", "abbr": "FSU"}, {"name": "Duke Blue Devils", "abbr": "DUKE"})[0] is None     # FLA != FSU
    assert m({"name": "Kentucky Wildcats", "abbr": "UK"}, {"name": "Texas Longhorns", "abbr": "TEX"})[0] is None
    doc = finals._swap({"home": {"name": "Missouri Tigers", "score": 84}, "away": {"name": "Saint Louis Billikens", "score": 90},
                        "teamStats": [{"k": "FG", "h": "30", "a": "33"}]})
    assert doc["home"]["score"] == 90 and doc["teamStats"][0] == {"k": "FG", "h": "33", "a": "30"}


def test_back_to_back_same_teams_use_this_nights_box():
    import tempfile, json as J
    import tracker as T
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "stats", "nba", "2026-27"))
    g = lambda when, reb: {"id": "x", "date": when, "home": {"abbr": "POR", "score": 120.0}, "away": {"abbr": "OKC", "score": 100.0},
                           "players": [{"name": "Toumani Camara", "rebounds": reb}]}
    J.dump({"games": [g("2026-11-11T03:00Z", 3.0)]}, open(os.path.join(d, "stats", "nba", "2026-27", "2026-11-10.json"), "w"))
    snap = {"id": "g2", "sport": "basketball_nba", "home": "Portland Trail Blazers", "away": "Oklahoma City Thunder", "ha": "POR",
            "aa": "OKC", "commence": "2026-11-12T03:10:00Z"}
    assert T._espn_game(d, snap) is None                            # the night before's box is not tonight's (falls back to ESPN)
    J.dump({"games": [g("2026-11-12T03:00Z", 5.0)]}, open(os.path.join(d, "stats", "nba", "2026-27", "2026-11-11.json"), "w"))
    res = T._espn_game(d, snap)
    assert res and list(res["players"].values())[0]["rebounds"] == 5.0
    assert T._espn_game(d, dict(snap, commence="2026-11-11T03:10:00Z"))["hs"] == 120.0   # the first game still finds its own box


def test_tennis_spreads_and_totals_grade_in_games():
    import ledger
    snap = {"id": "t1", "sport": "tennis_wta", "home": "Elina Svitolina", "away": "Karolina Muchova"}
    f = {"status": "Final", "home": {"name": "Karolina Muchova", "line": [6, 2, 2]}, "away": {"name": "Elina Svitolina", "line": [3, 6, 6]}}
    assert ledger._tennis_games(snap, f) == {"hs": 15.0, "as": 10.0, "players": {}}     # swapped to our home player
    assert ledger._tennis_games(snap, dict(f, status="Retired")) is None
    assert ledger._tennis_games(snap, dict(f, home={"name": "Karolina Muchova", "line": [6]}, away={"name": "Elina Svitolina", "line": [3]})) is None


def test_model_abstains_without_a_projection_for_the_stat():
    import matchup
    qb = {"name": "Starting Passer", "proj": {"att": 33.0, "pass_yds": 240.0, "rush_yds": 12.0}}
    backup = {"name": "Other Passer", "proj": {"rush_yds": 9.0, "rec_yds": 0.0}}     # the model doesn't have him as the passer
    sides = {"home": {"players": [qb, backup]}, "away": {"players": []}}
    docs = [{"market": "player_pass_yds", "rows": [{"player": "Starting Passer", "point": 235.5}, {"player": "Other Passer", "point": 195.5}]},
            {"market": "player_pass_rush_yds", "rows": [{"player": "Other Passer", "point": 210.5}]}]
    matchup._stamp_props(docs, sides, {"player_pass_yds": ["pass_yds"], "player_pass_rush_yds": ["pass_yds", "rush_yds"]}, "americanfootball_nfl")
    assert docs[0]["rows"][0]["model"]["mean"] == 240.0
    assert "model" not in docs[0]["rows"][1] and "model" not in docs[1]["rows"][0]     # no stat projection is not a projection of 0


def test_nba_props_abstain_outside_the_rotation():
    import matchup
    import model_nba
    starter = {"name": "Rotation Guard", "proj": {"pts": 18.0}, "projMin": 32.0}
    bench = {"name": "Deep Bench", "proj": {"pts": 0.7}, "projMin": 2.2, "benchOnly": True}
    sides = {"home": {"players": [starter, bench]}, "away": {"players": []}}
    docs = [{"market": "player_points", "rows": [{"player": "Rotation Guard", "point": 17.5}, {"player": "Deep Bench", "point": 8.5}]}]
    matchup._stamp_props(docs, sides, {"player_points": ["pts"]}, "basketball_nba")
    assert docs[0]["rows"][0]["model"]["mean"] == 18.0
    assert "model" not in docs[0]["rows"][1]          # the books price him as a rotation player; our minutes model doesn't
    assert model_nba.NBA.ROT_MIN == 10


def test_live_tennis_games():
    import live as LV
    st = {"players": [{"name": "Al Pha", "sets": [6, 2], "serving": True}, {"name": "Be Ta", "sets": [3, 1]}], "bestOf": 3}
    pj = LV.project_tennis(st, "Al Pha", 0.6)
    assert pj["gamesWon"] == [8, 4] and abs(sum(q for a, b, q in pj["gdist"]) - 1) < 1e-3
    assert all(a + b >= 16 for a, b, q in pj["gdist"])        # 9 + 3 games already played, at least 4 more to finish
    f = LV.line_probs("tennis_atp_finals", {"home": "Al Pha", "away": "Be Ta"}, pj)
    sp, tt = f({"market": "spreads", "point": -3.5}), f({"market": "totals", "point": 21.5})
    assert 0.5 < sp["Al Pha"] < 1 and abs(sp["Al Pha"] + sp["Be Ta"] - 1) < 1e-9
    assert 0 < tt["Over"] < 1 and f({"market": "h2h"})["Al Pha"] > 0.6


def test_flex_entry_pays_by_hits():
    import ledger as LG
    fx = {"6": 24.6, "5": 1.4}
    g = lambda ys: [{"y": y} for y in ys]
    assert LG.flex_result(fx, g([1] * 6)) == ("won", 24.6)
    assert LG.flex_result(fx, g([1] * 5 + [0])) == ("won", 1.4)
    assert LG.flex_result(fx, g([1] * 4 + [0, 0])) == ("lost", 0.0)
    assert LG.flex_result(fx, g([1] * 5 + [None])) is None      # a void leg re-tables the entry: left for Vince


def test_calibration_near_far_alt_strata():
    """alt rows use the near (fair 0.2-0.4 / 0.6-0.8) or far (< 0.2 / > 0.8) fit when there is one, else the alt chain (Nov 26)"""
    import tracker as T
    sig = lambda z: 1 / (1 + 2.718281828459045 ** -z)
    pr = {"basketball_nba|prop|player_points": {"a": 0, "b": 1, "w": 0, "main": {"a": 0.1, "b": 1},
                                                  "alt": {"a": 0.2, "b": 1}, "far": {"a": 0.3, "b": 1}},
          "basketball_nba|prop|*": {"a": 0, "b": 1, "w": 0, "near": {"a": 0.4, "b": 1}}}
    g = "basketball_nba|prop|player_points"
    assert abs(T._cal(pr, g, 0.5, 0.55) - sig(0.1)) < 1e-9        # main
    assert abs(T._cal(pr, g, 0.5, 0.9) - sig(0.3)) < 1e-9         # far: the group's far fit
    assert abs(T._cal(pr, g, 0.5, 0.3) - sig(0.4)) < 1e-9         # near: no group fit, the pooled near fit
    pr["basketball_nba|prop|*"].pop("near")
    assert abs(T._cal(pr, g, 0.5, 0.3) - sig(0.2)) < 1e-9         # no near fit anywhere: the alt fit as before
    assert [T._stratum3(f) for f in (0.5, 0.65, 0.85, 0.1)] == ["main", "near", "far", "far"]


def test_calibration_skips_abstain_rows():
    """live NFL / NBA prop rows the current model would abstain on stay out of the calibration fit (Dec 1)"""
    import tracker as T
    r = {"d": "2026-11-08", "g": "americanfootball_nfl|prop|player_pass_yds", "p": 0.0001, "f": 0.5, "y": 1,
         "x": {"md": 1.0, "mm": 230.0}}
    assert T._abstain_row(r, "americanfootball_nfl", False)
    assert not T._abstain_row(r, "americanfootball_nfl", True)                       # backtest rows stay
    assert not T._abstain_row(dict(r, x={"md": 210.0, "mm": 230.0}), "americanfootball_nfl", False)
    assert not T._abstain_row(dict(r, g="icehockey_nhl|prop|player_points"), "icehockey_nhl", False)
    old = {"d": "2026-11-02", "g": "americanfootball_nfl|prop|player_pass_attempts", "p": 0.0001, "f": 0.5, "y": 1}
    assert T._abstain_row(old, "americanfootball_nfl", False)                        # no features: ladder test
    assert not T._abstain_row(dict(old, p=0.3), "americanfootball_nfl", False)
    assert not T._abstain_row(dict(old, d="2026-11-20"), "americanfootball_nfl", False)
    assert not T._abstain_row({"g": "basketball_nba|line|h2h", "p": 0.01, "f": 0.5, "x": {"md": 0, "mm": 5}},
                              "basketball_nba", False)


def test_first_period_window_closing_holds_handover():
    """a 1Q leg in the last minutes of the quarter flags window_closing (the watcher holds its handover); the break
    reading clears it and locks exact"""
    import tempfile
    import livebets as LBm
    saved = (LBm.LV.box, LBm._index, LBm.R.find_player, LBm.stat, LBm.resolve)
    d = tempfile.mkdtemp()
    try:
        LBm.LV.box = lambda sport, eid: ({"x": 1}, None)
        LBm._index = lambda data_dir: ({}, None)
        LBm.R.find_player = lambda bx, name, team=None: {"n": name}
        LBm.stat = lambda sport, market, p: 30.0
        LBm.resolve = lambda leg, data_dir: leg
        LBm.CLOSING.clear()
        leg = {"k#0": {"gameId": "g1", "market": "player_rush_yds_q1", "side": "Over", "point": 14.5, "player": "A B"}}
        sp = "americanfootball_nfl"
        LBm.compute(d, sp, "g1", {"espnId": "1", "period": 1, "clock": "9:12"}, leg)
        assert not LBm.window_closing()
        LBm.compute(d, sp, "g1", {"espnId": "1", "period": 1, "clock": "2:40"}, leg)
        assert LBm.window_closing()
        LBm.compute(d, sp, "g1", {"espnId": "1", "period": 1, "clock": "0:00", "detail": "End of 1st Quarter"}, leg)
        assert not LBm.window_closing()
        assert LBm.period_lock(d, "g1", "player_rush_yds_q1", "A B")["exact"] is True
    finally:
        LBm.LV.box, LBm._index, LBm.R.find_player, LBm.stat, LBm.resolve = saved
        LBm.CLOSING.clear()


def test_grade_bets_reads_only_when_due():
    import ledger, tempfile
    from datetime import datetime, timedelta, timezone
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "latest"))
    t0 = datetime(2026, 11, 28, 2, 0, tzinfo=timezone.utc)
    assert ledger._grade_due(d, {}, t0)                                   # no state yet: read
    ledger._grade_mark(d, {"g1": True, "g2": True}, {"g2": {}}, t0)       # g2 was final at the read (a stuck leg)
    assert not ledger._grade_due(d, {"g2": {}}, t0 + timedelta(minutes=5))
    assert ledger._grade_due(d, {"g1": {}, "g2": {}}, t0 + timedelta(minutes=5))   # g1 just went final
    assert not ledger._grade_due(d, {"g9": {}}, t0 + timedelta(minutes=5))         # no pending bet on g9
    assert ledger._grade_due(d, {}, t0 + timedelta(minutes=ledger.GRADE_EVERY_MIN))


def test_opp_verify_rechecks_live():
    import oppverify as V
    from datetime import datetime, timezone
    now = datetime(2026, 11, 29, 20, 0, tzinfo=timezone.utc)
    o = {"kind": "arb", "key": "k1", "gameId": "g1", "player": "A Player", "market": "player_reception_yds", "profit": 0.02, "score": 0.02,
         "why": ["seen on one pull so far"], "legs": [
             {"book": "novig", "name": "Novig", "market": "player_reception_yds", "side": "Over", "point": 49.5, "dec": 2.1, "am": 110},
             {"book": "bovada", "name": "Bovada", "market": "player_reception_yds", "side": "Under", "point": 49.5, "dec": 2.0, "am": 100}],
         "stakes": [0.49, 0.51]}
    def pay(over, under):
        return {"bookmakers": [
            {"key": "novig", "markets": [{"key": "player_reception_yds", "last_update": "2026-11-29T19:59:30Z", "outcomes": [
                {"name": "Over", "description": "A Player", "point": 49.5, "price": over, "bet_limit": 300}]}]},
            {"key": "bovada", "markets": [{"key": "player_reception_yds_alternate", "last_update": "2026-11-29T19:59:00Z", "outcomes": [
                {"name": "Under", "description": "A Player", "point": 49.5, "price": under}]}]}]}
    class Api:
        used_run = 0
        def __init__(self, p): self.p = p
        def event_odds(self, *a, **k):
            self.used_run += 1
            return self.p
    import tempfile, os
    d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "latest"))
    a = dict(o, legs=[dict(l) for l in o["legs"]], why=list(o["why"]))
    V.run([a], {"g1": "americanfootball_nfl"}, d, now, api=Api(pay(2.1, 2.0)))
    assert a["verified"]["ok"] and a["confirmed"] and a["legs"][0]["avail"] == 300, a
    b = dict(o, key="k2", legs=[dict(l) for l in o["legs"]], why=list(o["why"]))
    V.run([b], {"g1": "americanfootball_nfl"}, d, now, api=Api(pay(1.9, 1.95)))
    assert not b["verified"]["ok"] and not b["confirmed"] and "moved" in b["verified"]["why"], b["verified"]
    c = dict(o, key="k3", legs=[dict(l) for l in o["legs"]], why=list(o["why"]), suspect=True)
    assert V.candidates([c]) == []


def test_opp_verify_reads_bovada_own_page():
    # Dec 25 (Vince: "the bovada rechecks aren't accurate ... off by a decent chunk"): the feed's copy of a Bovada price can
    # lag Bovada by minutes while saying it was just read. The full run's re-check now prices a Bovada leg from Bovada's
    # own page (by its outcome id) and says which it used
    import oppverify as V, config as C2
    from datetime import datetime, timezone
    import tempfile, os, json
    now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    assert C2.venue_ids({"bsid": "111", "kt": "T:yes"}) == {"kt": "T:yes", "bsid": "111"}          # the id rides on arb legs
    link = "https://www.bovada.lv/sports/football/nfl/a-b-202612251300"
    o = {"kind": "arb", "key": "k1", "gameId": "g1", "player": "A Player", "market": "player_reception_yds", "profit": 0.025, "score": 0.025,
         "why": ["seen on one pull so far"], "legs": [
             {"book": "novig", "name": "Novig", "exch": True, "market": "player_reception_yds", "side": "Over", "point": 49.5, "dec": 2.1, "am": 110},
             {"book": "bovada", "name": "Bovada", "exch": False, "market": "player_reception_yds", "side": "Under", "point": 49.5, "dec": 2.0,
              "am": 100, "bsid": "111", "vl": link, "bookAge": 3.0}],
         "stakes": [0.49, 0.51]}
    def pay(under):
        return {"bookmakers": [
            {"key": "novig", "markets": [{"key": "player_reception_yds", "last_update": "2026-12-25T11:59:30Z", "outcomes": [
                {"name": "Over", "description": "A Player", "point": 49.5, "price": 2.1, "bet_limit": 300}]}]},
            {"key": "bovada", "markets": [{"key": "player_reception_yds", "last_update": "2026-12-25T11:59:40Z", "outcomes": [
                {"name": "Under", "description": "A Player", "point": 49.5, "price": under}]}]}]}
    class Api:
        used_run = 0
        def __init__(self, p): self.p = p
        def event_odds(self, *a, **k):
            self.used_run += 1
            return self.p
    def fresh(k):
        return dict(o, key=k, legs=[dict(l) for l in o["legs"]], why=list(o["why"]))
    d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "latest"))
    calls = []
    def page(outs):
        def read(l, cache=None):
            calls.append(l)
            return outs
        return read
    # 1. the feed still says even money, Bovada's page says -125: failed on the page, no credit spent, and it says where from
    a, api = fresh("k1"), Api(pay(2.0))
    V.run([a], {"g1": "americanfootball_nfl"}, d, now, api=api, page=page({"111": {"dec": 1.8, "am": "-125", "pt": 49.5}}))
    v = a["verified"]
    assert not v["ok"] and v["src"] == "page" and api.used_run == 0 and not a["confirmed"], v
    assert "Bovada now -125" in v["why"] and "own page" in v["why"], v["why"]
    # 2. the feed's copy is the stale one the other way (says 1.9, the page says 2.0): the page wins, the leg says own
    b, api = fresh("k2"), Api(pay(1.9))
    V.run([b], {"g1": "americanfootball_nfl"}, d, now, api=api, page=page({"111": {"dec": 2.0, "am": "+100", "pt": None}}))
    assert b["verified"]["ok"] and b["confirmed"] and b["legs"][1].get("own") is True and b["legs"][1]["bookAge"] == 0, b["verified"]
    assert b["verified"]["legs"][1]["own"] is True and not b["verified"]["legs"][0].get("own")
    # 3. the same outcome id at another number: the line moved, this bet is gone
    c, api = fresh("k3"), Api(pay(2.0))
    V.run([c], {"g1": "americanfootball_nfl"}, d, now, api=api, page=page({"111": {"dec": 2.0, "am": "+100", "pt": 51.5}}))
    assert not c["verified"]["ok"] and "moved its line to 51.5" in c["verified"]["why"] and api.used_run == 0
    # 4. the id is off the page: gone
    e, api = fresh("k4"), Api(pay(2.0))
    V.run([e], {"g1": "americanfootball_nfl"}, d, now, api=api, page=page({"999": {"dec": 2.0}}))
    assert not e["verified"]["ok"] and "no longer lists it" in e["verified"]["why"] and api.used_run == 0
    # 5. the page can't be read from this runner: the feed re-check as before, and the leg is not called own
    f, api = fresh("k5"), Api(pay(2.0))
    V.run([f], {"g1": "americanfootball_nfl"}, d, now, api=api, page=page(None))
    assert f["verified"]["ok"] and not f["legs"][1].get("own") and api.used_run == 1
    # 6. switched off (cfg bovadaDirect false): the page is never asked
    n0 = len(calls)
    g, api = fresh("k6"), Api(pay(2.0))
    V.run([g], {"g1": "americanfootball_nfl"}, d, now, api=api, page=page({"111": {"dec": 1.5}}), own=False)
    assert g["verified"]["ok"] and len(calls) == n0
    # the day's tally says how often the page and the feed's fresh copy disagreed (case 2: 1 of 1 compared)
    st = json.load(open(os.path.join(d, "latest", "oppverify_state.json")))
    assert st["bv"]["feedN"] == 1 and st["bv"]["feedOff"] == 1 and st["bv"]["boardN"] >= 4 and st["bv"]["boardOff"] >= 1, st["bv"]
    # the alert and the card say which it was
    assert V.age_notes(b["legs"]) == ["Bovada read from its own page."]
    assert V.age_notes(f["legs"]) == []            # a feed price under 5 min old: nothing added, as before


def test_bovada_trace_places_an_outcome_on_the_page():
    # Dec 25: the page read and the feed agreed on a Bovada price Vince's app did not show; the probe now says which market an
    # outcome id sits in and lists every market naming the player
    import bovada as BV
    doc = [{"events": [{"id": "e1", "description": "A @ B", "displayGroups": [
        {"id": "g1", "description": "QB Props", "markets": [
            {"id": "m1", "description": "Total Passing Touchdowns - J Quarterback", "status": "O", "period": {"description": "Game"}, "outcomes": [
                {"id": "10", "description": "Over", "status": "O", "price": {"decimal": "1.61", "american": "-165", "handicap": "1.5"}},
                {"id": "11", "description": "Under", "status": "O", "price": {"decimal": "2.25", "american": "+125", "handicap": "1.5"}}]},
            {"id": "m2", "description": "Alternate Passing Touchdowns - J Quarterback", "status": "S", "outcomes": [
                {"id": "20", "description": "2+", "status": "S", "price": {"decimal": "1.83", "american": "-120"}}]}]}]}]}]
    t = BV.trace(doc, ["20"])
    assert [c.get("description") for c in t["20"]["chain"]] == [None, "A @ B", "QB Props", "Alternate Passing Touchdowns - J Quarterback", "2+"]
    assert t["20"]["chain"][3]["status"] == "S" and t["20"]["price"]["american"] == "-120" and t["20"]["siblings"] == []
    assert BV.trace(doc, ["10"])["10"]["siblings"][0]["description"] == "Under"
    like = BV.markets_like(doc, ["j quarterback"])
    assert [m["market"]["id"] for m in like] == ["m1", "m2"] and like[0]["parent"]["description"] == "QB Props" and len(like[0]["outcomes"]) == 2


def test_policy_dec25_rules():
    # Dec 25 (Vince, from the methods report): a pick'em edge the model is against is held (model against, pick'em: -8.5%,
    # t -2.8, 383 games), and taking on the exchanges needs 5% (takes at 3-5%: -5%, 854 games; 5-10%: +25%, t 2.3)
    import policy as P
    pk = {"edge": 0.06, "pickem": True, "player": "A", "side": "Under", "book": "prizepicks", "supBand": "below"}
    assert P.reason(pk) == "Pick'em line the model is against"
    assert P.reason(dict(pk, supBand="between")) is None and P.reason(dict(pk, supBand=None)) is None      # no model number: not held
    assert P.reason(dict(pk, pickem=False, book="bovada")) is None                 # a sportsbook prop at 5%+ keeps its own rules
    tk = {"edge": 0.04, "player": "A", "side": "Over", "book": "novig", "supBand": "between"}
    assert P.reason(tk) == "Exchange take under 5%"
    assert P.reason(dict(tk, book="kalshi")) == "Exchange take under 5%" and P.reason(dict(tk, book="polymarket_us")) == "Exchange take under 5%"
    assert P.reason(dict(tk, edge=0.05)) is None and P.reason(dict(tk, book="bovada")) is None             # 5%+, or a sportsbook the model backs
    assert P.reason(dict(tk, book="prophetx")) == "Taking at ProphetX"             # the older rule still names it first
    assert P.reason({"edge": 0.04, "book": "novig", "main": True}) == "Exchange take under 5%"             # a game line at an exchange


def test_bovada_leg_says_which_market():
    # Dec 25: Bovada listed "2+ passing touchdowns" at -120 in its Alternate market while its over / under 1.5 was -165; the
    # card said only "Over 1.5", Vince looked at the other market and the re-check looked wrong. A leg read from the page now
    # carries the group, market and outcome names Bovada shows
    import bovada as BV, oppverify as V, arbscan as AS
    doc = [{"events": [{"id": "e1", "description": "A @ B", "displayGroups": [
        {"id": "g1", "description": "Passing Props", "markets": [
            {"id": "m2", "description": "Alternate Passing Touchdowns - J Quarterback (BUF)", "status": "O", "outcomes": [
                {"id": "20", "description": "To Record 2+ Passing Touchdowns", "status": "O", "price": {"decimal": "1.833333", "american": "-120"}}]}]}]}]}]
    outs = BV.outcomes(doc)
    assert outs["20"]["mkt"] == "Alternate Passing Touchdowns - J Quarterback (BUF)" and outs["20"]["grp"] == "Passing Props" and outs["20"]["desc"] == "To Record 2+ Passing Touchdowns"
    q, why = V._own_quote({"book": "bovada", "name": "Bovada", "bsid": "20", "point": 1.5}, outs)
    assert q["own"] and q["bvm"].startswith("Alternate Passing Touchdowns") and q["bvo"] == "To Record 2+ Passing Touchdowns" and q["bvg"] == "Passing Props"
    assert V.where_line({"name": "Bovada", **{k: q[k] for k in ("bvg", "bvm", "bvo")}}) == \
        "On Bovada: Passing Props > Alternate Passing Touchdowns - J Quarterback (BUF) > To Record 2+ Passing Touchdowns"
    assert V.where_line({"name": "Bovada"}) == "" and V.where_line({"name": "Bovada", "bvm": "Total Assists - A (DEN)", "bvo": "Under"}) == "On Bovada: Total Assists - A (DEN) > Under"
    leg = {"book": "bovada", "name": "Bovada", "dec": 1.8, "am": -125}
    V._apply({"kind": "arb", "legs": [leg], "why": []}, {"ok": True, "profit": 0.02, "at": "2026-12-25T12:00:00+00:00", "legs": [q]})
    assert leg["own"] and leg["bvm"] == q["bvm"] and leg["bvo"] == q["bvo"]
    assert AS.where_of(outs["20"]) == {"bvg": "Passing Props", "bvm": "Alternate Passing Touchdowns - J Quarterback (BUF)", "bvo": "To Record 2+ Passing Touchdowns"}
    assert AS.where_of(None) == {} and AS.where_of({"dec": 2.0}) == {}


def test_nfl_qb_carries_from_own_starts():
    import model_nfl
    m = object.__new__(model_nfl.NFL)
    m.lg = {"ypa": 6.8, "cmp": 0.645, "qbCar": 3.8}
    rows = [{"attempts": "30", "passing_yards": "220", "completions": "20", "carries": "8"} for _ in range(10)]
    q = m._qb_rates(rows)
    w = [0.5 ** ((9 - i) / 4) for i in range(10)]
    assert abs(q["qbCar"] - (8 * sum(w) + 3.8 * 2) / (sum(w) + 2)) < 1e-9 and 3.8 < q["qbCar"] < 8
    assert m._qb_rates([{"attempts": "5", "carries": "9"}]) == {}          # no 15+ attempt start: team share path


def test_nhl_goals_from_shrunk_shooting_pct():
    import model_nhl
    def game(pid, pos, toi, sog, g):
        return {"date": "2026-11-01T00:00Z", "players": [{"id": pid, "name": pid, "team": "LA", "pos": pos, "timeOnIce": toi,
                                                          "shotsTotal": sog, "goals": g, "assists": 0}]}
    prior = [game("hot", "C", 20, 3, 1) for _ in range(60)] + [game("d1", "D", 20, 2, 0.1) for _ in range(60)]
    cur = [game("hot", "C", 20, 3, 1) for _ in range(10)]
    m = object.__new__(model_nhl.NHL)
    m.cur, m.prior = cur, prior
    m._players()
    assert abs(m.lg_sh["F"] - 1 / 3) < 1e-9 and abs(m.lg_sh["D"] - 0.05) < 1e-9
    r = m.rates("hot")
    sh = (70 + model_nhl.K_SH * m.lg_sh["F"]) / (210 + model_nhl.K_SH)
    assert abs(r["g"] - r["sog"] * sh) < 1e-12 and abs(r["pts"] - r["g"]) < 1e-12     # no assists: points = goals


def test_nhl_shots_from_attempts_and_fitted_minutes():
    import model_nhl as N
    def game(i, rows):
        return {"date": f"2026-11-{i + 1:02d}T00:00Z", "players": [
            {"id": pid, "name": pid, "team": "LA", "pos": "C", "timeOnIce": toi, "shotsTotal": sog, "shotsMissed": miss, "goals": 0, "assists": 0}
            for pid, toi, sog, miss in rows]}
    def model(wild_miss, calm_miss):
        m = object.__new__(N.NHL)
        m.prior = [game(i % 28, [("wild", 20, 2, wild_miss), ("calm", 20, 2, calm_miss)]) for i in range(60)]
        m.cur = [game(i, [("wild", 10 + i, 2, wild_miss), ("calm", 20, 2, calm_miss)]) for i in range(12)]
        m._players()
        return m
    m = model(2, 0.5)
    assert m.has_miss and abs(m.lg_share["F"] - 4 / 6.5) < 1e-9
    # same shots on goal a game: the one who also misses more takes more attempts, so he projects higher
    assert m.rates("wild")["sog"] > m.rates("calm")["sog"]
    S, A = 24 + 120, 24 + 120 + 0.5 * 72
    att = (12 * 2.5 + 400 * 2.5 / 20) / (240 + 400)
    assert abs(m.rates("calm")["sog"] - att * (S + N.K_SHARE * m.lg_share["F"]) / (A + N.K_SHARE)) < 1e-12
    c, l5, l10, se, la = N.TOI_FIT
    assert abs(m.proj_toi("wild") - (c + l5 * 19 + l10 * 16.5 + se * 15.5 + la * 21)) < 1e-9
    # box scores without missed shots: the plain shots rate, not shots x a share
    m = model(0, 0)
    assert not m.has_miss and abs(m.rates("calm")["sog"] - 0.1) < 1e-12


def test_polymarket_depth_from_book():
    import polydepth as P
    import oppverify as V
    side = lambda d, long, team: {"description": d, "long": long, "team": {"name": team} if team else None}
    mk = [{"slug": "aec-g", "sportsMarketType": "football_team_full_game_winner", "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_MONEYLINE",
           "line": None, "marketSides": [side("Steelers", True, "Pittsburgh Steelers"), side("Jaguars", False, "Jacksonville Jaguars")]},
          {"slug": "asc-g-pos-5pt5", "sportsMarketType": "football_team_full_game_spread", "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_SPREAD",
           "line": 5.5, "marketSides": [side("+5.50", True, "Pittsburgh Steelers"), side("-5.50", False, "Jacksonville Jaguars")]},
          {"slug": "asc-g-1h-pos-5pt5", "sportsMarketType": "football_team_first_half_spread", "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_SPREAD",
           "line": 5.5, "marketSides": [side("+5.50", True, "Pittsburgh Steelers"), side("-5.50", False, "Jacksonville Jaguars")]},
          {"slug": "astatc-g-recyd-trahun-gte30", "sportsMarketType": "football_player_receiving_yards", "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_PROP",
           "line": 30, "question": "Will Travis Hunter record 30+ receiving yards?", "marketSides": [side("Yes", True, None), side("No", False, None)]}]
    m, long = P.find(mk, {"market": "spreads", "side": "Jacksonville Jaguars", "point": -5.5})
    assert m["slug"] == "asc-g-pos-5pt5" and long is False
    m, long = P.find(mk, {"market": "spreads_h1", "side": "Pittsburgh Steelers", "point": 5.5})
    assert m["slug"] == "asc-g-1h-pos-5pt5" and long is True
    m, long = P.find(mk, {"market": "player_reception_yds_alternate", "side": "Under", "point": 29.5}, "Travis Hunter")
    assert m["slug"].endswith("gte30") and long is False
    assert P.find(mk, {"market": "h2h", "side": "Pittsburgh Steelers"})[1] is True
    book = {"bids": [{"px": {"value": "0.86"}, "qty": "0.10"}, {"px": {"value": "0.80"}, "qty": "500"}],
            "offers": [{"px": {"value": "0.14"}, "qty": "300"}, {"px": {"value": "0.15"}, "qty": "1000"}]}
    d = P.depth(book, True)
    assert d["px"] == 0.14 and d["avail"] == 42 and d["avail1c"] == 192, d
    d = P.depth(book, False)       # the short side is bought at 1 - bid: 14c, but only 0.10 shares there
    assert d["px"] == 0.14 and d["avail"] == 0, d
    # a Polymarket leg holding cents fails the live re-check on size, a leg with no readable book can't pass either
    o = {"legs": [{"book": "polymarket_us", "name": "Polymarket US"}, {"book": "novig", "name": "Novig"}]}
    ok, why = V._size_ok(o, [{"cost": 0.14, "avail": 0}, {"cost": 0.86, "avail": 300}])
    assert not ok and "only has $0" in why, why
    ok, why = V._size_ok(o, [{"cost": 0.14, "avail": None, "sizeUnknown": True}, {"cost": 0.86, "avail": 300}])
    assert not ok and "couldn't read" in why
    assert V._size_ok(o, [{"cost": 0.14, "avail": 200}, {"cost": 0.86, "avail": 300}])[0]

def test_polymarket_fill_price():
    """Dec 23 (Vince: 100+ arbs on the morning digest, 2 alerts). Overnight every re-checked arb with a Polymarket leg (40 of 40)
    failed the same way: the price on the board was Polymarket's top of book, and that top held under a dollar. A Polymarket leg
    is now priced where $50 actually fills; pairs that stop locking there are dropped before any feed credit is spent, so the
    re-check's slots go to the pairs that can pay, sportsbook pairs first."""
    import polydepth as P
    import oppverify as V
    import opps as OP
    from datetime import datetime, timezone
    L = lambda px, qty: {"px": {"value": str(px)}, "qty": str(qty)}
    book = {"offers": [L(0.40, 1), L(0.43, 300), L(0.50, 1000)], "bids": [L(0.30, 2), L(0.20, 900)]}
    d = P.depth(book, True)
    assert d["px"] == 0.40 and d["avail"] == 0 and "walked" not in d                    # the top of book, as before
    d = P.depth(book, True, need=50)
    assert d["px"] == 0.43 and d["avail"] == 129 and d["walked"] and d["top"]["px"] == 0.40 and d["top"]["avail"] == 0, d
    assert abs(d["cost"] - M.all_in_prob(0.43, "polymarket")) < 1e-4
    d = P.depth(book, False, need=50)                                                   # short side: 1 - bid; 2 shares at 70c, then 80c
    assert d["px"] == 0.80 and d["avail"] == 721 and d["walked"] and d["top"]["px"] == 0.70, d
    d = P.depth({"offers": [L(0.40, 500)], "bids": []}, True, need=50)
    assert d["px"] == 0.40 and d["avail"] == 200 and "walked" not in d                  # enough at the top: nothing to walk
    d = P.depth({"offers": [L(0.40, 1), L(0.41, 3)], "bids": []}, True, need=50)
    assert d["avail"] == 1 and d["px"] == 0.41 and d["walked"]                          # the whole book holds $1.63: still too thin
    now = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
    def arb(key, score, a, b, pm=None):
        legs = [{"book": a[0], "name": a[0].title(), "market": "player_points", "side": "Over", "point": 20.5, "dec": round(1 / a[1], 4), "am": 100, **({"pm": pm} if pm else {})},
                {"book": b[0], "name": b[0].title(), "market": "player_points", "side": "Under", "point": 20.5, "dec": round(1 / b[1], 4), "am": 100}]
        return {"kind": "arb", "key": key, "gameId": "g1", "player": "A Player", "market": "player_points", "score": score,
                "profit": round(1 / (a[1] + b[1]) - 1, 4), "why": ["seen on one pull so far"], "legs": legs, "stakes": [0.5, 0.5]}
    top = M.all_in_prob(0.40, "polymarket")
    dust = arb("dust", 0.09, ("polymarket_us", top), ("novig", 0.55), pm="m-dust:long")          # locks at the top price only
    real = arb("real", 0.08, ("polymarket_us", top), ("prophetx", 0.50), pm="m-real:long")       # still locks where $50 fills
    book2 = arb("bov", 0.03, ("prophetx", 0.47), ("bovada", 0.50))
    out = lambda name, dec, **k: {"name": name, "description": "A Player", "point": 20.5, "price": dec, **k}
    payload = {"bookmakers": [
        {"key": "polymarket_us", "markets": [{"key": "player_points", "last_update": "2026-12-23T09:59:30Z", "outcomes": [out("Over", 2.3)]}]},
        {"key": "prophetx", "markets": [{"key": "player_points", "last_update": "2026-12-23T09:59:30Z", "outcomes": [out("Over", 2.2, bet_limit=400), out("Under", 2.06, bet_limit=400)]}]},
        {"key": "novig", "markets": [{"key": "player_points", "last_update": "2026-12-23T09:59:30Z", "outcomes": [out("Under", 1.9, bet_limit=400)]}]},
        {"key": "bovada", "markets": [{"key": "player_points", "last_update": "2026-12-23T09:59:30Z", "outcomes": [out("Under", 2.0)]}]}]}
    class Api:
        used_run, calls = 0, []
        def event_odds(self, sport, gid, markets, regions=None, bookmakers=None):
            self.calls.append(tuple(bookmakers)); self.used_run += 1
            return payload
    class Gw:
        asked = []
        def book(self, mslug):
            self.asked.append(mslug)
            return {"m-dust": book, "m-real": {"offers": [L(0.40, 1), L(0.41, 600)], "bids": []}}.get(mslug)
        def event(self, slug): return []
    import tempfile
    dd = tempfile.mkdtemp(); os.makedirs(os.path.join(dd, "latest"))
    opps = [dust, real, book2]
    assert [o["key"] for o in V.candidates(opps)] == ["bov", "dust", "real"]               # the sportsbook pair first, whatever its score
    n = V.run(opps, {"g1": "basketball_nba"}, dd, now, api=Api(), gw=Gw())
    assert Api.calls == [("bovada", "prophetx"), ("polymarket_us", "prophetx")] and n == 2, Api.calls       # no credit spent on the dust pair
    assert not dust["verified"]["ok"] and "fills $50 only at" in dust["verified"]["why"] and "holds $0" in dust["verified"]["why"], dust["verified"]
    assert not dust["confirmed"] and dust["verified"]["src"] == "book"
    fill = M.all_in_prob(0.41, "polymarket")
    assert real["verified"]["ok"] and real["confirmed"] and abs(1 / real["legs"][0]["dec"] - fill) < 1e-3 and real["legs"][0]["avail"] == 246, real["legs"][0]
    assert abs(real["profit"] - (1 / (fill + 1 / 2.06 * (1 + 0)) - 1)) < 0.02 and real["profit"] > 0.03
    assert book2["verified"]["ok"] and book2["confirmed"]
    # a dust verdict is kept for half an hour, so the same phantom is not re-read every run while others wait
    again = arb("dust", 0.09, ("polymarket_us", top), ("novig", 0.55), pm="m-dust:long")
    Gw.asked.clear()
    V.run([again], {"g1": "basketball_nba"}, dd, now.replace(minute=20), api=Api(), gw=Gw())
    assert Gw.asked == [] and not again["verified"]["ok"] and len(Api.calls) == 2
    # the board itself: a Polymarket leg whose size was never read is not a confirmed arb until the re-check has read its book
    assert V.FRESH_WHY[-1].startswith("Polymarket US size") and OP.unsized([dust["legs"][0]]) == [dust["legs"][0]["name"]] and OP.unsized([{**dust["legs"][0], "avail": 120}]) == []
    assert OP.unsized(book2["legs"]) == []


def test_venue_ids():
    """edges and arb legs carry the venue's own ids, so a price can be re-read and a bet slip opened without matching"""
    pr = {"Over": {"nid": "aaa", "cost": 0.5}, "Under": {"nid": "bbb", "cost": 0.52}}
    assert C.venue_ids(pr["Over"], pr, "Over") == {"nid": "aaa", "onid": "bbb"}
    assert C.venue_ids({"kt": "KXNBA-1:yes"}, {}, "Yes") == {"kt": "KXNBA-1:yes"}
    assert C.venue_ids({"lid": "L1", "cost": 0.4}) == {"lid": "L1"}
    assert C.venue_ids({"nid": "aaa"}, {"Over": {"nid": "aaa"}}, "Over") == {"nid": "aaa"}      # other side not quoted: no ask to read
    assert C.venue_ids({"cost": 0.4}) == {}


def test_direct_polymarket():
    """Polymarket US prices come from its own gateway: each side is matched to its market once (pm id), the long side pays
    the ask, the short side 1 - the bid, all-in with its fee; a price 12+ pts from the feed's is a wrong match and the feed
    stays; the fast loop re-prices by the pm id alone"""
    import direct as D
    import fastbooks as FB
    from datetime import datetime, timezone
    def side(name, desc, long):
        return {"team": {"name": name}, "description": desc, "long": long}
    mk = [{"slug": "m-spread-3pt5", "sportsMarketType": "basketball_team_full_game_spread", "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_SPREAD", "line": 3.5,
           "bestBidQuote": {"value": "0.5200"}, "bestAskQuote": {"value": "0.5400"}, "status": "MARKET_STATUS_OPEN", "active": True, "closed": False,
           "marketSides": [side("H", "-3.50", True), side("A", "+3.50", False)]},
          {"slug": "m-total-220pt5", "sportsMarketType": "basketball_team_full_game_total", "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_TOTAL", "line": 220.5,
           "bestBidQuote": {"value": "0.1000"}, "bestAskQuote": {"value": "0.1200"}, "status": "MARKET_STATUS_OPEN", "active": True, "closed": False,
           "marketSides": [side(None, "Over", True), side(None, "Under", False)]}]
    bk = D.Books()
    bk.pm_ev["nba-a-h"], bk.ok["polymarket_us"] = mk, True
    bk.pmk.update({m["slug"]: m for m in mk})
    def q(prices):
        return {"book": "polymarket_us", "name": "Polymarket US", "venue": True, "prices": prices}
    import build as BLD
    pe = lambda p: BLD._price_entry(1 / p, "polymarket", 0.5)
    doc = {"id": "g1", "home": "H", "away": "A", "commence": "2026-12-18T02:00:00Z", "links": {"polymarket_us": "https://polymarket.us/event/nba-a-h?x=1"},
           "lines": [{"market": "spreads", "point": -3.5, "outcomes": ["A", "H"], "fair": {"A": 0.5, "H": 0.5}, "quotes": [q({"A": pe(0.47), "H": pe(0.55)})]},
                     {"market": "totals", "point": 220.5, "outcomes": ["Over", "Under"], "fair": {"Over": 0.5, "Under": 0.5}, "quotes": [q({"Over": pe(0.48), "Under": pe(0.54)})]}]}
    out = D.overlay([doc], [], bk, datetime(2026, 12, 17, tzinfo=timezone.utc), log=lambda *_: None)
    sp = doc["lines"][0]["quotes"][0]["prices"]
    assert sp["H"]["pm"] == "m-spread-3pt5:long" and sp["A"]["pm"] == "m-spread-3pt5:short", sp
    assert abs(sp["H"]["cost"] - M.all_in_prob(0.54, "polymarket")) < 1e-4 and abs(sp["A"]["cost"] - M.all_in_prob(0.48, "polymarket")) < 1e-4      # ask; 1 - bid
    assert sp["H"]["src"] == "direct" and doc["lines"][0]["quotes"][0]["direct"]
    tot = doc["lines"][1]["quotes"][0]["prices"]                    # the gateway says 12c / 90c against the feed's 48c / 54c: a wrong match
    assert "pm" not in tot["Over"] and tot["Over"].get("src") != "direct" and out["polymarket_us"]["sides"] == 2 and out["polymarket_us"].get("off") == 2, (tot, out)
    assert bk.make("polymarket_us", {"slug": "m-spread-3pt5", "long": False})[:2] == (0.46, 0.48)               # maker's view of the short side
    e = {"gameId": "g1", "market": "spreads", "side": "H", "point": -3.5, "book": "polymarket_us", "fair": 0.6, **C.venue_ids(sp["H"])}
    src = FB.source([e], [])
    assert src["rows"][0]["pm"] == "m-spread-3pt5:long"
    f = FB.price(src, bk)[FB.key(e)]
    assert abs(f["c"] - M.all_in_prob(0.54, "polymarket")) < 1e-4 and "av" not in f and abs(f["e"] - (0.6 - f["c"])) < 1e-4, f


def test_shadow_polymarket():
    """Polymarket shadow fills are inferred: shares traded since the last look, and the last trade at our price or lower for our side"""
    import shadow as SH

    class Bk:
        ok = {"polymarket_us": True}
        calls = {"polymarket_us": 0}
        feed = []

        def _pm_get(self, path):
            return self.feed.pop(0)
    md = lambda st, lp: {"marketData": {"sharesTraded": str(st), "lastTradePx": {"value": str(lp)} if lp else None}}
    ids = SH.Polymarket(Bk()).ids({"pm": "m-x:short"}, {}, {})
    assert ids == {"key": "polymarket_us:m-x:short", "slug": "m-x", "long": False} and SH.Polymarket(Bk()).ids({}, {}, {}) is None
    def run(side_long, bid, before, after):
        bk = Bk(); bk.feed = [md(*before)]
        ad = SH.Polymarket(bk); o = {"slug": "m", "long": side_long, "bid": bid}
        ad.posted(o)
        ad2 = SH.Polymarket(bk); bk.feed = [md(*after)]
        return ad2.fills(o, 0)[0]
    assert run(True, 0.45, (100, 0.47), (160, 0.45)) == 60            # sold down to our bid: filled
    assert run(True, 0.45, (100, 0.47), (160, 0.47)) == 0             # traded above our bid: someone else's
    assert run(True, 0.45, (100, 0.47), (100, 0.44)) == 0             # nothing traded
    assert run(False, 0.45, (100, 0.50), (130, 0.56)) == 30           # short side: long bought at 56c = our side at 44c
    assert run(False, 0.45, (100, 0.50), (130, 0.50)) == 0


def test_fastbooks():
    """the fast pass re-prices published exchange edges and arb legs from the venues' own books: all-in cost, edge against
    the same fair, dollars on offer; a side the venue no longer offers is marked gone; a venue that wasn't read is left out"""
    import fastbooks as FB

    class Bk:
        ok = {"kalshi": True, "novig": True, "prophetx": False}

        def take(self, venue, pe, pe_opp, eid=None):
            if venue == "kalshi":
                return (0.40, 250.0) if pe["kt"] == "T1:yes" else (None, 0)
            if venue == "novig":
                return (0.50, 120.0) if pe_opp.get("nid") == "o2" else None
            return None

    edges = [{"gameId": "g1", "market": "h2h", "side": "A", "point": None, "book": "kalshi", "kt": "T1:yes", "fair": 0.45, "edge": 0.03},
             {"gameId": "g1", "market": "h2h", "side": "B", "point": None, "book": "kalshi", "kt": "T2:no", "fair": 0.55, "edge": 0.03},
             {"gameId": "g2", "market": "player_points", "side": "Over", "point": 20.5, "player": "P", "book": "novig", "nid": "o1", "onid": "o2", "fair": 0.56, "edge": 0.04},
             {"gameId": "g2", "market": "h2h", "side": "A", "point": None, "book": "prophetx", "lid": "L", "vl": "https://x/a-b-123?c=1", "fair": 0.5, "edge": 0.03},
             {"gameId": "g3", "market": "h2h", "side": "A", "point": None, "book": "bovada", "fair": 0.5, "edge": 0.03}]
    opps = [{"key": "k1", "kind": "arb", "legs": [{"book": "bovada", "dec": 2.75}, {"book": "novig", "nid": "o1", "onid": "o2", "fair": 0.6}]}]
    src = FB.source(edges, opps)
    assert len(src["rows"]) == 5 and src["eids"] == [123], src                        # 4 exchange edges + 1 arb leg
    assert "ev" not in src["rows"][2]
    assert FB.source([dict(edges[2], vl="https://novig.com/event-markets/0f3e8a52-1111-2222-3333-444455556666")], [])["rows"][0]["ev"] == "0f3e8a52-1111-2222-3333-444455556666"
    assert FB.key(edges[2]) == "g2|player_points|Over|20.5|P|novig"
    out = FB.price(src, Bk())
    a = out[FB.key(edges[0])]
    assert abs(a["c"] - M.all_in_prob(0.40, "kalshi")) < 1e-4 and a["av"] == 250 and abs(a["e"] - (0.45 - a["c"])) < 1e-4, a
    assert out[FB.key(edges[1])] == 0                                                 # no longer offered
    n = out[FB.key(edges[2])]
    assert abs(n["c"] - M.all_in_prob(0.50, "novig")) < 1e-4 and n["av"] == 120
    assert FB.key(edges[3]) not in out and FB.key(edges[4]) not in out                # venue not read / not an exchange
    assert abs(out["k1#1"]["c"] - n["c"]) < 1e-4 and "k1#0" not in out
    assert FB.source([], [])["rows"] == []

def test_prophetx_fee():
    """ProphetX's fee schedule for straight contracts (v1.1, Dec 9 2026): takers pay 0.025 x P x (1 - P) a contract, makers
    0.01 x P x (1 - P), charged at the trade. Its own example: 100 contracts at $0.62 cost a taker $0.59, a maker $0.24."""
    import makers
    assert round(M.prophetx_fee(0.62) * 100, 2) == 0.59
    assert round(makers.MAKER_FEE_K["prophetx"] * 0.62 * 0.38 * 100, 2) == 0.24
    assert abs(M.all_in_prob(0.5, "prophetx") - 0.50625) < 1e-9
    assert abs(M.all_in_prob(0.9, "prophetx") - 0.90225) < 1e-9          # favorites pay little: the fee shrinks with (1 - P)
    assert C.book("prophetx").get("fee") == "prophetx"
    # Vince's Dec 17 fill: 208.69 contracts near 53.5% showed a $1.28 fee; the schedule gives $1.30
    assert abs(M.prophetx_fee(0.5349) * 208.69 - 1.28) < 0.03


def test_slip_links():
    """the engine builds the same bet-slip links as the site (fast.js slipLink) and puts them on phone alerts as buttons"""
    import alerts as A
    assert C.slip_link({"book": "novig", "nid": "abc"}, 51.93) == "https://novig.com/events/abc/oddsapi/51.93"
    assert C.slip_link({"book": "novig", "nid": "abc"}) == "https://novig.com/events/abc/oddsapi/0"
    assert C.slip_link({"book": "prophetx", "lid": "L9"}) == "https://www.prophetx.co/?action=addtobetslip&lineID=L9&currency=cash"
    assert C.slip_link({"book": "prophetx", "lid": "L9"}, phone=True) == "https://prophetx.onelink.me/E5Yi?action=addtobetslip&lineID=L9&currency=cash"      # its app link
    assert C.slip_link({"book": "novig", "nid": "N1"}, 25, phone=True) == "https://go.novig.co/JHQQ?deep_link_value=events%2FN1%2Foddsapi%2F25"      # its app link
    assert C.slip_link({"book": "novig", "nid": "N1"}, phone=True) == "https://go.novig.co/JHQQ?deep_link_value=events%2FN1%2Foddsapi%2F0"
    assert C.slip_link({"book": "novig", "nid": "N1"}, 25) == "https://novig.com/events/N1/oddsapi/25"
    k = {"book": "kalshi", "kt": "KXNBA1H-26DEC17ATLDEN-ATL:yes", "vl": "https://kalshi.com/markets/KXNBAGAME/professional-basketball-game/KXNBAGAME-26DEC17ATLDEN"}
    assert C.slip_link(k) == "https://kalshi.com/markets/KXNBA1H/professional-basketball-game/KXNBA1H-26DEC17ATLDEN?marketTicker=KXNBA1H-26DEC17ATLDEN-ATL&orderSide=yes"
    assert C.slip_link({"book": "kalshi", "kt": "T-A:no"}) is None
    assert C.slip_link({"book": "prizepicks", "pp": "18247177-o-2.5"}) == "https://app.prizepicks.com/?projections=18247177-o-2.5"
    bv = {"book": "bovada", "name": "Bovada", "vl": "https://www.bovada.lv/sports/x"}
    assert C.slip_link(bv) is None and C.open_link(bv) == "https://www.bovada.lv/sports/x"
    assert C.open_link({"book": "bovada", "vl": "javascript:alert(1)"}) is None and C.open_link({"book": "dabble_us_dfs"}) is None
    # an arb alert: the sportsbook leg's button first (its price is the one that disappears), then the exchange's slip
    arb = {"legs": [{"book": "novig", "name": "Novig", "nid": "abc", "exch": True}, bv]}
    acts = json.loads(A.arb_actions(arb))
    assert [a["label"] for a in acts] == ["1. Bovada", "2. Novig slip"] and acts[1]["url"].endswith("oddsapi%2F0") and acts[0]["action"] == "view", acts
    assert A.arb_actions({"legs": [{"book": "dabble_us_dfs", "name": "Dabble"}]}) is None
    es = [{"book": "prophetx", "bookName": "ProphetX", "lid": "L9", "label": "Nikola Jokić Over 8.5 assists, alt"}, {"book": "underdog", "bookName": "Underdog", "label": "x"},
          bv | {"bookName": "Bovada", "label": "A"}, k | {"bookName": "Kalshi", "label": "B"}, {"book": "novig", "bookName": "Novig", "nid": "z", "label": "C"}]
    acts = json.loads(A.edge_actions(es))
    assert len(acts) == 3 and acts[0]["label"].startswith("ProphetX: Nikola Joki") and all(ord(c) < 128 for c in A.edge_actions(es)), acts
    assert A.edge_actions([]) is None


def test_acctsync():
    """automatic wallet check-ins: one an app a day, rewritten on a change, a new day or an hour-old write; Novig's own
    deposit rows become wallet entries unless the same one was already logged by hand"""
    import acctsync as AS
    from datetime import datetime, timezone
    now = datetime(2026, 12, 18, 4, 30, tzinfo=timezone.utc)                # 8:30 PM PT Dec 17
    c = AS.checkin("kalshi", 12.5, now)
    assert c == {"id": "auto-kalshi-2026-12-17", "venue": "kalshi", "type": "balance", "cash": 12.5, "bonus": None, "auto": True,
                 "at": "2026-12-18T04:30:00Z", "note": "from the app's own API"}, c
    assert [e["id"] for e in AS.plan({}, {"kalshi": 12.5, "novig": 80.0}, now)] == ["auto-kalshi-2026-12-17", "auto-novig-2026-12-17"]
    st = {"v": {"kalshi": {"cash": 12.5, "at": "2026-12-18T04:00:00Z", "day": "2026-12-17"}}}
    assert AS.plan(st, {"kalshi": 12.5}, now) == []                           # same cash, same day, 30 min old: nothing
    assert len(AS.plan(st, {"kalshi": 13.0}, now)) == 1                       # the cash changed
    assert len(AS.plan(st, {"kalshi": 12.5}, datetime(2026, 12, 18, 5, 1, tzinfo=timezone.utc))) == 1     # an hour old
    nd = AS.plan({"v": {"kalshi": {"cash": 12.5, "at": "2026-12-18T07:50:00Z", "day": "2026-12-17"}}}, {"kalshi": 12.5},
                 datetime(2026, 12, 18, 8, 5, tzinfo=timezone.utc))            # past midnight Pacific: a new day's entry
    assert [e["id"] for e in nd] == ["auto-kalshi-2026-12-18"], nd
    ts = int(datetime(2026, 12, 17, 20, 0, tzinfo=timezone.utc).timestamp() * 1000)
    rows = [{"transactionId": "t1", "kind": "DEPOSIT", "amount": "100.00000", "ts": ts},
            {"transactionId": "t2", "kind": "WITHDRAWAL", "amount": "-40.00000", "ts": ts + 1000},
            {"transactionId": "t3", "kind": "DEPOSIT", "amount": "25.00000", "ts": ts + 2000}]
    hand = [{"id": "mwcl1", "venue": "novig", "type": "deposit", "amount": 100, "at": "2026-12-17T19:30:00Z"},
            {"id": "nv-old", "venue": "novig", "type": "deposit", "amount": 25, "at": "2026-12-17T19:30:00Z", "auto": True}]
    ent, matched = AS.novig_entries(rows, hand)
    assert matched == ["t1"], matched                                         # the $100 was logged by hand that day
    assert [(e["id"], e["type"], e["amount"], e["at"]) for e in ent] == [("nv-t2", "withdrawal", 40.0, "2026-12-17T20:00:01Z"),
                                                                        ("nv-t3", "deposit", 25.0, "2026-12-17T20:00:02Z")], ent
    assert AS.novig_entries([rows[0], {**rows[0], "transactionId": "t9"}], hand)[1] == ["t1"]      # one hand entry covers one row


def test_discounted_lines():
    """a one-sided line under the app's own line in its MAIN market is a discounted promo line (PrizePicks), as is a Pick6
    yardage number off its ladder; ordinary goblins in the alternates are not"""
    import build as BLD
    import discounts
    def o(name, player, pt, px=1.9):
        return {"name": name, "description": player, "price": px, "point": pt}
    def two(player, pt, px=1.9):
        return [o("Over", player, pt, px), o("Under", player, pt, px)]
    ev = {"id": "g1", "sport_key": "americanfootball_nfl", "home_team": "H", "away_team": "A", "commence_time": "2026-12-18T01:15:00Z", "bookmakers": [
        {"key": "pinnacle", "title": "Pinnacle", "markets": [{"key": "player_rush_yds", "outcomes": two("Runner One", 61.5, 1.91) + two("Runner Two", 40.5, 1.91)},
                                                           {"key": "player_reception_yds", "outcomes": two("Catcher", 65.5, 1.91)}]},
        {"key": "draftkings", "title": "DraftKings", "markets": [{"key": "player_rush_yds", "outcomes": two("Runner One", 61.5) + two("Runner Two", 40.5)},
                                                               {"key": "player_reception_yds", "outcomes": two("Catcher", 65.5)}]},
        {"key": "prizepicks", "title": "PrizePicks", "markets": [
            {"key": "player_rush_yds", "outcomes": two("Runner One", 62.5, 1.73) + [o("Over", "Runner One", 46.5, 1.73)] + two("Runner Two", 40.5, 1.73)},
            {"key": "player_rush_yds_alternate", "outcomes": [o("Over", "Runner One", 49.5, 1.73), o("Over", "Runner One", 69.5, 2.0), o("Over", "Runner Two", 29.5, 1.73)]}]},
        {"key": "pick6", "title": "DK Pick6", "markets": [
            {"key": "player_reception_yds", "outcomes": two("Catcher", 65.5, 1.73)},
            {"key": "player_reception_yds_alternate", "outcomes": [o("Over", "Catcher", 46.5, 1.73), o("Over", "Catcher", 49.5, 1.73), o("Over", "Catcher", 24.5, 1.73)]}]}]}
    docs = BLD.build_props(ev, "NFL")
    r = discounts.find(docs, "2026-12-18T00:00:00Z")
    got = {(x["player"], x["book"], x["point"]): x for x in r}
    assert set(got) == {("Runner One", "prizepicks", 46.5), ("Catcher", "pick6", 46.5)}, sorted(got)
    a = got[("Runner One", "prizepicks", 46.5)]
    assert a["how"] == "main" and a["std"] == 62.5 and 0.6 < a["p"] < 0.8 and abs(a["edge"] - (a["p"] - C.DFS_BREAKEVEN)) < 1e-4, a
    b = got[("Catcher", "pick6", 46.5)]
    assert b["how"] == "ladder" and b["std"] == 65.5 and "3+ picks" in b["note"], b
    assert discounts.find(docs, "2026-12-18T02:00:00Z") == []                 # the game has started: nothing to list


def test_started_games_left_alone():
    """a game that has started keeps its last pre-game prices: the venues' own books are live by then, and a live price
    against the pre-game fair read as a huge edge (Dec 17 evening: 640 "5%+" prop edges, all on games in play); such
    edges are not alerted and not re-read by the fast loop either"""
    import alerts as A
    import build as BLD
    import direct as D
    import fastbooks as FB
    from datetime import datetime, timezone
    mk = [{"slug": "m-spread-3pt5", "sportsMarketType": "basketball_team_full_game_spread", "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_SPREAD", "line": 3.5,
           "bestBidQuote": {"value": "0.5200"}, "bestAskQuote": {"value": "0.5400"}, "status": "MARKET_STATUS_OPEN", "active": True, "closed": False,
           "marketSides": [{"team": {"name": "H"}, "description": "-3.50", "long": True}, {"team": {"name": "A"}, "description": "+3.50", "long": False}]}]
    def doc():
        pe = lambda p: BLD._price_entry(1 / p, "polymarket", 0.5)
        return {"id": "g1", "home": "H", "away": "A", "commence": "2026-12-18T02:00:00Z", "links": {"polymarket_us": "https://polymarket.us/event/nba-a-h?x=1"},
                "lines": [{"market": "spreads", "point": -3.5, "outcomes": ["A", "H"], "fair": {"A": 0.5, "H": 0.5},
                           "quotes": [{"book": "polymarket_us", "name": "Polymarket US", "venue": True, "prices": {"A": pe(0.47), "H": pe(0.55)}}]}]}
    def books():
        bk = D.Books()
        bk.pm_ev["nba-a-h"], bk.ok["polymarket_us"] = mk, True
        bk.pmk.update({m["slug"]: m for m in mk})
        return bk
    quiet = lambda *_: None
    before, during = doc(), doc()
    feed_cost = during["lines"][0]["quotes"][0]["prices"]["H"]["cost"]
    D.overlay([before], [], books(), datetime(2026, 12, 18, 1, 59, tzinfo=timezone.utc), log=quiet)
    out = D.overlay([during], [], books(), datetime(2026, 12, 18, 2, 0, 30, tzinfo=timezone.utc), log=quiet)
    assert before["lines"][0]["quotes"][0]["prices"]["H"].get("src") == "direct"                  # a minute before the start: the venue's price
    h = during["lines"][0]["quotes"][0]["prices"]["H"]
    assert h.get("src") != "direct" and h["cost"] == feed_cost and out["polymarket_us"]["sides"] == 0, (h, out)
    now = datetime(2026, 12, 18, 2, 0, 30, tzinfo=timezone.utc)
    assert A.pregame({"commence": "2026-12-18T02:05:00Z"}, now) and not A.pregame({"commence": "2026-12-18T02:00:00Z"}, now)
    assert A.pregame({}, now)                                                                     # no start time on the row: not ours to drop
    e1 = {"gameId": "g1", "market": "spreads", "side": "H", "point": -3.5, "book": "kalshi", "fair": 0.6, "kt": "T-A:yes", "commence": "2026-12-18T02:00:00Z"}
    e2 = {**e1, "gameId": "g2", "kt": "T-B:yes", "commence": "2026-12-18T05:00:00Z"}
    src = FB.source([e1, e2], [], now_iso="2026-12-18T02:00:30Z")
    assert [r["kt"] for r in src["rows"]] == ["T-B:yes"], src["rows"]


def test_background_refresh():
    """with the site closed every game still refreshes, on a slower clock, inside a share of the day's credits that is
    released through the day (Dec 18: non-hot games were only pulled with the site open, so new edges and arbs on them
    never reached the phone)"""
    import run as R
    from datetime import datetime, timezone
    # game lines: site open = the fast clock; closed = the background clock; neither = nothing
    assert R._due_lines(2, 6, True, False) and not R._due_lines(2, 6, False, False)
    assert not R._due_lines(2, 6, False, True) and R._due_lines(2, 11, False, True)            # inside 3 h: every 10 min
    assert not R._due_lines(8, 25, False, True) and R._due_lines(8, 31, False, True)           # 3-12 h: every 30 min
    assert R._due_lines(100, 500, False, True) and not R._due_lines(100, 300, False, True)     # days out: every 8 h
    # props: core on the background clock, alternates and periods three times slower; nothing past 36 h
    assert R._due_props(2, 16, 16, False, True) == (True, False)
    assert R._due_props(2, 16, 46, False, True) == (True, True)
    assert R._due_props(2, 14, 14, False, True) == (False, False)
    assert R._due_props(8, 50, 50, False, True) == (True, False)
    assert R._due_props(40, 9999, 9999, False, True) == (False, False)
    assert R._due_props(2, 11, 11, True, False) == (True, False) and R._due_props(2, 11, 11, False, False) == (False, False)
    # the background share of the day's cap opens up through the day (the day turns at 11 PM Pacific = 07:00 UTC)
    cap = 150_000
    night = datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc)        # midnight Pacific
    noon = datetime(2026, 12, 18, 20, 0, tzinfo=timezone.utc)        # noon Pacific
    eve = datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc)          # 7 PM Pacific
    assert R._bg_ok(20_000, cap, night) and not R._bg_ok(40_000, cap, night)
    assert R._bg_ok(80_000, cap, noon) and not R._bg_ok(90_000, cap, noon)
    assert R._bg_ok(104_000, cap, eve) and not R._bg_ok(106_000, cap, eve)                    # never past 70% of the cap


def test_promo_alerts():
    """a new offer from the email scan and a new discounted pick'em line each go to the phone once, outside quiet hours;
    the first run only notes what is already there"""
    import alerts as A
    import tempfile
    from datetime import datetime, timezone
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "latest"))
    sent = []
    keep = (A._cfg, A._post)
    A._cfg = lambda _d: {"topic": "t", "quietStart": 23, "quietEnd": 7}
    A._post = lambda cfg, title, body, **kw: sent.append((title, body, kw.get("click")))
    try:
        day = datetime(2026, 12, 18, 20, 0, tzinfo=timezone.utc)          # noon Pacific
        promo = lambda i, kind="promo": {"id": i, "kind": kind, "venue": "pick6", "venueName": "DK Pick6", "text": "DK Pick6: 30% boost on a 3+ pick entry", "expires": "2026-12-18"}
        disc = lambda player, edge: {"gameId": "g1", "player": player, "market": "player_rush_yds", "book": "prizepicks", "bookName": "PrizePicks",
                                     "point": 46.5, "std": 62.5, "p": 0.5774 + edge, "be": 0.5774, "edge": edge, "league": "NFL", "pp": "1-o-46.5"}
        assert A.promos({"items": [promo("a-1")]}, [disc("Old Runner", 0.09)], d, day) == 0 and not sent           # first run: seeded
        n = A.promos({"items": [promo("a-1"), promo("a-2"), promo("a-3", "deposit")]}, [disc("Old Runner", 0.09), disc("New Runner", 0.08), disc("Small", 0.02)], d, day)
        assert n == 2 and len(sent) == 2, sent
        assert sent[0][0] == "1 new promo" and "DK Pick6" in sent[0][1] and sent[0][2].endswith("/#/promos"), sent[0]
        assert sent[1][0].startswith("Discounted line") and "New Runner over 46.5 rush yards" in sent[1][1] and "65.7%" in sent[1][1] and "Small" not in sent[1][1], sent[1]
        assert A.promos({"items": [promo("a-1"), promo("a-2")]}, [disc("New Runner", 0.08)], d, day) == 0 and len(sent) == 2      # each once
        night = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc)         # midnight Pacific: held, then sent in the morning
        assert A.promos({"items": [promo("a-9")]}, [], d, night) == 0 and len(sent) == 2
        assert A.promos({"items": [promo("a-9")]}, [], d, datetime(2026, 12, 19, 16, 0, tzinfo=timezone.utc)) == 1 and len(sent) == 3
    finally:
        A._cfg, A._post = keep


def test_record_files_roll_under_github_limit():
    """a grading record past parts.MAX_MB is renamed to the next numbered part, readers still see every row under its sport"""
    import tempfile
    import parts, modelstats, methods
    d = tempfile.mkdtemp()
    gd, md = os.path.join(d, "track", "graded"), os.path.join(d, "track", "methods")
    os.makedirs(gd), os.makedirs(md)
    row = lambda i: json.dumps({"d": "2026-12-18", "g": "basketball_nba|prop|player_points", "p": 0.5, "f": 0.5, "y": 1.0, "gid": str(i)}) + "\n"
    live, small, paper = os.path.join(gd, "basketball_nba.jsonl"), os.path.join(gd, "icehockey_nhl.jsonl"), os.path.join(md, "graded.jsonl")
    open(live, "w").write(row(1) * 20), open(small, "w").write(row(2)), open(paper, "w").write(row(3) * 20)
    cap = 500 / 2 ** 20
    assert parts.roll(d, cap) == 2
    assert not os.path.exists(live) and os.path.exists(small)
    open(live, "a").write(row(4) * 20)
    assert parts.roll(d, cap) == 1 and parts.roll(d, cap) == 0                # a part is never rolled again
    assert sorted(os.listdir(gd)) == ["basketball_nba.p1.jsonl", "basketball_nba.p2.jsonl", "icehockey_nhl.jsonl"]
    open(live, "a").write(row(5))
    rows, _ = modelstats._load(d)
    assert sum(r["sport"] == "basketball_nba" for r in rows) == 41 and {r["sport"] for r in rows} == {"basketball_nba", "icehockey_nhl"}
    open(paper, "a").write(row(6))
    assert len(methods._paper_rows(d)) == 21


def test_saved_docs_fit_under_github_limit():
    """the saved props / board: unchanged while small, labels dropped when big, then far games' alternates; input untouched"""
    import copy, parts
    row = lambda main: {"player": "A", "point": 5.5, "isMain": main, "headshot": "h" * 50, "fair": {"Over": 0.5},
                        "quotes": [{"book": "novig", "name": "Novig", "kind": "exchange", "venue": True, "stale": s, "prices": {"Over": {"dec": 1.9}}} for s in (True, False)]}
    docs = [{"id": g, "commence": t, "rows": [row(True)] + [row(False)] * 9} for g, t in (("late", "2026-12-20T18:00:00Z"), ("soon", "2026-12-19T18:00:00Z"))]
    orig, mb = copy.deepcopy(docs), 2 ** 20
    full = len(json.dumps(docs, separators=(",", ":")))
    assert json.loads(parts.fit_docs(docs, "rows", 1, 1)) == docs and json.loads(parts.fit_docs([], "rows")) == []
    s = json.loads(parts.fit_docs(docs, "rows", 0, 1))
    q = s[0]["rows"][0]["quotes"]
    assert [len(d["rows"]) for d in s] == [10, 10] and "headshot" not in s[0]["rows"][0] and q[0]["stale"] and "stale" not in q[1]
    assert q[1] == {"book": "novig", "prices": {"Over": {"dec": 1.9}}}
    slim = len(json.dumps(s, separators=(",", ":")))
    s = json.loads(parts.fit_docs(docs, "rows", 0, (slim - 100) / mb))
    assert [(d["id"], len(d["rows"])) for d in s] == [("late", 1), ("soon", 10)] and s[0]["trimmed"] and s[0]["rows"][0]["quotes"]
    s = json.loads(parts.fit_docs(docs, "rows", 0, 0))
    assert all(len(d["rows"]) == 1 and "quotes" not in d["rows"][0] and d["rows"][0]["fair"] for d in s)
    assert docs == orig and slim < full


def test_closecal_array_fit_matches_plain():
    """the array refit of the close calibration gives the plain per-row Newton fit's numbers, day by day (Dec 19)"""
    import math, random
    import closecal as cc
    rnd = random.Random(4)
    rows = []
    for i in range(900):
        p = rnd.uniform(0.1, 0.9)
        rows.append({"d": f"2026-12-{1 + i % 9:02d}", "gid": f"g{i % 120}", "kind": rnd.choice(["prop", "line"]), "main": i % 3 == 0, "model": i % 5 == 0,
                     "close": p, "fair": p, "y": float(rnd.random() < 0.9 * p)})

    def plain(rs):
        a, b = 0.0, 1.0
        for _ in range(25):
            ga = gb = haa = hab = hbb = 0.0
            for r in rs:
                x = math.log(r["close"] / (1 - r["close"]))
                p = 1 / (1 + math.exp(-(a + b * x)))
                w, e = p * (1 - p), r["y"] - p
                ga, gb, haa, hab, hbb = ga + e, gb + e * x, haa + w, hab + w * x, hbb + w * x * x
            det = haa * hbb - hab * hab
            a, b = a + (hbb * ga - hab * gb) / det, b + (haa * gb - hab * ga) / det
        return a, b
    days = sorted({r["d"] for r in rows})
    wf = cc._wf_params(rows, days[3:])
    for d in days[3:]:
        before = [r for r in rows if r["d"] < d]
        assert wf[d] == cc._params(before)                  # only earlier days
        for k, q in wf[d].items():
            g = [r for r in before if cc._gkey(r) == k]
            a, b = plain(g) if len(g) >= 50 else (0.0, 1.0)
            w = len(g) / (len(g) + cc.SHRINK)
            assert q["n"] == len(g) and abs(q["a"] - w * a) < 1e-4 and abs(q["b"] - (1 + w * (b - 1))) < 1e-4, (d, k)


def test_watcher_skips_games_already_graded():
    """a finished game whose picks another run has graded is not asked for a rebuild again (Dec 20 audit: the watcher's picks
    files are as old as its checkout; four rebuilds in a row graded nothing); one still open in Firestore is"""
    import json
    import os
    import tempfile
    import run as RN
    reads = []

    class Doc:
        def __init__(self, path): self.path = path
        def get(self, timeout=None):
            reads.append(self.path)
            return self
        def to_dict(self): return {"status": {"picks/a": "won", "picks/c": "lost"}.get(self.path, "open")}

    class DB:
        def document(self, path): return Doc(path)
    old = RN.DATA_DIR, RN.firestore_db
    try:
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "picks"))
            json.dump([{"id": "a", "gameId": "g1", "tier": "leg", "status": "open"}, {"id": "b", "gameId": "g2", "tier": "lean", "status": "open"},
                       {"id": "c", "gameId": "g2", "tier": "bet", "status": "open"}, {"id": "l", "gameId": "g1", "tier": "likely", "status": "open"},
                       {"id": "e", "kind": "entry", "gameId": "g1", "tier": "lean", "status": "open", "legs": [{"gameId": "g1", "pickId": "a"}, {"gameId": "g2", "pickId": "b"}]}],
                      open(os.path.join(d, "picks", "2026-12-19.json"), "w"))
            RN.DATA_DIR, RN.firestore_db = d, lambda: DB()
            assert RN._settled_finals(set()) == set() and not reads
            assert RN._settled_finals({"g1", "g2"}) == {"g1"}           # a graded, b still open
            assert sorted(reads) == ["picks/a", "picks/b", "picks/c"]
            assert RN._settled_finals({"g1", "g2"}) == {"g1"} and len(reads) == 3       # not read again inside PICK_READ_SEC
            assert {p["id"]: p["status"] for p in RN.load_picks(3)} == {"a": "won", "b": "open", "c": "lost", "l": "open", "e": "open"}

            def down(): raise RuntimeError("quota")
            RN._PICK_DONE.clear(), RN._PICK_READ.clear()
            RN.firestore_db = down
            assert RN._settled_finals({"g1"}) == set()                  # a failed read: keep asking
    finally:
        RN.DATA_DIR, RN.firestore_db = old
        RN._PICK_DONE.clear(), RN._PICK_READ.clear()


def test_novig_read_failure_is_logged():
    """a run whose Novig reads all fail used to say nothing (no "direct novig" line, a short balance count): the log now names
    the venue and the status code, never the response body"""
    import direct as D
    import novig as NV, time
    import acctsync as AS
    from datetime import datetime, timezone
    old = (NV.have_key, NV._get, dict(NV.STATE), D.POLY_DIRECT)
    lines = []
    try:
        NV.have_key = lambda: True
        NV._get = lambda path, params, timeout: {"_error": 403, "_body": "blocked: key-id-abc"}
        NV.STATE.clear(); NV.STATE.update(stop=False, errors=0)
        D.POLY_DIRECT = False
        doc = {"id": "g1", "links": {"novig": "https://novig.com/events/0123456789abcdef0123456789"}, "lines": []}
        bk = D.load([doc], [], datetime(2026, 12, 22, 18, tzinfo=timezone.utc), log=lines.append)
        assert not bk.ok["novig"]
        hit = [l for l in lines if l.startswith("direct novig: no read")]
        assert hit and "403" in hit[0] and "key-id-abc" not in " ".join(lines), lines
        assert NV.why() == "403 on markets", NV.why()
        lines.clear()
        old_reads = dict(AS.READS)
        AS.READS.clear(); AS.READS.update({"novig": AS.novig_cash})
        try:
            assert AS.read_balances(log=lines.append) == {}
        finally:
            AS.READS.clear(); AS.READS.update(old_reads)
        assert any(l.startswith("acct sync: novig not read") and "403" in l for l in lines) and "key-id-abc" not in " ".join(lines), lines
    finally:
        NV.have_key, NV._get, D.POLY_DIRECT = old[0], old[1], old[3]
        NV.STATE.clear(); NV.STATE.update(old[2])


def test_novig_451_stops_the_run():
    """Dec 22: the missed Novig runs all answered 451 (Novig refuses the runner's location). Nothing later in that run can
    read, so one refusal ends Novig reads for the run: no game-by-game loop behind it, and the log counts real calls"""
    import direct as D
    import novig as NV, time
    from datetime import datetime, timezone
    old = (NV.have_key, NV._get, dict(NV.STATE), D.POLY_DIRECT)
    lines, net = [], []
    try:
        NV.have_key = lambda: True
        NV._get = lambda path, params, timeout: (net.append(path), {"_error": 451, "_body": "region: key-id-abc"})[1]
        NV.STATE.clear(); NV.STATE.update(stop=False, errors=0)
        D.POLY_DIRECT = False
        docs = [{"id": f"g{i}", "links": {"novig": f"https://novig.com/events/0123456789abcdef01234567{i:02d}"}, "lines": []} for i in range(6)]
        bk = D.load(docs, [], datetime(2026, 12, 22, 19, 34, tzinfo=timezone.utc), log=lines.append)
        assert not bk.ok["novig"] and NV.STATE["stop"]
        assert len(net) == 1 and bk.calls["novig"] == 1, (len(net), bk.calls["novig"])
        hit = [l for l in lines if l.startswith("direct novig: no read")]
        assert hit and "451 on markets, 1 calls" in hit[0] and "key-id-abc" not in " ".join(lines), lines
    finally:
        NV.have_key, NV._get, D.POLY_DIRECT = old[0], old[1], old[3]
        NV.STATE.clear(); NV.STATE.update(old[2])


def test_arb_sweep():
    """Dec 22 (Vince: prices as fresh as possible at the arb venues). Most 3%+ arbs first show 6-24 h before the game, where props were
    pulled every 45 min to 4 h. A sweep re-pulls core markets from his venues only (9 books = half the credits of a full pull) for
    NBA / NFL / NHL games 3-24 h out every 15 minutes, inside its own day budget; arb legs take the sweep's time as their age"""
    import run as R
    from datetime import datetime, timezone
    assert C.PLANS["5m"]["day_cap"] == 175_000
    assert 2 <= len(C.ARB_SWEEP_BOOKS) <= 10 and {"bovada", "novig", "kalshi", "prophetx", "polymarket_us"} <= set(C.ARB_SWEEP_BOOKS)
    assert not any(C.BOOKS[b].get("kind") == "dfs" for b in C.ARB_SWEEP_BOOKS)
    due = R._due_sweep
    assert due("basketball_nba", 8, 40, 16) and due("basketball_nba", 23.9, 200, 9999) and due("americanfootball_nfl", 5, 30, 20)
    assert not due("basketball_nba", 8, 40, 9)             # swept 9 minutes ago (every 10 since Dec 25)
    assert not due("basketball_nba", 8, 10, 9999)          # a full pull 10 minutes ago covers it
    assert due("basketball_nba", 2.5, 40, 40) and not due("basketball_nba", 0.2, 40, 40)   # Dec 25: inside 3 h too, not in the last 15 min
    assert due("basketball_nba", 25, 300, 300)             # Dec 24: the sweep reaches 36 h now (the next day's slate overnight)
    assert not due("basketball_nba", 37, 300, 300)         # past 36 h: the board has no props to merge into yet
    assert not due("basketball_ncaab", 8, 300, 300)        # leagues with almost no arbs on the record are left out
    now = datetime(2026, 12, 23, 9, 30, tzinfo=timezone.utc)            # 1:30 AM Pacific, Dec 23
    st = {"sweep": {"day": "2026-12-22", "used": 34000}}
    assert R._sweep_room(st, now) == C.ARB_SWEEP_DAY_MAX                  # a new Pacific day starts a new budget
    st = {"sweep": {"day": "2026-12-23", "used": C.ARB_SWEEP_DAY_MAX - 120}}
    assert R._sweep_room(st, now) == 120
    R._sweep_spend(st, now, 200); assert R._sweep_room(st, now) == 0 and st["sweep"]["used"] == C.ARB_SWEEP_DAY_MAX + 80
    # the freshest of the full pull and the sweep is what an arb leg's age is measured from; lines are untouched
    p = R._arb_pulled({"lines": {"basketball_nba": "2026-12-23T09:00:00Z"}, "events": {"g1": "2026-12-23T08:10:00Z", "g2": "2026-12-23T09:20:00Z"},
                       "eventsA": {"g1": "2026-12-23T09:25:00Z", "g2": "2026-12-23T09:00:00Z", "g3": "2026-12-23T09:26:00Z"}})
    assert p["events"] == {"g1": "2026-12-23T09:25:00Z", "g2": "2026-12-23T09:20:00Z", "g3": "2026-12-23T09:26:00Z"}
    assert p["lines"] == {"basketball_nba": "2026-12-23T09:00:00Z"}
    # a sweep's payload replaces only the books and markets it carries: the sharp books' quotes from the full pull stay
    old = {"id": "g1", "bookmakers": [{"key": "pinnacle", "markets": [{"key": "player_points", "outcomes": [1]}]},
                                      {"key": "bovada", "markets": [{"key": "player_points", "outcomes": [2]}, {"key": "alternate_spreads", "outcomes": [3]}]}]}
    new = {"id": "g1", "bookmakers": [{"key": "bovada", "markets": [{"key": "player_points", "outcomes": [9]}]}]}
    m = {b["key"]: {k["key"]: k["outcomes"] for k in b["markets"]} for b in R._merge_event(old, new)["bookmakers"]}
    assert m == {"pinnacle": {"player_points": [1]}, "bovada": {"player_points": [9], "alternate_spreads": [3]}}


def test_arb_digest():
    """Dec 22 (Vince: learn each day what comes available and when). One phone message a morning with yesterday's arbs at his bar:
    how many, which venue pairs, when they first showed, how far from the game, how long they lasted and how much they took"""
    import oppreport as OR
    import alerts as A
    import tempfile
    from datetime import datetime, timezone
    def row(first, v, best_conf, life, ms, lead, k="arb", conf=True, lg="NBA", mk="player_points", who="Some Player"):
        return {"first": first, "k": k, "lg": lg, "mk": mk, "prop": mk.startswith("player_"), "v": v, "best": best_conf or 0.05, "bestConf": best_conf,
                "conf": conf, "ms": ms, "lead": lead, "life": life, "key": f"g|{who}|{mk}|{k}|a|b"}
    rows = [row("2026-12-21T08:10:00+00:00", ["novig", "polymarket_us"], 0.041, 200, 150, 14, who="A"),  # 12:10 AM PT
            row("2026-12-21T09:30:00+00:00", ["polymarket_us", "novig"], 0.035, 100, 250, 12, who="B"),  # same pair, other order
            row("2026-12-21T20:05:00+00:00", ["bovada", "novig"], 0.062, 40, 700, 4, who="Top Arb"),    # 12:05 PM PT
            row("2026-12-22T01:00:00+00:00", ["bovada", "novig"], 0.031, 10, 300, 0.5, who="C"),        # 5 PM PT, under an hour out
            row("2026-12-21T22:30:00+00:00", ["bovada", "novig"], 0.045, 20, 400, 2, who="Top Arb"),    # the same arb, back on the board later
            row("2026-12-21T23:00:00+00:00", ["bovada", "polymarket_us"], 0.033, 50, 0, 5, who="D"),    # a Polymarket leg with no size read
            row("2026-12-21T21:00:00+00:00", ["bovada", "kalshi"], 0.02, 30, 100, 3, who="E"),          # under the 3% bar
            row("2026-12-21T21:00:00+00:00", ["bovada", "kalshi"], None, 30, 100, 3, conf=False, who="F"),   # never confirmed
            row("2026-12-21T21:00:00+00:00", ["fanduel", "prophetx"], 0.05, 30, 100, 3, k="middle")]    # a middle, not an arb
    dg = OR.day_digest(rows, 0.03)
    # Dec 23: rows from before the live check was recorded count only without a Polymarket leg (every one of those re-checked
    # that night failed: no money at the price), so A, B and D are in "did not survive", not in the count
    assert dg["n"] == 2 and dg["seen"] == 7 and dg["conf"] == 6            # one opportunity counts once, however often it came back
    assert dg["pairs"] == [{"k": "Bovada + Novig", "n": 2, "life": 35.0, "stake": 500.0}]
    assert dg["parts"] == {"12-6 AM": 0, "6 AM-noon": 0, "noon-6 PM": 2, "6 PM-12": 0}                 # by when it was first seen
    assert dg["leads"] == {"Under 1 h": 1, "1-6 h": 1}
    assert dg["best"]["bestConf"] == 0.062
    text = "\n".join(dg["lines"])
    assert "Bovada + Novig 2" in text and "6.2%" in text and "Top Arb" in text and "$700" in text and "noon-6 PM 2" in text
    assert "4 more showed 3%+ on the board and did not pass a live check (3 with a Polymarket price" in text and dg["failed"] == 4 and dg["pmFailed"] == 3, text
    # rows written once the check is recorded: only a pair that passed its live re-check at the bar counts, at the re-checked numbers
    new = [dict(row("2026-12-23T09:00:00+00:00", ["bovada", "prophetx"], 0.07, 30, 900, 15, who="Passed"), ok=True, bestOk=0.052, msOk=310, fail=None),
           dict(row("2026-12-23T09:10:00+00:00", ["novig", "polymarket_us"], None, 60, None, 15, conf=False, who="Dust"), ok=False, bestOk=None, fail="pm", best=0.09),
           dict(row("2026-12-23T09:20:00+00:00", ["polymarket_us", "prophetx"], 0.05, 45, 200, 15, who="PolyReal"), ok=True, bestOk=0.034, msOk=120, fail=None),
           dict(row("2026-12-23T09:30:00+00:00", ["bovada", "novig"], 0.04, 12, 500, 15, who="Moved"), ok=False, bestOk=None, fail="moved"),
           dict(row("2026-12-23T09:40:00+00:00", ["bovada", "novig"], None, 5, None, 15, conf=False, who="Unchecked"), ok=False, bestOk=None, fail=None, best=0.04)]
    dn = OR.day_digest(new, 0.03)
    assert dn["n"] == 2 and dn["failed"] == 3 and dn["pmFailed"] == 1 and dn["best"]["key"].split("|")[1] == "Passed"
    tn = "\n".join(dn["lines"])
    assert "5.2%" in tn and "7.0%" not in tn and "$310" in tn and "Bovada + ProphetX 1" in tn and "Polymarket US + ProphetX 1" in tn
    assert "3 more showed 3%+ on the board and did not pass a live check (1 with a Polymarket price" in tn
    # the stamp itself: after the re-check, the open entry carries what passed (or why it failed) into the day's record
    dd2 = tempfile.mkdtemp(); os.makedirs(os.path.join(dd2, "latest"))
    json.dump({"k1": {"first": "t", "pulls": 2, "last": "t", "k": "arb", "conf": False, "bestConf": None, "best": 0.08},
               "k2": {"first": "t", "pulls": 1, "last": "t", "k": "arb", "conf": False, "best": 0.09},
               "k3": {"first": "t", "pulls": 1, "last": "t", "k": "arb", "conf": True, "best": 0.05, "ok": True, "bestOk": 0.04, "msOk": 90}},
              open(os.path.join(dd2, "latest", "opps_seen.json"), "w"))
    n_st = OR.arb_checked(dd2, [
        {"key": "k1", "kind": "arb", "profit": 0.051, "maxStake": 240, "maxProfit": 12.2, "confirmed": True, "verified": {"ok": True, "profit": 0.051}},
        {"key": "k2", "kind": "arb", "profit": 0.09, "confirmed": False, "verified": {"ok": False, "why": "Polymarket US fills $50 only at -520 (its top price holds $0): -2.1% there", "src": "book"}},
        {"key": "k3", "kind": "arb", "profit": 0.03, "confirmed": False, "verified": {"ok": False, "why": "prices moved: Bovada now -125"}},
        {"key": "k9", "kind": "arb", "profit": 0.03, "verified": {"ok": True, "profit": 0.03}}])
    st2 = json.load(open(os.path.join(dd2, "latest", "opps_seen.json")))
    assert n_st == 3 and st2["k1"]["ok"] and st2["k1"]["bestOk"] == 0.051 and st2["k1"]["msOk"] == 240 and st2["k1"]["conf"] and st2["k1"]["bestConf"] == 0.051
    assert st2["k2"]["ok"] is False and st2["k2"]["fail"] == "pm" and st2["k3"]["ok"] and st2["k3"]["bestOk"] == 0.04 and st2["k3"]["fail"] == "moved"
    prev = st2["k1"]            # and the stamps ride from one run's entry to the next
    ent = OR.arb_ent({"kind": "arb", "profit": 0.02, "legs": [{"book": "novig"}, {"book": "bovada"}], "confirmed": False}, prev, {"first": "t", "pulls": 3, "last": "t2"}, datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc))
    assert ent["ok"] and ent["bestOk"] == 0.051 and ent["msOk"] == 240
    assert OR.day_digest([], 0.03)["n"] == 0
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "latest")); os.makedirs(os.path.join(d, "track", "arbs"))
    with open(os.path.join(d, "track", "arbs", "2026-12-21.jsonl"), "w") as f:
        f.write("\n".join(json.dumps(r) for r in rows) + "\n")
    sent = []
    keep = (A._cfg, A._post)
    A._cfg = lambda _d: {"topic": "t", "quietStart": 23, "quietEnd": 7, "minArb": 0.03}
    A._post = lambda cfg, title, body, **kw: sent.append((title, body))
    try:
        assert A.arb_digest(d, datetime(2026, 12, 22, 14, 30, tzinfo=timezone.utc)) == 0 and not sent        # 6:30 AM Pacific: quiet hours
        assert A.arb_digest(d, datetime(2026, 12, 22, 15, 40, tzinfo=timezone.utc)) == 1                     # 7:40 AM: yesterday's digest
        assert "2 held up at 3%+" in sent[0][0] and "Bovada + Novig 2" in sent[0][1], sent
        assert A.arb_digest(d, datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)) == 0 and len(sent) == 1   # once a day
        A._cfg = lambda _d: {"topic": "t", "digest": False}
        assert A.arb_digest(d, datetime(2026, 12, 23, 16, 0, tzinfo=timezone.utc)) == 0 and len(sent) == 1   # switched off
    finally:
        A._cfg, A._post = keep


def test_kalshi_direct_soonest_first():
    """Dec 22: the Kalshi read asked for tickers in alphabetical order inside a 20 s budget, so NBA filled it and no NHL prop and
    few NFL ones ever got Kalshi's own price (1,092 NHL quotes on the feed's 15-minute-old price). Soonest games go first now"""
    import direct as D
    import novig as NV, time
    from datetime import datetime, timezone
    asked = []
    old = (D.kalshi.get, NV.have_key, D.prophetx.mode, D.POLY_DIRECT)
    try:
        D.kalshi.get = lambda path, params=None, **kw: (asked.append(params["tickers"].split(",")), {"markets": []})[1]
        NV.have_key = lambda: False
        D.prophetx.mode = lambda: None
        D.POLY_DIRECT = False
        q = lambda t: {"book": "kalshi", "prices": {"Over": {"kt": t + ":yes"}, "Under": {"kt": t + ":no"}}}
        late = {"id": "a", "commence": "2026-12-24T01:00:00Z", "rows": [{"quotes": [q("KXAAA-LATE-1")]}, {"quotes": [q("KXAAA-LATE-2")]}]}
        soon = {"id": "z", "commence": "2026-12-23T01:00:00Z", "rows": [{"quotes": [q("KXZZZ-SOON-1")]}]}
        live = {"id": "s", "commence": "2026-12-22T23:00:00Z", "rows": [{"quotes": [q("KXLIVE-1")]}]}       # started: never overlaid, so not read
        D.load([], [late, live, soon], datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc), log=lambda *_: None)
        assert asked and asked[0] == ["KXZZZ-SOON-1", "KXAAA-LATE-1", "KXAAA-LATE-2"], asked
        assert D.KALSHI_BUDGET_S >= 35
    finally:
        D.kalshi.get, NV.have_key, D.prophetx.mode, D.POLY_DIRECT = old


def test_no_risk_middle_alert_is_not_urgent():
    """Dec 22 (Vince): a no-risk middle still goes out at any hour, but as an ordinary high-priority alert like an arb, not an
    urgent one (ntfy priority 5 breaks through Do Not Disturb)"""
    import alerts as A
    import tempfile
    from datetime import datetime, timezone
    d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "latest"))
    sent = []
    keep = (A._cfg, A._post)
    A._cfg = lambda _d: {"topic": "t"}
    A._post = lambda cfg, title, body, **kw: sent.append((title, kw))
    try:
        leg = lambda b, lab: {"book": b, "name": b, "label": lab, "am": 110}
        o = {"kind": "middle", "free": True, "confirmed": True, "verified": {"ok": True, "at": "2026-12-23T01:00:00+00:00"}, "worst": 0.004, "pMiddle": 0.08,
             "ev": 0.05, "league": "NBA", "matchup": "A @ B", "stakes": [0.5, 0.5], "legs": [leg("bovada", "X Over 20.5"), leg("novig", "X Under 21.5")]}
        assert A.send(d, datetime(2026, 12, 23, 1, 5, tzinfo=timezone.utc), opps=[o], log=lambda *_: None) == 1
        title, kw = sent[0]
        assert "no-risk middle" in title and kw["priority"] == 4 and "rotating_light" not in kw["tags"], sent
    finally:
        A._cfg, A._post = keep


def test_moving_market_arb_alerts_when_rechecked():
    """Dec 23 (Vince: "I need them right away"). Overnight a Bovada + ProphetX arb passed its live re-check at 3.1% with $430 to
    take on three runs in a row and never alerted: "market on the move" kept it unconfirmed. A moving market is when an arb
    opens (one venue has not followed yet), and the re-check has just read both prices: it goes out, with the warning. Any
    other doubt (a proxy venue, a poor check-in record) still holds it."""
    import alerts as A
    import tempfile
    from datetime import datetime, timezone
    d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "latest"))
    sent = []
    keep = (A._cfg, A._post)
    A._cfg = lambda _d: {"topic": "t", "minArb": 0.03}
    A._post = lambda cfg, title, body, **kw: sent.append((title, body))
    try:
        leg = lambda b, lab: {"book": b, "name": b.title(), "label": lab, "am": 110}
        def arb(player, why, ok=True):
            return {"kind": "arb", "confirmed": not why, "why": why, "verified": {"ok": ok, "at": "2026-12-23T09:01:00+00:00"}, "profit": 0.0306, "league": "NBA",
                    "matchup": "A @ B", "stakes": [0.5, 0.5], "maxStake": 428.1, "maxProfit": 13.1,
                    "legs": [leg("bovada", f"{player} Over 8.5 rebounds"), leg("prophetx", f"{player} Under 8.5 rebounds")]}
        moving = arb("Jarrett Allen", ["market on the move (main number moved (8.5 / 9.5) in the last 45 min): prices likely changed"])
        proxy = arb("Proxy Guy", ["market on the move (x)", "FanDuel Predicts price is borrowed from its sportsbook: check the app lists it"])
        unchecked = arb("No Check", ["market on the move (x)"], ok=False)
        assert A.send(d, datetime(2026, 12, 23, 9, 2, tzinfo=timezone.utc), opps=[moving, proxy, unchecked], log=lambda *_: None) == 1
        assert len(sent) == 1 and "Jarrett Allen" in sent[0][1] and "Proxy Guy" not in sent[0][1] and "No Check" not in sent[0][1]
        assert "market moved in the last 45 min" in sent[0][1].lower(), sent[0][1]
    finally:
        A._cfg, A._post = keep


def test_direct_live_prices():
    """Dec 22 (Vince: live odds straight from the exchanges). The pre-game overlay must never touch a started game (its live price
    against a pre-game fair read as a huge edge, Dec 17), but the live run asks for exactly that: live=True reads a started game's
    exchange books and lays them over the feed's live quotes, ids kept so the slip link still works"""
    import direct as D
    import novig as NV, time
    from datetime import datetime, timezone
    asked = []
    mk = {"ticker": "KXNHL-LAKMIN-LAK", "status": "active", "yes_ask_dollars": "0.3000", "no_ask_dollars": "0.7200", "yes_ask_size_fp": "500", "yes_bid_size_fp": "400"}
    old = (D.kalshi.get, NV.have_key, D.prophetx.mode, D.POLY_DIRECT)
    def doc():
        pe = lambda side, cost: {"kt": "KXNHL-LAKMIN-LAK:" + side, "cost": cost, "am": 150, "dec": round(1 / cost, 3)}
        return {"id": "g", "commence": "2026-12-23T01:08:00Z", "links": {}, "lines": [{"market": "h2h", "outcomes": ["Los Angeles Kings", "Minnesota Wild"],
                "fair": {"Los Angeles Kings": 0.25, "Minnesota Wild": 0.75},
                "quotes": [{"book": "kalshi", "name": "Kalshi", "venue": True, "stale": False,
                            "prices": {"Los Angeles Kings": pe("yes", 0.40), "Minnesota Wild": pe("no", 0.66)}}]}]}
    try:
        D.kalshi.get = lambda path, params=None, **kw: (asked.append(params["tickers"]), {"markets": [mk]})[1]
        NV.have_key = lambda: False
        D.prophetx.mode = lambda: None
        D.POLY_DIRECT = False
        now = datetime(2026, 12, 23, 2, 0, tzinfo=timezone.utc)          # 52 minutes into the game
        g = doc()
        bk = D.load([g], [], now, log=lambda *_: None)
        D.overlay([g], [], bk, now, log=lambda *_: None)
        assert not asked and "src" not in g["lines"][0]["quotes"][0]["prices"]["Los Angeles Kings"]          # pre-game path: untouched
        g = doc()
        bk = D.load([g], [], now, log=lambda *_: None, live=True)
        D.overlay([g], [], bk, now, log=lambda *_: None, live=True)
        pe = g["lines"][0]["quotes"][0]["prices"]["Los Angeles Kings"]
        assert asked == ["KXNHL-LAKMIN-LAK"] and pe["src"] == "direct" and pe["kt"].endswith(":yes") and 0.30 <= pe["cost"] < 0.33, (asked, pe)
        assert pe["feedCost"] == 0.40 and g["lines"][0]["bestVenue"]["Los Angeles Kings"]["cost"] == pe["cost"]
        assert round(pe["edge"], 3) == round(0.25 - pe["cost"], 3)        # against the live fair on the row
    finally:
        D.kalshi.get, NV.have_key, D.prophetx.mode, D.POLY_DIRECT = old


def test_box_self_update():
    """Dec 23: the always-on box never left the code it was cloned with. run._engine_changed fetched the new tip with --depth 1, which
    cuts the history between the box's commit and the tip, so the start script's `git pull --ff-only` failed ("Not possible to
    fast-forward", swallowed by `|| true`) on every restart: the minute scan never ran there. The loop now moves the checkout
    itself (fetch + reset), after which the old start script's pull is a no-op."""
    import subprocess, tempfile, run
    d = tempfile.mkdtemp()
    sh = lambda cmd, cwd: subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True)
    sh("git init -q -b main origin && cd origin && git config user.email a@b.c && git config user.name t && mkdir engine site && echo 1 > engine/a.py "
       "&& echo 1 > site/x.js && git add -A && git commit -qm one", d)
    sh(f"git clone -q --depth 1 file://{d}/origin app", d)
    app = os.path.join(d, "app")
    assert run._self_update(app) is False                                   # nothing new: stay up
    sh("echo 2 > site/x.js && git commit -qam site", os.path.join(d, "origin"))
    assert run._self_update(app) is False and open(os.path.join(app, "site", "x.js")).read().strip() == "1"     # a site-only change: no restart
    sh("echo 2 > engine/a.py && git commit -qam two && echo 3 > engine/a.py && git commit -qam three", os.path.join(d, "origin"))
    assert run._self_update(app) is True and open(os.path.join(app, "engine", "a.py")).read().strip() == "3"
    assert sh("git pull -q --ff-only", app).returncode == 0                 # what the box's start script runs next: harmless now
    assert run._self_update(app) is False
    # a box already stuck the old way (shallow fetch done, pull refused) recovers on its next check
    sh("echo 4 > engine/a.py && git commit -qam four", os.path.join(d, "origin"))
    sh("git fetch -q --depth 1 origin main", app)
    assert sh("git pull -q --ff-only", app).returncode != 0
    assert run._self_update(app) is True and open(os.path.join(app, "engine", "a.py")).read().strip() == "4"
    assert "reset" in open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(run.__file__))), "tools", "gcp", "setup.sh")).read().split("run-fast.sh <<'RUN'")[1].split("RUN")[0]


def test_sportsbook_page_links():
    """Dec 22: the feed's game page for Bovada (and Fliff) is kept, so an arb's sportsbook leg, the one placed first, has a button"""
    ev = {"bookmakers": [{"key": "bovada", "link": "https://www.bovada.lv/sports/basketball/nba/x"}, {"key": "novig", "link": "https://novig.com/event-markets/y"},
                         {"key": "pinnacle", "link": "https://www.pinnacle.com/z"}, {"key": "fliff", "link": "https://sports.getfliff.com/markets/1"}, {"key": "kalshi"}]}
    assert build.venue_links(ev) == {"bovada": "https://www.bovada.lv/sports/basketball/nba/x", "novig": "https://novig.com/event-markets/y",
                                     "fliff": "https://sports.getfliff.com/markets/1"}


def test_minute_arb_scan():
    """Dec 22 (Vince: catch the arbs that live 15 minutes). The full run lists the two-way rows that are within a few points of an
    arb between an exchange side and the best other venue on the opposite side; the fast loop re-reads those exchange prices every
    minute and names the ones that now cross; the watcher re-checks the sportsbook leg for 1 credit and alerts if it holds"""
    import arbscan as AS
    import fastbooks as FB
    def quote(book, kind, over, under, **ids):
        pr = {"Over": {"cost": over, "am": 100, **{k: v + ":o" if k == "kt" else v for k, v in ids.items() if k != "onid"}},
              "Under": {"cost": under, "am": 100, **({"nid": ids["onid"]} if ids.get("onid") else {}), **({"kt": ids["kt"] + ":u"} if ids.get("kt") else {})}}
        return {"book": book, "name": book.title(), "kind": kind, "venue": True, "stale": False, "prices": pr}
    row = {"player": "Dan Gafford", "point": 10.5, "outcomes": ["Over", "Under"], "fair": {"Over": 0.52, "Under": 0.48},
           "quotes": [quote("novig", "exchange", 0.535, 0.50, nid="n-over", onid="n-under"),
                      quote("bovada", "book", 0.56, 0.475),
                      quote("draftkings", "book", 0.60, 0.40),                       # a proxy venue's borrowed price: never a leg
                      {**quote("fliff", "book", 0.60, 0.30), "stale": True}]}       # stale: never a leg
    far = {"player": "Far Away", "point": 5.5, "outcomes": ["Over", "Under"], "fair": {"Over": 0.5, "Under": 0.5},
           "quotes": [quote("novig", "exchange", 0.56, 0.56, nid="f-over", onid="f-under"), quote("bovada", "book", 0.55, 0.55)]}
    doc = lambda gid, start, rows: {"id": gid, "league": "NBA", "sport": "basketball_nba", "home": "Warriors", "away": "Mavericks", "commence": start,
                                    "market": "player_points", "rows": rows, "links": {"novig": "https://novig.com/events/0123456789abcdef0123456789",
                                                                                 "bovada": "https://www.bovada.lv/sports/basketball/nba/x"}}
    now = "2026-12-23T01:00:00Z"
    w = AS.watch([], [doc("g1", "2026-12-23T03:40:00Z", [row, far]), doc("g0", "2026-12-23T00:10:00Z", [row])], now)
    assert [x["k"] for x in w] == ["w|g1|player_points|10.5|Dan Gafford|Over|novig"], [x["k"] for x in w]        # started game and the far row left out
    x = w[0]
    assert x["book"] == "novig" and x["nid"] == "n-over" and x["onid"] == "n-under" and x["w"]["ob"] == "bovada" and x["w"]["oc"] == 0.475
    assert x["w"]["sp"] == "basketball_nba" and x["w"]["o2"] == "Under" and x["w"]["c0"] == 0.535
    src = FB.source([], [], now, watch=w)
    r = src["rows"][0]
    assert r["k"] == x["k"] and r["v"] == "novig" and r["nid"] == "n-over" and r["onid"] == "n-under" and r["w"]["ob"] == "bovada"
    # a fresh Novig price of 49.5c against Bovada's 47.5c: 3% under a dollar -> an arb; at 53c: nothing
    c = AS.candidates(src, {r["k"]: {"c": 0.495, "am": 102, "av": 180}}, "2026-12-23T01:01:00Z", bar=0.01)
    assert len(c) == 1 and abs(c[0]["profit"] - (1 / 0.97 - 1)) < 1e-6 and c[0]["av"] == 180 and c[0]["legs"][0]["book"] == "novig" and c[0]["legs"][1]["book"] == "bovada"
    assert c[0]["legs"][0]["label"] == "Dan Gafford Over 10.5 points" and c[0]["legs"][1]["label"] == "Dan Gafford Under 10.5 points"
    assert AS.candidates(src, {r["k"]: {"c": 0.53}}, now) == [] and AS.candidates(src, {r["k"]: 0}, now) == [] and AS.candidates(src, {}, now) == []
    # the sportsbook leg, re-read from a one-market feed payload: Bovada's Under still 2.105 (47.5c) -> holds; moved to 1.87 -> gone
    pay = lambda dec: {"bookmakers": [{"key": "bovada", "markets": [{"key": "player_points", "outcomes": [
        {"name": "Over", "description": "Dan Gafford", "point": 10.5, "price": 1.80}, {"name": "Under", "description": "Dan Gafford", "point": 10.5, "price": dec},
        {"name": "Under", "description": "Someone Else", "point": 10.5, "price": 3.0}]}]}]}
    assert abs(AS.book_cost(pay(2.105), c[0]) - 1 / 2.105) < 1e-4            # costs are kept to four places, like every price
    v = AS.recheck(c[0], pay(2.105), bar=0.02)
    assert v["ok"] and abs(v["profit"] - (1 / (0.495 + 1 / 2.105) - 1)) < 1e-3
    v = AS.recheck(c[0], pay(1.87), bar=0.02)
    assert not v["ok"] and "moved" in v["why"]
    assert not AS.recheck(c[0], {"bookmakers": []}, bar=0.02)["ok"]
    # Dec 23: the first morning of the scan made 46 re-checks and passed none. A prop at a ladder number sits in the book's
    # "<market>_alternate" market in the feed; the re-check asked for the base market only and matched its exact key, so
    # such a leg always read as "no longer lists it". Both keys are asked for and matched, as the full run's re-check does.
    alt_pay = {"bookmakers": [{"key": "bovada", "markets": [
        {"key": "player_points", "outcomes": [{"name": "Under", "description": "Dan Gafford", "point": 12.5, "price": 1.9}]},
        {"key": "player_points_alternate", "outcomes": [{"name": "Under", "description": "Dan Gafford", "point": 10.5, "price": 2.105}]}]}]}
    assert AS.markets(c[0]) == ["player_points", "player_points_alternate"] and AS.recheck(c[0], alt_pay, bar=0.02)["ok"]
    assert AS.markets({"market": "alternate_spreads", "legs": [{}, {}]}) == ["alternate_spreads"] and AS.reason({"ok": False, "why": "Bovada moved to 53.5c: -2.0% now"}) == "moved"
    assert AS.reason({"ok": False, "why": "Bovada no longer lists it"}) == "gone" and AS.reason({"ok": True}) == "held"
    # legs are named the way the ledger grades them, so a pair found by the scan can be logged and settles itself
    L0, L1 = c[0]["legs"]
    assert (L0["market"], L0["side"], L0["point"], L0["player"], L0["gameId"]) == ("player_points", "Over", 10.5, "Dan Gafford", "g1")
    assert (L1["market"], L1["side"], L1["point"], L1["player"]) == ("player_points", "Under", 10.5, "Dan Gafford") and abs(L1["dec"] - 1 / 0.475) < 1e-3
    assert abs(L0["dec"] - 1 / 0.495) < 1e-3 and c[0]["kind"] == "arb"
    # two exchanges on one row: both sides are re-read, so the pair is priced from two fresh books, listed once, and needs no feed call;
    # a spread's away side carries its own number; a leg under 10c or over 90c is a far alternate, not an arb worth a minute's notice
    sp = {"market": "spreads", "point": -6.5, "outcomes": ["Warriors", "Mavericks"], "fair": {"Warriors": 0.5, "Mavericks": 0.5},
          "quotes": [quote("novig", "exchange", 0.50, 0.51, nid="s-home", onid="s-away"), quote("kalshi", "exchange", 0.515, 0.505, kt="KXSPREAD")]}
    for q0 in sp["quotes"]:
        q0["prices"] = {"Warriors": q0["prices"]["Over"], "Mavericks": q0["prices"]["Under"]}
    alt = {"market": "alternate_spreads", "point": -14.5, "outcomes": ["Warriors", "Mavericks"], "fair": {"Warriors": 0.05, "Mavericks": 0.95},
           "quotes": [quote("novig", "exchange", 0.04, 0.93, nid="a-home", onid="a-away"), quote("bovada", "book", 0.05, 0.945)]}
    for q0 in alt["quotes"]:
        q0["prices"] = {"Warriors": q0["prices"]["Over"], "Mavericks": q0["prices"]["Under"]}
    g = {"id": "g2", "league": "NBA", "sport": "basketball_nba", "home": "Warriors", "away": "Mavericks", "commence": "2026-12-23T03:40:00Z",
         "lines": [sp, alt, {**sp, "market": "spreads_q1"}, {**sp, "market": "alternate_totals_h1"}, {**sp, "market": "spreads_p1"}], "links": {}}       # periods: books settle them differently, never an arb here
    w2 = AS.watch([g], [], now)
    assert sorted(x["k"] for x in w2) == ["w|g2|spreads|-6.5||Mavericks|kalshi", "w|g2|spreads|-6.5||Mavericks|novig", "w|g2|spreads|-6.5||Warriors|kalshi",
                                         "w|g2|spreads|-6.5||Warriors|novig"], sorted(x["k"] for x in w2)
    by = {x["k"]: x for x in w2}
    assert by["w|g2|spreads|-6.5||Mavericks|novig"]["w"]["lab"] == "Mavericks +6.5" and by["w|g2|spreads|-6.5||Mavericks|novig"]["w"]["olab"] == "Warriors -6.5"
    assert by["w|g2|spreads|-6.5||Warriors|novig"]["w"]["ok"] == "w|g2|spreads|-6.5||Mavericks|kalshi"
    assert by["w|g2|spreads|-6.5||Mavericks|novig"]["w"]["oid"] == {"kt": "KXSPREAD:o"}             # the other exchange's own ids ride along
    one = AS.candidates(FB.source([], [], now, watch=[by["w|g2|spreads|-6.5||Mavericks|novig"]]), {"w|g2|spreads|-6.5||Mavericks|novig": {"c": 0.45}}, now)
    assert len(one) == 1 and not one[0]["both"] and one[0]["legs"][1]["kt"] == "KXSPREAD:o" and one[0]["legs"][1]["exch"]
    assert (one[0]["legs"][0]["side"], one[0]["legs"][0]["point"], one[0]["legs"][1]["side"], one[0]["legs"][1]["point"]) == ("Mavericks", 6.5, "Warriors", -6.5)
    s2 = FB.source([], [], now, watch=w2)
    q2 = {"w|g2|spreads|-6.5||Warriors|novig": {"c": 0.48, "av": 300}, "w|g2|spreads|-6.5||Mavericks|kalshi": {"c": 0.49, "av": 90},
          "w|g2|spreads|-6.5||Mavericks|novig": {"c": 0.53}, "w|g2|spreads|-6.5||Warriors|kalshi": {"c": 0.52}}
    c2 = AS.candidates(s2, q2, now)
    assert len(c2) == 1 and c2[0]["both"] and abs(c2[0]["profit"] - (1 / 0.97 - 1)) < 1e-6 and c2[0]["av"] == 90, c2
    assert {l["book"] for l in c2[0]["legs"]} == {"novig", "kalshi"} and all(l["exch"] for l in c2[0]["legs"])
    # Dec 23: a Polymarket side has a price but no size in the fast read (its top of book often holds cents), so pairs with one
    # rank behind sized pairs however big they look, and only the pairs actually taken for a re-check are marked handled
    pmq = quote("polymarket_us", "exchange", 0.40, 0.45, pm="m-x")
    pmq["prices"]["Over"]["pm"], pmq["prices"]["Under"]["pm"] = "m-x:long", "m-x:short"
    rowp = {"player": "Poly Guy", "point": 3.5, "outcomes": ["Over", "Under"], "fair": {"Over": 0.5, "Under": 0.5},
            "quotes": [quote("novig", "exchange", 0.53, 0.53, nid="p-over", onid="p-under"), pmq]}
    wp = AS.watch([], [doc("g1", "2026-12-23T03:40:00Z", [rowp, row])], now)
    assert wp[0]["k"] == "w|g1|player_points|10.5|Dan Gafford|Over|novig" and len(wp) == 5, [x["k"] for x in wp]      # 1c from an arb beats a "7c through" pair with a Polymarket leg
    sp_ = FB.source([], [], now, watch=wp)
    cp = AS.candidates(sp_, {x["k"]: {"c": x["w"]["c0"] - 0.045, **({"av": 200} if x["book"] != "polymarket_us" else {})} for x in wp}, now)
    assert [("polymarket_us" in (c_["legs"][0]["book"], c_["legs"][1]["book"])) for c_ in cp] == [False, True, True], [(c_["k"], c_["profit"]) for c_ in cp]
    assert cp[1]["profit"] > cp[0]["profit"]
    stf = {}
    assert [c_["k"] for c_ in AS.fresh(stf, cp, now, 0.02, limit=1)] == [cp[0]["k"]] and list(stf["seen"]) == [cp[0]["k"]]
    assert [c_["k"] for c_ in AS.fresh(stf, cp, now, 0.02, limit=1)] == [cp[1]["k"]]
    # each arb alerts once, and only while the day's re-check budget lasts
    st = {}
    assert AS.fresh(st, c, "2026-12-23T01:01:00Z", min_profit=0.02) == c and AS.fresh(st, c, "2026-12-23T01:02:00Z", min_profit=0.02) == []
    assert AS.fresh({}, c, now, min_profit=0.05) == []
    # the watcher's step: one feed call for the Bovada leg (one market, one book), an alert with the sportsbook button first
    import alerts as AL
    import tempfile
    from datetime import datetime, timezone
    dd = tempfile.mkdtemp()
    os.makedirs(os.path.join(dd, "config")), os.makedirs(os.path.join(dd, "latest"))
    json.dump({"topic": "t", "minArb": 0.02}, open(os.path.join(dd, "config", "alerts.json"), "w"))
    class Api:
        used_run, calls = 0, []
        def event_odds(self, sport, gid, markets, regions=None, bookmakers=None):
            self.calls.append((sport, gid, tuple(markets), tuple(bookmakers)))
            self.used_run += 1
            return pay(2.105)
    sent, keep = [], AL._post
    AL._post = lambda cfg, title, body, **kw: sent.append((title, body, kw))
    try:
        t1 = datetime(2026, 12, 23, 1, 1, 30, tzinfo=timezone.utc)
        assert c[0]["legs"][0]["vl"].startswith("https://novig.com/") and c[0]["legs"][0]["exch"]
        assert AS.run_watch(dd, t1, c, Api()) == 1 and Api.calls == [("basketball_nba", "g1", ("player_points", "player_points_alternate"), ("bovada",))]
        title, body, kw = sent[0]
        assert title.startswith("ARB +3.") and "Dan Gafford Under 10.5 points" in body and "Bovada" in body and "$180 on offer at Novig" in body, (title, body)
        # each leg's own value at our fair (52% Over): Bovada's Under at 2.105 is the side below fair, Novig's Over the one above
        assert abs(c[0]["legs"][1]["fair"] - 0.48) < 1e-9 and "Value at our fair is on Novig's side (EV +5.1%)" in body, body
        acts = json.loads(kw["actions"])           # the sportsbook's page first (placed first), then the exchange with the bet in its slip
        assert kw["priority"] == 4 and [x["label"] for x in acts] == ["1. Bovada", "2. Novig slip"] and acts[0]["url"].startswith("https://www.bovada.lv/")
        assert "n-over" in acts[1]["url"]
        # what was alerted is kept for the site: the pair with the sportsbook leg at its re-checked price and when it was checked
        hit = AS.hits(json.load(open(os.path.join(dd, "latest", "arbscan_state.json"))), t1)
        assert len(hit) == 1 and hit[0]["k"] == c[0]["k"] and hit[0]["verified"] == {"ok": True, "at": "2026-12-23T01:01:30Z"}
        assert abs(hit[0]["legs"][1]["dec"] - 2.105) < 1e-3 and hit[0]["legs"][1]["am"] == 110 and hit[0]["legs"][1]["age"] == 0 and hit[0]["profit"] > 0.03
        assert AS.hits(json.load(open(os.path.join(dd, "latest", "arbscan_state.json"))), t1.replace(minute=20)) == []       # 15 minutes: gone
        assert AS.run_watch(dd, t1, c, Api()) == 0 and len(Api.calls) == 1                      # the same arb is not re-checked or re-sent
        stale = [{**c[0], "k": "other", "at": "2026-12-23T00:50:00Z"}]                           # found 11 minutes ago: too old to act on
        thin = [{**c[0], "k": "thin", "av": 12}]
        assert AS.run_watch(dd, t1, stale + thin, Api()) == 0 and len(Api.calls) == 1
        # Dec 23 (Vince: the alert's Bovada price is wrong a decent chunk of the time): the feed gave no time for that price, so
        # the alert can only say it was re-checked; when the feed says its Bovada price is 27 minutes old, the title and the
        # text say so and tell him to open Bovada first
        assert title.endswith("(minute scan)") and "Bovada re-checked just now. Place the sportsbook leg first." in body, (title, body)
        class OldApi(Api):
            def event_odds(self, sport, gid, markets, regions=None, bookmakers=None):
                p = pay(2.105)
                p["bookmakers"][0]["markets"][0]["last_update"] = "2026-12-23T00:34:30Z"
                return p
        n0, dd2 = len(sent), tempfile.mkdtemp()                # its own data folder: the counts checked below stay this test's
        os.makedirs(os.path.join(dd2, "config")), os.makedirs(os.path.join(dd2, "latest"))
        json.dump({"topic": "t", "minArb": 0.02}, open(os.path.join(dd2, "config", "alerts.json"), "w"))
        assert AS.run_watch(dd2, t1, [{**c[0], "k": "oldprice"}], OldApi()) == 1 and len(sent) == n0 + 1
        title2, body2, _ = sent[-1]
        assert title2.endswith("(minute scan, Bovada 27m old)"), title2
        assert "Bovada's price is 27 min old in the feed: open Bovada and check it before you place the other leg." in body2, body2
        assert "Place the sportsbook leg first" not in body2
        st2 = json.load(open(os.path.join(dd2, "latest", "arbscan_state.json")))
        assert st2["ages"] == {"old": 1} and [h["legs"][1].get("bookAge") for h in AS.hits(st2, t1)] == [27.0], st2["ages"]
        assert json.load(open(os.path.join(dd, "latest", "arbscan_state.json")))["ages"] == {"noage": 1}
        sent.pop()
        # a Polymarket leg has no size in the fast read: its book is read first, and a leg that holds a few dollars never alerts
        pmc = {**c2[0], "k": "pm", "at": "2026-12-23T01:01:00Z", "av": None,
               "legs": [{**c2[0]["legs"][0], "avail": 300}, {**c2[0]["legs"][1], "book": "polymarket_us", "name": "Polymarket US", "pm": "nba-x-spread:short", "cost": 0.49}]}
        pmc["legs"][1].pop("avail", None), pmc["legs"][1].pop("kt", None)
        class Gw:
            def __init__(self, qty): self.qty, self.asked = qty, []
            def book(self, mslug):
                self.asked.append(mslug)
                return {"bids": [{"px": {"value": "0.56"}, "qty": str(self.qty)}], "offers": []}      # buying the short side costs 1 - 0.56, plus the fee
        n_sent, thin_gw = len(sent), Gw(40)
        assert AS.run_watch(dd, t1, [pmc], Api(), gw=thin_gw) == 0 and thin_gw.asked == ["nba-x-spread"] and len(sent) == n_sent and len(Api.calls) == 1
        deep_gw = Gw(900)
        assert AS.run_watch(dd, t1, [{**pmc, "k": "pm2"}], Api(), gw=deep_gw) == 1 and len(Api.calls) == 1 and "on offer" in sent[-1][1]
        hp = AS.hits(json.load(open(os.path.join(dd, "latest", "arbscan_state.json"))), t1)[-1]
        assert hp["legs"][1]["avail"] in (395, 396) and 0.46 < hp["legs"][1]["cost"] < 0.47 and hp["av"] == 300, (hp["av"], hp["legs"][1]["avail"], hp["legs"][0].get("avail"))
        sent.pop()
        # a re-check that fails (Bovada moved) is tried again after 20 minutes, not every minute and not never
        class Moved(Api):
            def event_odds(self, *a, **k):
                Api.calls.append("moved")
                self.used_run += 1
                return pay(1.87)
        mv = [{**c[0], "k": "moved"}]
        assert AS.run_watch(dd, t1, mv, Moved()) == 0 and Api.calls[-1] == "moved" and len(Api.calls) == 2
        assert AS.run_watch(dd, t1.replace(minute=10), [{**mv[0], "at": "2026-12-23T01:09:30Z"}], Moved()) == 0 and len(Api.calls) == 2
        assert AS.run_watch(dd, t1.replace(minute=25), [{**mv[0], "at": "2026-12-23T01:24:30Z"}], Moved()) == 0 and len(Api.calls) == 3
        Api.calls[:] = Api.calls[:1]
        t1 = t1.replace(minute=26)
        c2[0]["at"] = "2026-12-23T01:25:30Z"
        assert AS.run_watch(dd, t1, c2, Api()) == 1 and len(Api.calls) == 1 and "both read from their own books" in sent[-1][1]      # no feed call
        st = json.load(open(os.path.join(dd, "latest", "arbscan_state.json")))
        assert st["used"] == 3 and st["checked"] == 3 and st["sent"] == 3 and st["day"] == "2026-12-22"
        assert st["res"] == {"held": 3, "moved": 2, "size": 1}, st["res"]              # what each check found, for the log and the digest
    finally:
        AL._post = keep
    # one pass of the loop: the source is read, the watched Novig side is priced from its book, and the crossing pair is written
    # as its own small piece for the watcher
    store = {"pre/fastsrcAt": "t1", "pre/fastsrc": json.dumps(src)}
    class Ref:
        def __init__(self, path): self.path = path
        def get(self): return store.get(self.path)
        def update(self, d): store.update({f"{self.path}/{k}": v for k, v in d.items()})
    class Bk:
        ok = {"novig": True}
        def take(self, v, ids, other, eid): return (0.48, 250) if ids.get("nid") == "n-over" else None
    lp, keep_books = FB.Loop("/nonexistent", log=lambda *_: None, who="test"), FB.books
    lp._ref = Ref
    FB.books = lambda src, now, skip=(), log=print: Bk()
    try:
        res = lp.step()
    finally:
        FB.books = keep_books
    got = FB.unz(store["pre/arbfast"])
    assert res[0] == 1 and "minute scan 1 watched, 1 crossing" in res[3], res
    assert got["n"] == 1 and len(got["arbs"]) == 1 and got["arbs"][0]["legs"][1]["book"] == "bovada" and got["arbs"][0]["av"] == 250, got
    assert got["arbs"][0]["profit"] > 0.03 and FB.unz(store["pre/fast"])["q"] == {}
    # the scan's own record: each arb is followed from the pass it was first seen to the pass it was gone, then written once
    tr, rows = {}, []
    T = lambda m, sec=0: datetime(2026, 12, 23, 1, m, sec, tzinfo=timezone.utc)
    at = lambda m: T(m).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows += AS.track(tr, [{**c[0], "at": at(1)}], T(1, 20))
    rows += AS.track(tr, [{**c[0], "at": at(2), "profit": 0.045}], T(2, 20))
    rows += AS.track(tr, [{**c[0], "at": at(2), "profit": 0.045}], T(3, 20))          # the same read seen again (no new pass): not counted twice
    rows += AS.track(tr, [{**c[0], "at": at(6), "profit": 0.02}], T(6, 20))
    assert rows == [] and tr["open"][c[0]["k"]]["n"] == 3
    rows += AS.track(tr, [], T(7, 20))                                                    # one quiet minute is not the end
    assert rows == []
    rows += AS.track(tr, [], T(10, 30))
    assert len(rows) == 1 and tr["open"] == {}
    r0 = rows[0]
    assert r0["first"] == at(1) and r0["last"] == at(6) and r0["life"] == 5 and r0["best"] == 0.045 and r0["v"] == ["bovada", "novig"]
    assert r0["lg"] == "NBA" and r0["prop"] and r0["mk"] == "player_points" and r0["lead"] == 159 and r0["day"] == "2026-12-22" and r0["av"] == 180
    sm = AS.day_summary([r0, {**r0, "k": "b", "best": 0.012, "life": 1}, {**r0, "k": "c", "best": 0.06, "life": 11, "v": ["kalshi", "novig"], "sent": True}], bar=0.03)
    assert sm["n"] == 2 and sm["seen"] == 3 and sm["sent"] == 1 and sm["life"] == 8 and sm["lines"][0].startswith("Minute scan: 2 at 3%+"), sm
    assert "Bovada + Novig 1" in " ".join(sm["lines"]) and AS.day_summary([], 0.03)["lines"] == []
    # the watcher's fallback (Dec 23): when another writer keeps pre/fast fresh but nobody refreshes pre/arbfast (the box on old
    # code), the watcher reads the watched rows itself: only the scan's piece is written, the other writer's prices are left alone
    store2 = {"pre/fastsrcAt": "t1", "pre/fastsrc": json.dumps(FB.source([{"gameId": "g1", "market": "h2h", "side": "Warriors", "book": "kalshi", "kt": "KX:yes", "fair": 0.5,
                                                                             "commence": "2026-12-23T03:40:00Z"}], [], now, watch=w)),
              "pre/fast": "theirs", "pre/fastAt": "box|" + datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
    class Ref2(Ref):
        def get(self): return store2.get(self.path)
        def update(self, d): store2.update({f"{self.path}/{k}": v for k, v in d.items()})
    asked = []
    lp2 = FB.Loop("/nonexistent", log=lambda *_: None, who="watch")
    lp2._ref = Ref2
    FB.books = lambda src, now, skip=(), log=print: (asked.append([r["k"] for r in src["rows"]]), Bk())[1]
    try:
        assert lp2.other_writer() and lp2.scan_stale()                      # the box writes prices, nobody writes the scan
        res2 = lp2.step(scan_only=True)
        assert store2["pre/fast"] == "theirs" and store2["pre/fastAt"].startswith("box|")
        got2 = FB.unz(store2["pre/arbfast"])
        assert len(got2["arbs"]) == 1 and got2["by"] == "watch" and asked == [[r["k"] for r in src["rows"]]] and "scan only" in res2[3], res2
        assert store2["pre/arbfastAt"].startswith("watch|") and lp2.scan_stale()      # its own stamp: it keeps the scan, so every pass (Dec 27)
        store2["pre/arbfastAt"] = "box|" + store2["pre/arbfastAt"].split("|", 1)[1]
        assert not lp2.scan_stale()                                          # another writer's fresh scan: stand down
        store2["pre/arbfastAt"] = "box|2026-12-23T01:00:00Z"
        assert lp2.scan_stale()
    finally:
        FB.books = keep_books
    # the fast loop keeps the watch rows' prices out of what the site downloads every 20 seconds
    assert FB.public({"w|g1|x": {"c": 0.5}, "g1|h2h|Home|||novig": {"c": 0.4}}) == {"g1|h2h|Home|||novig": {"c": 0.4}}


def test_feed_dropout():
    """a venue that vanishes from every league's line pull (Dec 21: no Novig in the feed for seven hours, unnoticed) is flagged
    after 30 minutes, once, and cleared when it is back; thin coverage and a slate running off are not outages"""
    import feedwatch as FW
    from datetime import datetime, timedelta, timezone
    t0 = datetime(2026, 12, 21, 16, 40, tzinfo=timezone.utc)
    def game(lg, i, books, start_h=6.0, t=t0):
        return {"id": f"{lg}{i}", "league": lg, "commence": (t + timedelta(hours=start_h)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "lines": [{"market": "h2h", "quotes": [{"book": b} for b in books]}]}
    def board(books_nba, books_nhl, t, n_nba=10, n_nhl=5, kalshi_ncaab=2):
        docs = [game("NBA", i, books_nba, t=t) for i in range(n_nba)] + [game("NHL", i, books_nhl, t=t) for i in range(n_nhl)]
        docs += [game("NCAAB", i, ["pinnacle"] + (["kalshi"] if i < kalshi_ncaab else []), t=t) for i in range(60)]
        at = {"basketball_nba": t.isoformat(), "icehockey_nhl": t.isoformat(), "basketball_ncaab": t.isoformat()}
        return docs, at
    full = ["pinnacle", "novig", "prophetx"]
    st = {}
    st, down, ev = FW.step(st, FW.collect(*board(full, full, t0), t0), t0)
    assert down == [] and ev == []
    t1 = t0 + timedelta(minutes=10)
    st, down, ev = FW.step(st, FW.collect(*board(["pinnacle", "prophetx"], ["pinnacle", "prophetx"], t1), t1), t1)
    assert down == [] and ev == [], (down, ev)                       # ten minutes: one odd pull is not an outage
    t2 = t0 + timedelta(minutes=40)
    st, down, ev = FW.step(st, FW.collect(*board(["pinnacle", "prophetx"], ["pinnacle", "prophetx"], t2, kalshi_ncaab=0), t2), t2)
    assert [d["venue"] for d in down] == ["novig"] and down[0]["leagues"] == ["NBA", "NHL"] and down[0]["since"] == t0.isoformat(), down
    assert [(k, v["venue"]) for k, v in ev] == [("down", "novig")], ev   # Kalshi on 2 of 60 college games was never tracked
    t3 = t0 + timedelta(minutes=50)
    st, down, ev = FW.step(st, FW.collect(*board(["pinnacle", "prophetx"], ["pinnacle", "prophetx"], t3), t3), t3)
    assert [d["venue"] for d in down] == ["novig"] and ev == []      # still down: said once
    t4 = t0 + timedelta(hours=7)
    st, down, ev = FW.step(st, FW.collect(*board(full, full, t4), t4), t4)
    assert down == [] and [(k, v["venue"]) for k, v in ev] == [("back", "novig")], (down, ev)
    # one league with a slate running off (4 games left) is not enough to call it
    st = {}
    st, _, _ = FW.step(st, FW.collect(*board(full, ["pinnacle"], t0), t0), t0)
    t5 = t0 + timedelta(minutes=45)
    docs, at = board(["pinnacle"], ["pinnacle"], t5, n_nba=4)
    st, down, ev = FW.step(st, FW.collect(docs, at, t5), t5)
    assert down == [], down
    # a league whose lines were not pulled lately says nothing either way
    st = {}
    st, _, _ = FW.step(st, FW.collect(*board(full, full, t0), t0), t0)
    docs, at = board(["pinnacle"], ["pinnacle"], t5)
    at = {k: t0.isoformat() if k != "basketball_ncaab" else v for k, v in at.items()}
    t6 = t0 + timedelta(hours=2)
    st, down, ev = FW.step(st, FW.collect(docs, at, t6), t6)
    assert down == [], down


def test_feed_alert():
    """a venue missing from the odds feed alerts once (held through quiet hours, sent in the morning if it is still out),
    says when it is back, and stays quiet for the books that carry no weight"""
    import alerts as A
    import tempfile
    from datetime import datetime, timezone
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "latest"))
    sent = []
    keep = (A._cfg, A._post)
    A._cfg = lambda _d: {"topic": "t", "quietStart": 23, "quietEnd": 7}
    A._post = lambda cfg, title, body, **kw: sent.append((title, body))
    try:
        nv = {"venue": "novig", "name": "Novig", "leagues": ["NBA", "NHL"], "since": "2026-12-21T16:47:00+00:00"}
        fl = {"venue": "fliff", "name": "Fliff", "leagues": ["NHL"], "since": "2026-12-21T16:47:00+00:00"}
        day = datetime(2026, 12, 21, 17, 33, tzinfo=timezone.utc)
        assert A.feed([nv, fl], [("down", nv), ("down", fl)], d, day) == 1 and len(sent) == 1, sent
        assert sent[0][0] == "Novig dropped out of the odds feed" and "NBA, NHL" in sent[0][1] and "8:47 AM" in sent[0][1], sent[0]
        assert A.feed([nv, fl], [], d, day) == 0 and len(sent) == 1                                   # once
        back = dict(nv, back="2026-12-21T23:48:00+00:00")
        assert A.feed([], [("back", back)], d, datetime(2026, 12, 21, 23, 48, tzinfo=timezone.utc)) == 1 and sent[1][0] == "Novig is back on the odds feed", sent
        px = {"venue": "prophetx", "name": "ProphetX", "leagues": ["NBA"], "since": "2026-12-22T08:10:00+00:00"}
        night = datetime(2026, 12, 22, 8, 45, tzinfo=timezone.utc)                                    # 12:45 AM Pacific: held
        assert A.feed([px], [("down", px)], d, night) == 0 and len(sent) == 2
        assert A.feed([px], [], d, datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)) == 1 and len(sent) == 3   # still out at 7:30 AM
    finally:
        A._cfg, A._post = keep


def test_arb_alert_says_how_old_the_sportsbook_price_is_and_fliff_is_out():
    """Dec 23 (Vince: the minute scan's Bovada prices are wrong a decent chunk of the time; Fliff takes no single picks). The feed
    re-reads Bovada's props every few minutes at best: across the saved pulls of Dec 23, 42% of its prop quotes were more than
    5 minutes old when we pulled (a quarter 25+ minutes; Pinnacle and Novig under one), and the re-check called that price
    "re-checked just now". The re-check now reads the quote's own time, the alert's title and text say how old the sportsbook's
    price is, and an old one says to open the book first. Nothing is held on age alone: a real arb is a book that has not moved.
    Fliff is out of every arb list (finder, minute scan, arb sweep)."""
    import arbscan as AS
    import oppverify as OV
    import opps as OP
    from datetime import datetime, timezone, timedelta
    now = datetime(2026, 12, 24, 0, 0, tzinfo=timezone.utc)
    cand = {"market": "player_points", "player": "Dan Gafford",
            "legs": [{"book": "novig", "name": "Novig", "cost": 0.495}, {"book": "bovada", "name": "Bovada", "side": "Under", "point": 10.5}]}
    def pay(mins):
        m = {"key": "player_points", "outcomes": [{"name": "Under", "description": "Dan Gafford", "point": 10.5, "price": 2.105}]}
        if mins is not None:
            m["last_update"] = (now - timedelta(minutes=mins)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"bookmakers": [{"key": "bovada", "markets": [m]}]}
    v = AS.recheck(cand, pay(1), 0.02, now)
    assert v["ok"] and v["age"] == 1.0 and abs(v["oc"] - 1 / 2.105) < 1e-4, v
    v = AS.recheck(cand, pay(27), 0.02, now)
    assert v["ok"] and v["age"] == 27.0, v                                  # still an alert: the price may be right, the alert says its age
    assert AS.recheck(cand, pay(None), 0.02, now)["age"] is None and AS.recheck(cand, pay(1), 0.02)["age"] is None
    assert OV.age_tag("Bovada", 1.0) == "Bovada 1m" and OV.age_tag("Bovada", 27.4) == "Bovada 27m old" and OV.age_tag("Bovada", None) == ""
    assert OV.age_tag("Bovada", 0.2) == "Bovada <1m" and OV.age_tag("Bovada", 75) == "Bovada 75m old"
    assert OV.age_line("Bovada", 1.0) == "Bovada's price was read 1 min ago."
    assert OV.age_line("Bovada", 27.4) == "Bovada's price is 27 min old in the feed: open Bovada and check it before you place the other leg."
    assert OV.age_line("Bovada", None) == "" and OV.OLD_MIN == 5 and OV.age_line("Bovada", 5.0).startswith("Bovada's price was read 5 min")
    # the full run's alert: a sportsbook leg whose re-pulled price is old says so; an exchange leg never does
    legs = [{"book": "novig", "name": "Novig", "bookAge": 30.0}, {"book": "bovada", "name": "Bovada", "bookAge": 12.0}]
    assert OV.age_notes(legs) == ["Bovada's price is 12 min old in the feed: open Bovada and check it before you place the other leg."]
    assert OV.age_notes([legs[0], {**legs[1], "bookAge": 2.0}]) == [] and OV.age_notes([legs[0], {**legs[1], "bookAge": None}]) == []
    # Fliff: no single picks there, so it is never an arb leg and the arb sweep does not pull it
    assert "fliff" in C.ARB_SKIP and "fliff" not in C.ARB_SWEEP_BOOKS and {"bovada", "novig", "kalshi", "prophetx", "polymarket_us"} <= set(C.ARB_SWEEP_BOOKS)
    def quote(book, kind, over, under, **ids):
        pr = {"Over": {"cost": over, "am": 100, **({"nid": ids["nid"]} if ids.get("nid") else {})},
              "Under": {"cost": under, "am": 100, **({"nid": ids["onid"]} if ids.get("onid") else {})}}
        return {"book": book, "name": book.title(), "kind": kind, "venue": True, "stale": False, "prices": pr}
    row = {"player": "Dan Gafford", "point": 10.5, "outcomes": ["Over", "Under"], "fair": {"Over": 0.52, "Under": 0.48},
           "quotes": [quote("novig", "exchange", 0.48, 0.54, nid="n-over", onid="n-under"), quote("bovada", "book", 0.56, 0.49),
                      quote("fliff", "book", 0.60, 0.44)]}                 # Fliff has the cheapest Under: not taken
    doc = {"id": "g1", "league": "NBA", "sport": "basketball_nba", "home": "Warriors", "away": "Mavericks", "commence": "2026-12-24T03:40:00Z",
           "market": "player_points", "rows": [row], "links": {}}
    w = AS.watch([], [doc], "2026-12-24T00:00:00Z")
    assert [(x["book"], x["w"]["ob"], x["w"]["oc"]) for x in w] == [("novig", "bovada", 0.49)], w
    found = OP.find([], [doc], "2026-12-24T00:00:00Z", pulled={"events": {"g1": "2026-12-24T00:00:00Z"}})
    assert found and all(l["book"] != "fliff" for o in found for l in o["legs"]), found
    row["quotes"] = [row["quotes"][0], row["quotes"][2]]                    # only Novig and Fliff quote it: no arb at all
    assert AS.watch([], [doc], "2026-12-24T00:00:00Z") == []
    assert OP.find([], [doc], "2026-12-24T00:00:00Z", pulled={"events": {"g1": "2026-12-24T00:00:00Z"}}) == []


def test_bovada_own_prices_against_the_feed():
    """Dec 23 (Vince: reading Bovada's page directly is ok if it works). The feed names the game page and gives each outcome's own
    id, so the book's price for a leg is found by id, with no name matching. This checks the reading and the comparison; whether
    a run can reach the page at all is what mode bovprobe finds out."""
    import bovada as BV
    from datetime import datetime, timezone
    assert BV.path_of("https://www.bovada.lv/sports/basketball/nba/dallas-mavericks-sacramento-kings-202612232200") == \
        "/services/sports/event/coupon/events/A/description/basketball/nba/dallas-mavericks-sacramento-kings-202612232200"
    assert BV.path_of("https://www.bovada.lv/sports/basketball/nba/x-y-1?a=1") == BV.BASE + "/basketball/nba/x-y-1"
    assert BV.path_of("https://www.bovada.lv/sports/basketball") is None and BV.path_of(None) is None and BV.path_of("https://x.com/a") is None
    doc = [{"events": [{"id": "35054221", "displayGroups": [{"markets": [
        {"id": "m1", "description": "Total Points - Caleb Martin (DAL)", "outcomes": [
            {"id": "2518494153", "description": "Over", "price": {"decimal": "1.380", "american": "-265", "handicap": "5.5"}},
            {"id": "2518494152", "description": "Under", "price": {"decimal": "3.100", "american": "+210", "handicap": "5.5"}},
            {"id": "999", "description": "Suspended", "price": {}}]}]}]}]}]
    outs = BV.outcomes(doc)
    assert set(outs) == {"2518494153", "2518494152"} and outs["2518494152"] == {"dec": 3.1, "am": "+210", "pt": 5.5, "desc": "Under", "mkt": "Total Points - Caleb Martin (DAL)"}, outs      # mkt since Dec 25
    assert BV.outcomes({"weird": {"nest": [{"id": 7, "price": {"decimal": 2}}]}}) == {"7": {"dec": 2.0, "am": None, "pt": None, "desc": None}}
    ev = {"bookmakers": [{"key": "novig", "markets": [{"key": "player_points", "outcomes": [{"name": "Over", "price": 1.4, "sid": "2518494153"}]}]},
                         {"key": "bovada", "markets": [
        {"key": "player_points", "last_update": "2026-12-24T00:33:00Z", "outcomes": [
            {"name": "Over", "description": "Caleb Martin", "price": 1.38, "point": 5.5, "sid": "2518494153"},
            {"name": "Under", "description": "Caleb Martin", "price": 2.9, "point": 5.5, "sid": "2518494152"},      # the book is at 3.10 now
            {"name": "Over", "description": "Gone Player", "price": 1.9, "point": 9.5, "sid": "111"},                 # the book dropped it
            {"name": "Over", "description": "No Id", "price": 1.9, "point": 9.5}]},
        {"key": "h2h", "last_update": "2026-12-24T00:59:00Z", "outcomes": [{"name": "Dallas Mavericks", "price": 2.0, "sid": "7"}]}]}]}
    r = BV.compare(ev, {**outs, "7": {"dec": 2.0}}, datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc))
    assert (r["feed"], r["matched"], r["same"], r["moved"], r["gone"], r["props"], r["propsMoved"]) == (4, 3, 2, 1, 1, 2, 1), r
    assert r["movedAge"] == [27.0] and sorted(r["sameAge"]) == [1.0, 27.0]
    assert (r["ptSame"], r["ptDiff"], r["ptNone"]) == (2, 0, 0), r          # the two Caleb Martin sides: Bovada's handicap = the feed's point
    assert BV.compare({}, outs)["feed"] == 0 and BV._med([3, 1, 2]) == 2 and BV._med([]) is None and BV._med([1, 2]) == 1.5


def test_minute_scan_checks_bovada_on_its_own_page():
    """Dec 23 (Vince: "How can we speed up bovada read?"; the 3% bar stays). The probe showed a run can read Bovada's game page
    (0.4-0.9 s, 99% of the feed's quotes found by Bovada's own outcome id) and that 21-38% of the feed's Bovada prices we held
    were not Bovada's price any more. So the quote keeps Bovada's outcome id, the scan's pair carries it with the game page, and
    the re-check before an alert reads Bovada itself: no credit, no feed age. The feed re-check stays as the fallback."""
    import arbscan as AS
    import bovada as BV
    import tempfile
    from datetime import datetime, timezone
    # 1. the quote keeps Bovada's own outcome id
    bms = [{"key": "bovada", "title": "Bovada", "markets": [{"key": "player_points", "last_update": "2026-12-24T00:00:00Z", "outcomes": [
        {"name": "Over", "description": "Dan Gafford", "price": 1.80, "point": 10.5, "sid": "111"},
        {"name": "Under", "description": "Dan Gafford", "price": 2.105, "point": 10.5, "sid": 222}]}]}]
    L = build._collect(bms, "player_points", lambda o: ((o["description"], o["point"]), o["name"], o["point"]))
    q = list(L.values())[0]["quotes"]["bovada"]
    assert q["bs"] == {"Over": "111", "Under": "222"}, q.get("bs")
    line = {}
    build._finish_line(line, list(list(L.values())[0]["quotes"].values()), ["Over", "Under"])
    assert line["quotes"][0]["prices"]["Under"]["bsid"] == "222" and line["quotes"][0]["prices"]["Over"]["bsid"] == "111"
    # 2. the scan's pair carries it, with the game page
    def quote(book, kind, over, under, **ids):
        pr = {"Over": {"cost": over, "am": 100, **({"nid": ids["nid"]} if ids.get("nid") else {}), **({"bsid": ids["bo"]} if ids.get("bo") else {})},
              "Under": {"cost": under, "am": 100, **({"nid": ids["onid"]} if ids.get("onid") else {}), **({"bsid": ids["bu"]} if ids.get("bu") else {})}}
        return {"book": book, "name": book.title(), "kind": kind, "venue": True, "stale": False, "prices": pr}
    page = "https://www.bovada.lv/sports/basketball/nba/dallas-mavericks-golden-state-warriors-202612232240"
    row = {"player": "Dan Gafford", "point": 10.5, "outcomes": ["Over", "Under"], "fair": {"Over": 0.52, "Under": 0.48},
           "quotes": [quote("novig", "exchange", 0.535, 0.50, nid="n-over", onid="n-under"), quote("bovada", "book", 0.56, 0.475, bo="111", bu="222")]}
    doc = {"id": "g1", "league": "NBA", "sport": "basketball_nba", "home": "Warriors", "away": "Mavericks", "commence": "2026-12-24T06:40:00Z",
           "market": "player_points", "rows": [row], "links": {"bovada": page}}
    w = AS.watch([], [doc], "2026-12-24T01:00:00Z")
    assert len(w) == 1 and w[0]["w"]["oid"] == {"bsid": "222"} and w[0]["w"]["ovl"] == page, w
    import fastbooks as FB
    src = FB.source([], [], "2026-12-24T01:00:00Z", watch=w)
    c = AS.candidates(src, {w[0]["k"]: {"c": 0.495, "am": 102, "av": 180}}, "2026-12-24T01:01:00Z", bar=0.01)
    leg = c[0]["legs"][1]
    assert leg["book"] == "bovada" and leg["bsid"] == "222" and leg["vl"] == page and "exch" not in leg, leg
    # 3. the re-check against Bovada's own prices
    outs = {"222": {"dec": 2.105, "am": "+110", "pt": 10.5, "desc": "Under"}}
    v = AS.recheck_own(c[0], outs, 0.02)
    assert v["ok"] and v["src"] == "own" and v["age"] == 0 and abs(v["oc"] - 1 / 2.105) < 1e-4 and AS.reason(v) == "held", v
    v = AS.recheck_own(c[0], {"222": {"dec": 1.87, "pt": 10.5}}, 0.02)
    assert not v["ok"] and AS.reason(v) == "moved" and "Bovada moved to 53.5c" in v["why"], v
    v = AS.recheck_own(c[0], {"222": {"dec": 2.4, "pt": 11.5}}, 0.02)            # same id, another number: not the bet any more
    assert not v["ok"] and AS.reason(v) == "moved" and "line" in v["why"], v
    assert AS.recheck_own(c[0], {"222": {"dec": 2.105, "pt": None}}, 0.02)["ok"]    # no number on the page (a ladder outcome): the id is the bet
    v = AS.recheck_own(c[0], {"999": {"dec": 2.0}}, 0.02)
    assert not v["ok"] and AS.reason(v) == "gone", v
    # 4. bovada.read: one call a game page a pass, None when the page does not answer
    calls = []
    real_get, real_post = BV.get, None
    def fake_get(path, params="lang=en", timeout=10):
        calls.append(path)
        return (200, [{"events": [{"displayGroups": [{"markets": [{"outcomes": [
            {"id": "222", "description": "Under", "price": {"decimal": fake_get.dec, "american": "+110", "handicap": "10.5"}}]}]}]}]}], 1000, 0.5)
    fake_get.dec = "2.105"
    import alerts as AL
    sent = []
    real_post = AL._post
    try:
        BV.get = fake_get
        cache = {}
        assert BV.read(page, cache) == {"222": {"dec": 2.105, "am": "+110", "pt": 10.5, "desc": "Under"}} and BV.read(page, cache) and len(calls) == 1
        assert BV.read("https://www.bovada.lv/sports/basketball", cache) is None and BV.read(None, cache) is None and len(calls) == 1
        BV.get = lambda *a, **k: (403, None, 0, 0.1)
        assert BV.read(page, {}) is None
        # 5. the watcher: a pair with a Bovada id is checked on Bovada's page, the feed is not asked, and the alert says so
        BV.get = fake_get
        AL._post = lambda cfg, title, text, **kw: sent.append((title, text, kw))
        class Api:
            used_run, calls = 0, []
            def event_odds(self, sport, gid, markets, regions=None, bookmakers=None):
                Api.calls.append(gid)
                self.used_run += 2
                return {"bookmakers": [{"key": "bovada", "markets": [{"key": "player_points", "last_update": "2026-12-24T01:00:30Z", "outcomes": [
                    {"name": "Under", "description": "Dan Gafford", "point": 10.5, "price": 2.105}]}]}]}
        dd = tempfile.mkdtemp()
        os.makedirs(os.path.join(dd, "config")), os.makedirs(os.path.join(dd, "latest"))
        json.dump({"topic": "t", "minArb": 0.02}, open(os.path.join(dd, "config", "alerts.json"), "w"))
        t1 = datetime(2026, 12, 24, 1, 1, 30, tzinfo=timezone.utc)
        assert AS.run_watch(dd, t1, [dict(c[0])], Api()) == 1 and Api.calls == [] and len(sent) == 1
        title, body, _ = sent[0]
        assert title.endswith("(minute scan, Bovada live)"), title
        assert "Bovada read from its own page just now. Place the sportsbook leg first." in body, body
        st = json.load(open(os.path.join(dd, "latest", "arbscan_state.json")))
        assert st["ages"] == {"live": 1} and st.get("used", 0) == 0 and st["res"] == {"held": 1}, st
        assert AS.hits(st, t1)[0]["legs"][1]["bookAge"] == 0 and AS.hits(st, t1)[0]["legs"][1]["own"] is True
        # Bovada has moved: no alert, no credit, counted as moved
        fake_get.dec = "1.87"
        assert AS.run_watch(dd, t1, [{**c[0], "k": "k2"}], Api()) == 0 and Api.calls == [] and len(sent) == 1
        assert json.load(open(os.path.join(dd, "latest", "arbscan_state.json")))["res"] == {"held": 1, "moved": 1}
        # the page does not answer from this runner: the feed re-check, as before
        BV.get = lambda *a, **k: (403, None, 0, 0.1)
        assert AS.run_watch(dd, t1, [{**c[0], "k": "k3"}], Api()) == 1 and Api.calls == ["g1"] and len(sent) == 2
        assert sent[1][0].endswith("(minute scan, Bovada 1m)"), sent[1][0]
        st = json.load(open(os.path.join(dd, "latest", "arbscan_state.json")))
        assert st["ages"] == {"live": 1, "fresh": 1} and st["bv"] == {"ok": 2, "fail": 1}, (st["ages"], st.get("bv"))
        # cfg bovadaDirect: false turns the page read off
        json.dump({"topic": "t", "minArb": 0.02, "bovadaDirect": False}, open(os.path.join(dd, "config", "alerts.json"), "w"))
        BV.get = fake_get
        fake_get.dec = "2.105"
        n = len(calls)
        assert AS.run_watch(dd, t1, [{**c[0], "k": "k4"}], Api()) == 1 and len(calls) == n and Api.calls == ["g1", "g1"]
    finally:
        BV.get, AL._post = real_get, real_post


def test_fast_pass_reads_bovada_pages_for_watched_games():
    """Dec 23 (Vince: "Yes build the bovada read"). The minute scan priced a watched pair with the exchange's fresh price against
    the Bovada price of the last full pull, so a Bovada move that MADE an arb was not seen until the feed caught up, and one that
    ended an arb still listed it. Each fast pass now reads Bovada's own page for the watched games (closest to an arb first, a
    page at most every BV_EVERY_S, BV_PAGES a pass) and the pair is priced with Bovada's price that minute."""
    import arbscan as AS
    import bovada as BV
    import fastbooks as FB
    P = lambda n: f"https://www.bovada.lv/sports/basketball/nba/away-home-{n}"
    def wrow(k, page, bsid, oc, pt=10.5):
        return {"k": k, "v": "novig", "nid": "n" + k, "onid": "m" + k, "f": 0.52,
                "w": {"o": "Over", "o2": "Under", "c0": 0.5, "ob": "bovada", "on": "Bovada", "oc": oc, "oam": 110, "sp": "basketball_nba", "g": "g" + k,
                      "lg": "NBA", "mu": "A @ B", "t": "2026-12-24T06:40:00Z", "mk": "player_points", "pt": pt, "pl": "P " + k, "tm": None, "lab": "x",
                      "olab": "y", "vl": None, "ovl": page, "p": pt, "p2": pt, **({"oid": {"bsid": bsid}} if bsid else {})}}
    a, b = wrow("a", P(1), "1", 0.475), wrow("b", P(2), "2", 0.52)
    src, q, t = {"rows": [a, b]}, {"a": {"c": 0.495, "am": 102, "av": 180}, "b": {"c": 0.495, "am": 102}}, "2026-12-24T01:01:00Z"
    board = AS.candidates(src, q, t)
    assert [c["k"] for c in board] == ["a"] and "own" not in board[0]["legs"][1]                     # as before: the last pull's Bovada price
    assert [c["k"] for c in AS.candidates(src, q, t, own={})] == ["a"]                             # no page read: the same
    assert AS.candidates(src, q, t, own={"1": {"dec": 1.87, "pt": 10.5}}) == []                     # Bovada has moved away: not an arb
    assert AS.candidates(src, q, t, own={"1": None}) == []                                           # page read, Bovada dropped it
    assert AS.candidates(src, q, t, own={"1": {"dec": 2.2, "pt": 11.5}}) == []                      # same id at another number
    got = AS.candidates(src, q, t, own={"1": {"dec": 2.2, "pt": 10.5}, "2": {"dec": 2.105, "pt": None}})
    assert [c["k"] for c in got] == ["a", "b"], [c["k"] for c in got]                               # b: an arb only at Bovada's price now
    la, lb = got[0]["legs"][1], got[1]["legs"][1]
    assert la["own"] is True and abs(la["cost"] - 1 / 2.2) < 1e-5 and la["am"] == 120 and la["dec"] == 2.2 and la["bsid"] == "1", la
    assert lb["own"] is True and abs(got[1]["profit"] - (1 / (0.495 + 1 / 2.105) - 1)) < 1e-5 and abs(sum(got[1]["stakes"]) - 1) < 1e-3
    # which pages a pass reads
    c3, d4 = wrow("c", P(3), "3", 0.53), wrow("d", P(4), "4", 0.49)
    nob, sameg = wrow("e", P(5), None, 0.40), wrow("f", P(1), "9", 0.60)        # no Bovada id: its page is never wanted; f shares page 1
    src2 = {"rows": [a, b, c3, d4, nob, sameg]}
    q2 = {"a": {"c": 0.495}, "b": {"c": 0.495}, "c": {"c": 0.495}, "e": {"c": 0.3}, "f": {"c": 0.3}}     # d has no fresh exchange price
    seen = []
    def read(link):
        seen.append(link[-1])
        return {"1": {"dec": 2.105, "pt": 10.5}, "2": {"dec": 1.9}, "3": {"dec": 1.9}}
    st = {}
    own, n = AS.own_pages(src2, q2, st, 1000.0, read=read, pages=2)
    assert seen == ["1", "2"] and n == 2, seen                                  # closest to crossing first: a (3c over), then b (-1.5c)
    assert own == {"1": {"dec": 2.105, "pt": 10.5}, "9": None, "2": {"dec": 1.9}}, own       # f's id is not on page 1: Bovada dropped it
    own, n = AS.own_pages(src2, q2, st, 1020.0, read=read, pages=2)
    assert seen == ["1", "2", "3"] and n == 1 and set(own) == {"1", "9", "2", "3"}             # the page not yet read; the others are kept
    own, n = AS.own_pages(src2, q2, st, 1040.0, read=read, pages=2)
    assert n == 0 and len(seen) == 3 and set(own) == {"1", "9", "2", "3"}                      # nothing due inside BV_EVERY_S
    own, n = AS.own_pages(src2, q2, st, 1000.0 + AS.BV_EVERY_S + 1, read=read, pages=2)
    assert seen[3:] == ["1", "2"] and n == 2                                                  # due again, closest first
    own, n = AS.own_pages(src2, q2, st, 1000.0 + AS.BV_EVERY_S + 1 + AS.BV_KEEP_S + 1, read=lambda link: None, pages=1)
    assert own == {} and n == 0 and st["stop"] > 0                                           # the page did not answer: old reads dropped, no more knocking
    calls = []
    own, n = AS.own_pages(src2, q2, st, 1000.0 + AS.BV_EVERY_S + AS.BV_KEEP_S + 30, read=lambda link: calls.append(link))
    assert calls == [] and own == {} and n == 0                                              # cooling off
    own, n = AS.own_pages(src2, q2, st, st["stop"] + 1, read=read, pages=6)
    assert n == 3 and "1" in own                                                            # and back
    assert AS.own_pages({**src2, "bvOff": True}, q2, {}, 1000.0, read=read) == ({}, 0)        # cfg bovadaDirect: false travels in the source
    assert FB.source([], [], t, watch=[], bv_off=True)["bvOff"] is True and "bvOff" not in FB.source([], [], t, watch=[])
    # the fast pass end to end: the scan's piece carries the pair at Bovada's own price
    store = {"pre/fastsrcAt": "t1", "pre/fastsrc": json.dumps(src)}
    class Ref:
        def __init__(self, path): self.path = path
        def get(self): return store.get(self.path)
        def update(self, d): store.update({f"{self.path}/{k}": v for k, v in d.items()})
    class Bk:
        ok = {"novig": True}
        def take(self, v, ids, other, eid): return (0.495, 250)
    lp, keep_books, keep_get = FB.Loop("/nonexistent", log=lambda *_: None, who="test"), FB.books, BV.get
    lp._ref = Ref
    FB.books = lambda src, now, skip=(), log=print: Bk()
    hits = []
    def fake_get(path, params="lang=en", timeout=10):
        hits.append(path)
        return (200, [{"events": [{"displayGroups": [{"markets": [{"outcomes": [
            {"id": "1", "price": {"decimal": "1.870", "american": "-115", "handicap": "10.5"}},
            {"id": "2", "price": {"decimal": "2.105", "american": "+110", "handicap": "10.5"}}]}]}]}]}], 900, 0.4)
    try:
        BV.get, BV.GAP = fake_get, 0
        res = lp.step()
        got = FB.unz(store["pre/arbfast"])
        assert [c["k"] for c in got["arbs"]] == ["b"] and got["arbs"][0]["legs"][1]["own"] is True, [c["k"] for c in got["arbs"]]
        assert len(hits) == 2 and "Bovada 2 page(s) read" in res[3], res
        lp.step()
        assert len(hits) == 2                                                    # the next pass, seconds later: no page is due
    finally:
        FB.books, BV.get, BV.GAP = keep_books, keep_get, 1.0


def test_sharp_books_refresh_between_full_pulls():
    """Dec 25 (Vince: "updating pinnacle and sharp books more frequently and consistently so that we will have more accurate and
    quick edges"). Between full pulls the fair for a game 3-36 h out was 45 min to 4 h old (props) and 30 min to 2 h (lines) while
    his venues' prices were swept every 15 min, so a sharp move showed late and a venue's fresh price was judged against a stale
    fair. Now: (1) the prop sweep carries the sharp books too (Pinnacle, BetOnline, LowVig: still 10 books = 1 unit a market),
    every 10 minutes, inside 3 h as well; (2) a sharp lines sweep re-pulls h2h / spreads / totals from the sharp books and his
    sportsbooks (under 10 books = 3 credits a sport) whenever a sport's lines are over 5 minutes old and its full pull is not
    due, merged into the cached lines; its own day budget, and the full pull's clock, history and closes are untouched."""
    import run as R
    from datetime import datetime, timezone
    assert {"pinnacle", "betonlineag", "lowvig"} <= set(C.ARB_SWEEP_BOOKS) and len(C.ARB_SWEEP_BOOKS) <= 10      # one unit a market
    assert C.ARB_SWEEP_MIN == 10 and C.ARB_SWEEP_HRS == (0.25, 36)
    assert R._due_sweep("basketball_nba", 20, 200, 11) and not R._due_sweep("basketball_nba", 20, 200, 9)
    assert R._due_sweep("basketball_nba", 1.5, 12, 999) and not R._due_sweep("basketball_nba", 1.5, 8, 999)
    # sharp lines sweep
    assert {"pinnacle", "circasports", "betonlineag", "lowvig"} <= set(C.SHARP_LINES_BOOKS) and len(C.SHARP_LINES_BOOKS) <= 10
    assert all(b in C.BOOKS for b in C.SHARP_LINES_BOOKS) and not any(C.BOOKS[b].get("kind") == "dfs" for b in C.SHARP_LINES_BOOKS)
    due = R._due_sharp_lines
    assert due(8, 20, 6) and due(30, 100, 9999) and due(0.5, 6, 9999)
    assert not due(8, 20, 4)            # swept 4 minutes ago
    assert not due(8, 3, 9999)          # a full pull 3 minutes ago covers it
    assert not due(40, 300, 300)        # first game past 36 h: the slow clock is enough
    now = datetime(2026, 12, 25, 15, 0, tzinfo=timezone.utc)            # 7 AM Pacific, Dec 25
    st = {"sharpLines": {"day": "2026-12-24", "used": 7000}}
    assert R._sl_room(st, now) == C.SHARP_LINES_DAY_MAX                  # a new Pacific day, a new budget
    R._sl_spend(st, now, 300); assert st["sharpLines"] == {"day": "2026-12-25", "used": 300} and R._sl_room(st, now) == C.SHARP_LINES_DAY_MAX - 300
    # merging a sweep into the cached lines: swept books' markets replaced, every other book and game kept, new games added
    mk = lambda k, price: {"key": k, "outcomes": [{"name": "H", "price": price}, {"name": "A", "price": 2.0}]}
    old = [{"id": "g1", "commence_time": "2026-12-25T20:00:00Z", "bookmakers": [
              {"key": "pinnacle", "last_update": "2026-12-25T14:00:00Z", "markets": [mk("h2h", 1.80), mk("totals", 1.9)]},
              {"key": "kalshi", "last_update": "2026-12-25T14:00:00Z", "markets": [mk("h2h", 1.85)]}]},
           {"id": "g2", "commence_time": "2026-12-27T20:00:00Z", "bookmakers": [{"key": "pinnacle", "markets": [mk("h2h", 1.5)]}]}]
    new = [{"id": "g1", "commence_time": "2026-12-25T20:00:00Z", "bookmakers": [
              {"key": "pinnacle", "last_update": "2026-12-25T14:58:00Z", "markets": [mk("h2h", 1.70)]},
              {"key": "bovada", "last_update": "2026-12-25T14:57:00Z", "markets": [mk("h2h", 1.74)]}]},
           {"id": "g3", "commence_time": "2026-12-25T23:00:00Z", "bookmakers": [{"key": "pinnacle", "markets": [mk("h2h", 2.1)]}]}]
    out = R._merge_lines(old, new)
    by = {e["id"]: {b["key"]: b for b in e["bookmakers"]} for e in out}
    assert set(by) == {"g1", "g2", "g3"}
    pin = {m["key"]: m["outcomes"][0]["price"] for m in by["g1"]["pinnacle"]["markets"]}
    assert pin == {"h2h": 1.70, "totals": 1.9} and by["g1"]["pinnacle"]["last_update"] == "2026-12-25T14:58:00Z"    # new price, its own time
    # told which markets the sweep asked for, a swept book's market it no longer answers with is dropped, not kept looking fresh
    by2 = {b["key"]: b for b in R._merge_lines(old, new, ["h2h", "spreads", "totals"])[0]["bookmakers"]}
    assert [m["key"] for m in by2["pinnacle"]["markets"]] == ["h2h"] and by2["kalshi"]["markets"][0]["outcomes"][0]["price"] == 1.85
    assert by["g1"]["kalshi"]["markets"][0]["outcomes"][0]["price"] == 1.85 and "bovada" in by["g1"]              # not swept: kept
    assert by["g2"]["pinnacle"]["markets"][0]["outcomes"][0]["price"] == 1.5                                       # a game the sweep did not return
    assert R._merge_lines(None, new) == new and R._merge_lines(old, []) == old and R._merge_lines(old, None) == old


def test_overnight_scan_covers_the_next_slate_and_a_refused_watcher_moves_on():
    """Dec 24, 12:11 AM (Vince: "12-6 am has the most arb ... no notifs since like 5 hrs ago"). Two causes found. (1) The minute
    scan and the arb sweep looked 24 h ahead; with no NBA on Dec 24 the Christmas games (33+ h out) were not watched at all on the
    night their props were up. Both now reach 36 h, as far as the board pulls props. (2) Two watcher jobs in a row (10:20 PM -
    midnight) read 0 of ~144 Novig prices: a watcher whose runner Novig refuses scanned without it for its whole 50 minutes. Such
    a watcher now hands over to a new one in its first minutes (a few times at most), and the pass line says why a venue read 0."""
    import arbscan as AS
    import run as R
    import fastbooks as FB
    assert AS.AHEAD_H == 36 and C.ARB_SWEEP_HRS[1] == 36
    def quote(book, kind, over, under):
        return {"book": book, "name": book.title(), "kind": kind, "venue": True, "stale": False,
                "prices": {"Over": {"cost": over, "am": 100, "nid": "a"}, "Under": {"cost": under, "am": 100, "nid": "b"}}}
    def doc(gid, start):
        return {"id": gid, "league": "NBA", "sport": "basketball_nba", "home": "H", "away": "A", "commence": start, "market": "player_points",
                "rows": [{"player": "P " + gid, "point": 10.5, "outcomes": ["Over", "Under"], "fair": {"Over": 0.52, "Under": 0.48},
                          "quotes": [quote("novig", "exchange", 0.535, 0.50), quote("bovada", "book", 0.56, 0.475)]}]}
    w = AS.watch([], [doc("xmas", "2026-12-25T17:00:00Z"), doc("far", "2026-12-25T21:00:00Z")], "2026-12-24T08:00:00Z")      # 33 h and 37 h out
    assert {x["w"]["g"] for x in w} == {"xmas"}, {x["w"]["g"] for x in w}
    assert R._due_sweep("basketball_nba", 33, 999, 999) and not R._due_sweep("basketball_nba", 37, 999, 999)
    assert not R._due_sweep("basketball_nba", 0.1, 999, 999) and not R._due_sweep("basketball_nba", 33, 999, 5)
    # the hand-over rule
    now = 1_000_000.0
    assert R._reroll_due(451, 60, [], now) and R._reroll_due(451, R.REROLL_S, [now - 600], now)
    assert not R._reroll_due(451, R.REROLL_S + 1, [], now)                       # past its first minutes: the job stays
    assert not R._reroll_due(429, 60, [], now) and not R._reroll_due(None, 60, [], now) and not R._reroll_due("timeout", 60, [], now)
    assert not R._reroll_due(451, 60, [now - 600, now - 1200], now)                # already moved twice lately: stay, scan without Novig
    assert R._reroll_due(451, 60, [now - R.REROLL_WINDOW_S - 1, now - R.REROLL_WINDOW_S - 60], now)        # old moves don't count
    # Dec 24 audit: _novig_reroll itself ran (time was not imported in run.py: NameError every pass of two watchers Novig refused)
    import novig as NV, time
    class _Ref:
        def __init__(s, store, k): s.store, s.k = store, k
        def get(s): return s.store.get(s.k)
        def update(s, d): s.store.update({f"{s.k}/{a}": b for a, b in d.items()})
    class _Loop:
        store = {}
        def _ref(s, k): return _Ref(s.store, k)
    sv = (dict(NV.STATE), R._FAST[0], R._dispatch_watch, R.log)
    try:
        NV.STATE.update({"stop": True, "last": {"code": 451}})
        R._FAST[0], R._dispatch_watch, R.log = _Loop(), (lambda chain=False: True), (lambda *a: None)
        assert R._novig_reroll(time.time() - 30) is True and "pre/watchRoll" in _Loop.store
        assert R._novig_reroll(time.time() - R.REROLL_S - 5) is False           # past its first minutes
    finally:
        NV.STATE.clear(); NV.STATE.update(sv[0]); R._FAST[0], R._dispatch_watch, R.log = sv[1], sv[2], sv[3]
    # the pass line names the reason a venue read nothing
    assert FB.tally({"kalshi": [5, 5], "novig": [0, 144], "prophetx": [0, 0]}, {"novig": "451 on markets"}) == "kalshi 5/5, novig 0/144 (451 on markets)"
    assert FB.tally({"kalshi": [5, 5], "novig": [140, 144]}, {"novig": "451 on markets"}) == "kalshi 5/5, novig 140/144"
    assert FB.tally({"novig": [0, 3]}, {}) == "novig 0/3"


def test_soccer_player_box_tracks_and_grades():
    # Dec 26 midday audit: soccer had no box score, so a soccer player leg (Pick6 minutes / shots) never tracked or graded
    import live as LV, livebets as LB, tracker as T
    st = lambda **k: [{"name": a, "value": b} for a, b in k.items()]
    s = {"rosters": [
        {"team": {"abbreviation": "MNC"}, "roster": [
            {"athlete": {"displayName": "Erling Haaland"}, "starter": True, "subbedOut": True,
             "plays": [{"substitution": True, "clock": {"displayValue": "78'"}}], "stats": st(totalShots=4, shotsOnTarget=2, totalGoals=1)},
            {"athlete": {"displayName": "Bench Guy"}, "starter": False, "stats": st(totalShots=0)}]},
        {"team": {"abbreviation": "NEW"}, "roster": [
            {"athlete": {"displayName": "Joelinton"}, "starter": False, "subbedIn": True,
             "plays": [{"substitution": True, "clock": {"displayValue": "60'"}}], "stats": st(totalShots=1, goalAssists=1)}]}]}
    rows = LV.soccer_box(s, 90)
    h, b, j = rows["erlinghaaland"] if "erlinghaaland" in rows else rows[[k for k in rows if "haaland" in k][0]], \
        [r for r in rows.values() if r["name"] == "Bench Guy"][0], [r for r in rows.values() if r["name"] == "Joelinton"][0]
    assert h["minutes"] == 78 and not h["dnp"] and T.stat("soccer_epl", "player_shots", h) == 4
    assert T.stat("soccer_epl", "player_minutes", h) == 78 and T.stat("soccer_epl", "player_shots_on_target", h) == 2
    assert b["dnp"] and b["minutes"] == 0                            # an unused sub: void, as the books and apps settle it
    assert j["minutes"] == 30 and T.stat("soccer_epl", "player_assists", j) == 1
    assert LB.stat("soccer_epl", "player_shots_alternate", j) == 1
    assert abs(LB.left_frac("soccer_epl", {"minute": 45}) - 0.5) < 1e-9
    assert LV.soccer_path("soccer_epl") == "soccer/eng.1"


def test_fix_promo_kind():
    # a promo logged with the wrong kind (a bonus-funds bet filed as a free entry) is corrected once; a bet with that id is untouched
    import ledger, tempfile

    class Ref:
        def __init__(s, store, path): s.store, s.path = store, path
        def get(s):
            d = s.store.get(s.path)
            return type("Snap", (), {"exists": d is not None, "to_dict": lambda self: d})()
        def update(s, u): s.store[s.path].update(u)

    class Db:
        def __init__(s, store): s.store = store
        def document(s, path): return Ref(s.store, path)

    store = {"promos/pA": {"id": "pA", "kind": "free_entry", "amount": 20, "used": True, "venue": "alder"},
             "bets/bA": {"id": "bA", "promoId": "pA", "stake": 20, "dec": 2.08, "status": "pending"}}
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "fixes")); os.makedirs(os.path.join(d, "latest"))
    json.dump([{"id": "pA", "promo": True, "set": {"kind": "bonus_bet", "title": "Alder bonus", "used": False, "venue": "birch"}}],
              open(os.path.join(d, "fixes", "bets.json"), "w"))
    assert ledger.apply_fixes(Db(store), d, log=lambda *a: None) == 1
    assert store["promos/pA"]["kind"] == "bonus_bet" and store["promos/pA"]["title"] == "Alder bonus"
    assert store["promos/pA"]["used"] is True and store["promos/pA"]["venue"] == "alder"      # only the wording and kind can change
    assert store["bets/bA"] == {"id": "bA", "promoId": "pA", "stake": 20, "dec": 2.08, "status": "pending"}
    store["promos/pA"]["kind"] = "free_entry"
    assert ledger.apply_fixes(Db(store), d, log=lambda *a: None) == 0 and store["promos/pA"]["kind"] == "free_entry"   # runs once


def test_plus_minus_legs_grade():
    # Dec 27 audit: Underdog plus-minus picks (NHL) had no stat, so the entries they were in never graded
    import livebets as LB, tracker as T
    row = {"name": "Dmitri Simashev", "plusMinus": -1.0, "goals": 0.0}
    assert T.stat("icehockey_nhl", "player_plus_minus", row) == -1.0
    assert LB.stat("icehockey_nhl", "player_plus_minus", row) == -1.0
    assert T.stat("basketball_nba", "player_plus_minus", {"plusMinus": 7.0}) == 7.0
    assert T.stat("icehockey_nhl", "player_plus_minus", {"goals": 1.0}) is None       # not in the box: no stat, never 0


def test_take_depth():
    """Live takes (Dec 27): the book behind an exchange price. Take rows are marked in the fast source (and never cut by the
    400-edge limit), each venue's book becomes [(price a taker pays, $1 contracts)] best first, and the fast pass publishes
    it all-in as lv [[cost, dollars]] with the top level as the price and size"""
    import direct as D
    import fastbooks as FB

    # which edges are takes: an exchange price on a market-set fair, 1+ points over it, not a feed error
    ok = {"book": "novig", "edge": 0.03, "fairWeight": 4}
    assert FB.is_take(ok) and FB.is_take(dict(ok, book="polymarket_us", muted="Under 3%"))
    for bad in (dict(ok, book="bovada"), dict(ok, pickem=True), dict(ok, model=True), dict(ok, est=True), dict(ok, fairWeight=1), dict(ok, edge=0.004),
                dict(ok, edge=0.3), dict(ok, live=True)):
        assert not FB.is_take(bad), bad
    # the published list keeps every take beyond the first n
    es = [dict(ok, gameId=f"g{i}", edge=0.02, book="bovada") for i in range(5)] + [dict(ok, gameId="t1"), dict(ok, gameId="x", book="bovada"), dict(ok, gameId="t2")]
    assert [e["gameId"] for e in FB.with_takes(es, n=5)] == ["g0", "g1", "g2", "g3", "g4", "t1", "t2"]
    assert len(FB.with_takes(es, n=5, extra=1)) == 6 and FB.with_takes(es, n=50) == es
    # the source marks them (t = the edge, for ordering) and leaves others unmarked
    e1 = {"gameId": "g1", "market": "h2h", "side": "A", "point": None, "book": "kalshi", "kt": "T1:yes", "fair": 0.45, "edge": 0.03, "fairWeight": 4}
    e2 = dict(e1, side="B", kt="T2:no", fairWeight=1)
    rows = FB.source([e1, e2], [])["rows"]
    assert rows[0]["t"] == 0.03 and "t" not in rows[1], rows

    # each venue's book -> what a taker gets, best price first
    assert D.kalshi_levels({"yes": [(0.30, 40), (0.52, 10)], "no": [(0.40, 5), (0.44, 20), (0.46, 7)]}, True) == [(0.54, 7), (0.56, 20), (0.6, 5)]
    assert D.kalshi_levels({"yes": [(0.30, 40), (0.52, 10)], "no": []}, False) == [(0.48, 10), (0.7, 40)]
    assert D.kalshi_levels(None, True) == []
    nb = {"orders": {"o2": [{"price": "0.54", "qty": 2722}, {"price": "0.535", "qty": 9000}, {"price": "0.54", "qty": 278}, {"price": "x"}], "o1": [{"price": "0.44", "qty": 100}]}}
    assert D.novig_levels(nb, "o2") == [(0.46, 30.0), (0.465, 90.0)]                  # hitting the other outcome's bids; qty x 0.01 = $1 contracts
    assert D.novig_levels(nb, "zz") == [] and D.novig_levels(None, "o2") == []
    pb = {"offers": [{"px": {"value": "0.31"}, "qty": "12"}, {"px": {"value": "0.30"}, "qty": "3"}], "bids": [{"px": {"value": "0.27"}, "qty": "50"}, {"px": {"value": "0.25"}, "qty": "8"}]}
    assert D.poly_levels(pb, True) == [(0.3, 3.0), (0.31, 12.0)]
    assert D.poly_levels(pb, False) == [(0.73, 50.0), (0.75, 8.0)]
    assert D.poly_levels(None, True) == []

    # load_depth: ProphetX from its bulk ladder (no call), the others one call a market through the fetchers handed in
    bk = D.Books()
    bk.ok.update(prophetx=True, kalshi=True, novig=True, polymarket_us=True)
    bk.px = {"L1": {"lv": [(0.41, 1.6), (0.44, 50.0), (0.47, 80.0)]}}
    bk.px_ev = {7}
    bk.nmid = {"o2": "M9"}
    calls = []
    fetch = {"kalshi": lambda t: calls.append(("k", t)) or {"yes": [], "no": [(0.44, 20), (0.46, 7)]},
             "novig": lambda mid: calls.append(("n", mid)) or nb,
             "polymarket_us": lambda slug: calls.append(("p", slug)) or pb}
    rows = [{"k": "a", "v": "prophetx", "lid": "L1", "eid": 7, "t": 0.1}, {"k": "b", "v": "kalshi", "kt": "T1:yes", "t": 0.05},
            {"k": "c", "v": "novig", "nid": "o1", "onid": "o2", "t": 0.04}, {"k": "d", "v": "polymarket_us", "pm": "slug-x:short", "t": 0.03},
            {"k": "e", "v": "kalshi", "kt": "T1:yes", "t": 0.02}, {"k": "f", "v": "prophetx", "lid": "nope", "eid": 7, "t": 0.02},
            {"k": "g", "v": "novig", "nid": "o8", "onid": "o9", "t": 0.02}]
    got = bk.load_depth(rows, budget=5, fetch=fetch, gap=0)
    assert got["a"] == [(0.41, 1.6), (0.44, 50.0), (0.47, 80.0)] and got["b"] == [(0.54, 7), (0.56, 20)] and got["e"] == got["b"]
    assert got["c"] == [(0.46, 30.0), (0.465, 90.0)] and got["d"] == [(0.73, 50.0), (0.75, 8.0)]
    assert "f" not in got and "g" not in got                                           # no ladder / market id unknown: nothing said
    assert calls == [("k", "T1"), ("n", "M9"), ("p", "slug-x")], calls                 # one call a market, the second Kalshi row reuses it
    assert bk.load_depth(rows, budget=5, fetch=fetch, gap=0, skip=("kalshi", "novig", "polymarket_us")).keys() == {"a"}
    assert bk.load_depth(rows, budget=0, fetch=fetch, gap=0).keys() == {"a"}            # out of time: only what needs no call

    # price(): levels all-in with dollars, and the top level is the price and size (Polymarket's bulk read has no size)
    class Bk:
        ok = {"prophetx": True, "polymarket_us": True, "kalshi": True}

        def take(self, venue, pe, pe_opp, eid=None):
            return {"prophetx": (0.41, 0.656), "polymarket_us": (0.72, None), "kalshi": (0.54, 3.78)}[venue]

    src = {"rows": [{"k": "a", "v": "prophetx", "lid": "L1", "eid": 7, "f": 0.5, "t": 0.1}, {"k": "d", "v": "polymarket_us", "pm": "slug-x:short", "f": 0.8, "t": 0.03},
                    {"k": "b", "v": "kalshi", "kt": "T1:yes", "f": 0.6}]}
    q = FB.price(src, Bk(), depth={"a": got["a"], "d": got["d"], "b": got["b"]})
    a = q["a"]
    # ProphetX's top holds 66 cents: dust. It is folded into the next price, which is the price and size a taker really gets;
    # t0 keeps the raw top so the site can tell this is the same book the other writer priced at its top
    assert [round(x[1], 2) for x in a["lv"]] == [22.7, 37.6] and abs(a["lv"][0][0] - M.all_in_prob(0.44, "prophetx")) < 1e-4, a
    assert a["lv"][0][0] < a["lv"][1][0] and abs(a["c"] - a["lv"][0][0]) < 1e-4 and a["av"] == 22
    assert abs(a["t0"] - M.all_in_prob(0.41, "prophetx")) < 1e-4 and abs(a["e"] - (0.5 - a["c"])) < 1e-4, a
    d = q["d"]
    assert abs(d["c"] - M.all_in_prob(0.73, "polymarket")) < 1e-4 and d["av"] == 36 and len(d["lv"]) == 2, d      # the book's top, not the bulk read's
    assert abs(d["e"] - (0.8 - d["c"])) < 1e-4 and "t0" not in d                       # a top with real money needs no t0
    assert "lv" not in q["b"]                                                          # not a take row: top of book only
    # fold: prices holding under a dollar are counted at the next price (a little dearer than true: the safe side)
    assert FB.fold([(0.30, 0.02), (0.31, 0.5), (0.36, 100.0)]) == [(0.36, 100.52)]
    assert FB.fold([(0.30, 10.0), (0.31, 0.5), (0.33, 20.0)]) == [(0.30, 10.0), (0.33, 20.5)]
    assert FB.fold([(0.30, 10.0)]) == [(0.30, 10.0)] and FB.fold([(0.30, 0.5)]) == [(0.30, 0.5)] and FB.fold([]) == []
    assert FB.fold([(0.30, 10.0), (0.4, 0.3)]) == [(0.30, 10.0), (0.4, 0.3)]           # dust at the end stays what it is
    # the Polymarket case that made the page unreliable: a cent at a great price, the real money past the fair.
    # The row is priced where the money is, so its edge is gone (the site drops it)
    dusty = [(0.72, 0.02), (0.83, 400.0)]
    d = FB.price({"rows": [{"k": "d", "v": "polymarket_us", "pm": "slug-x:short", "f": 0.8, "t": 0.03}]}, Bk(), depth={"d": dusty})["d"]
    assert abs(d["c"] - M.all_in_prob(0.83, "polymarket")) < 1e-4 and d["e"] < 0 and d["av"] == 332 and len(d["lv"]) == 1, d
    assert abs(d["t0"] - M.all_in_prob(0.72, "polymarket")) < 1e-4
    # a book that is nothing but dust keeps its top price with av 0 (under a dollar on offer)
    d = FB.price({"rows": [{"k": "d", "v": "polymarket_us", "pm": "slug-x:short", "f": 0.8, "t": 0.03}]}, Bk(), depth={"d": [(0.72, 0.02)]})["d"]
    assert abs(d["c"] - M.all_in_prob(0.72, "polymarket")) < 1e-4 and d["av"] == 0 and round(d["lv"][0][1], 2) == 0.01, d
    # levels past the fair are not sent (nobody bets them), and at most 6 a row
    deep = [(round(0.41 + i * 0.02, 2), 10.0) for i in range(12)]
    q = FB.price({"rows": [{"k": "a", "v": "prophetx", "lid": "L1", "eid": 7, "f": 0.5, "t": 0.1}]}, Bk(), depth={"a": deep})
    assert len(q["a"]["lv"]) <= 6 and all(x[0] <= 0.5 + 1e-9 for x in q["a"]["lv"][1:]), q["a"]["lv"]
    # a cached book whose top no longer matches the price just read is dropped
    q = FB.price({"rows": [{"k": "a", "v": "prophetx", "lid": "L1", "eid": 7, "f": 0.5, "t": 0.1}]}, Bk(), depth={"a": [(0.45, 9.0)]})
    assert "lv" not in q["a"] and abs(q["a"]["c"] - M.all_in_prob(0.41, "prophetx")) < 1e-4


def test_take_alerts():
    """Live takes, phone alerts (Dec 27): a take that newly clears the bar (5+ points over the fair, with a couple of dollars
    behind it at that bar) alerts once, with what to bet and its slip link; size not read, started games, and ones already
    sent do not; the first look only seeds; a pass sends a few and a day has a cap"""
    import fastbooks as FB
    e = {"gameId": "g1", "market": "player_shots_on_goal", "side": "Over", "point": 1.5, "player": "P. Rowan", "book": "prophetx", "lid": "L9",
         "vl": "https://www.prophetx.co/x/a-b-77", "fair": 0.54, "edge": 0.06, "fairWeight": 4, "label": "P. Rowan Over 1.5 shots on goal",
         "matchup": "Alder @ Birch", "commence": "2026-12-27T20:00:00Z", "league": "NHL", "muted": "Taking at ProphetX", "policy": True}
    r = FB.source([e], [])["rows"][0]
    assert r["lb"] == "P. Rowan Over 1.5 shots on goal" and r["mu"] == "Alder @ Birch" and r["cm"] == "2026-12-27T20:00:00Z" and r["mt"] == "Taking at ProphetX"
    assert "lb" not in FB.source([dict(e, fairWeight=1)], [])["rows"][0]              # only takes carry the alert's words
    now = 1798372800.0                                                                 # 2026-12-27T12:00:00Z
    k = r["k"]
    q = {k: {"c": 0.47, "am": 113, "av": 3, "e": 0.07, "ev": 0.149, "lv": [[0.47, 3.2], [0.485, 9.0], [0.50, 40.0], [0.53, 100.0]]}}
    out, st = FB.take_alerts([r], q, {"s": {"zz": now - 100}}, now, ahead_h=12)
    assert len(out) == 1, out
    a = out[0]
    avg = 12.2 / (3.2 / 0.47 + 9.0 / 0.485)
    assert a["k"] == k and a["stake"] == 12.2 and abs(a["edge"] - (0.54 - avg)) < 1e-9, a      # the levels still 5+ points under the fair,
    assert a["title"].startswith("TAKE +5.9 pts") and "ProphetX" in a["title"], a["title"]      # and the edge is at the price the stake gets
    # starting soon only (Dec 27): the game is 8 hours off, so the default window (3 h) holds it; a game inside the window goes
    assert FB.TAKE_AHEAD_H == 3 and FB.TAKE_SIZE == 10.0
    assert FB.take_alerts([r], q, {"s": {"zz": now - 100}}, now)[0] == []
    assert len(FB.take_alerts([dict(r, cm="2026-12-27T14:30:00Z")], q, {"s": {"zz": now - 100}}, now)[0]) == 1
    assert len(FB.take_alerts([r], q, {"s": {"zz": now - 100}}, now, ahead_h=0)[0]) == 1          # 0 = any start
    assert "P. Rowan Over 1.5 shots on goal" in a["body"] and "$12" in a["body"] and "Alder @ Birch" in a["body"] and "Off by rule: Taking at ProphetX" in a["body"], a["body"]
    assert a["link"] and "lineID=L9" in a["link"], a["link"]
    out2, st2 = FB.take_alerts([r], q, st, now + 60, ahead_h=12)
    assert out2 == [] and st2["n"] == 1                                               # once
    assert FB.take_alerts([r], q, st, now + 13 * 3600, ahead_h=12)[0] == []           # and the day's game has started by then
    # not sent: under the bar, size not read, too little behind it (a cent of dust on top), started, the venue no longer offers it
    for bad in ({"c": 0.50, "am": 100, "av": 50, "e": 0.04}, {"c": 0.47, "am": 113, "e": 0.07}, {"c": 0.47, "am": 113, "av": 9, "e": 0.07},
                {"c": 0.40, "am": 150, "av": 0, "e": 0.14, "lv": [[0.40, 0.01], [0.52, 300.0]]}, 0):
        assert FB.take_alerts([r], {k: bad}, {"s": {"zz": 1}}, now, ahead_h=12)[0] == [], bad
    assert FB.take_alerts([dict(r, cm="2026-12-27T12:03:00Z")], q, {"s": {"zz": 1}}, now)[0] == []
    assert len(FB.take_alerts([r], {k: {"c": 0.47, "am": 113, "av": 16, "e": 0.07}}, {"s": {"zz": 1}}, now, ahead_h=12)[0]) == 1     # top of book only: its dollars
    # the first look (no state yet) seeds without sending
    out, st = FB.take_alerts([r], q, {}, now, ahead_h=12)
    assert out == [] and FB.take_alerts([r], q, st, now + 60, ahead_h=12)[0] == []
    # a few a pass (biggest edge first), a cap a day, and the bar and size are settings
    rows = [dict(r, k=f"k{i}", lb=f"P{i} Over 1.5") for i in range(6)]
    qq = {f"k{i}": {"c": round(0.49 - i / 100, 2), "am": 110, "av": 20, "e": 0.05 + i / 100} for i in range(6)}
    out, st = FB.take_alerts(rows, qq, {"s": {"zz": 1}}, now, ahead_h=12)
    assert [a["k"] for a in out] == ["k5", "k4", "k3"] and st["n"] == 3
    assert FB.take_alerts(rows, qq, dict(st, n=FB.TAKE_DAY_MAX), now, ahead_h=12)[0] == []
    assert [a["k"] for a in FB.take_alerts(rows, qq, {"s": {"zz": 1}}, now, min_edge=0.095, ahead_h=12)[0]] == ["k5"]
    assert FB.take_alerts(rows, qq, {"s": {"zz": 1}}, now, min_size=25, ahead_h=12)[0] == []
    assert len(FB.take_alerts(rows, qq, {"s": {"zz": 1}}, now, min_size=2, ahead_h=12)[0]) == 3
    assert FB.take_alerts(rows, qq, dict(st, d="2026-12-26", n=FB.TAKE_DAY_MAX), now, ahead_h=12)[1]["n"] == 3      # a new Pacific day starts the count again


def test_take_minute():
    """the watcher's take-alert step: reads the loop's rows and newest prices, posts each new take once with its slip button,
    keeps what was sent in the Realtime Database (the next watcher starts from it), and only marks during quiet hours"""
    import alerts
    import fastbooks as FB
    import rt
    import run as R
    import urllib.error
    from datetime import datetime, timedelta, timezone
    row = {"k": "g1|m|Over|1.5|A|prophetx", "v": "prophetx", "f": 0.54, "lid": "L9", "eid": 77, "t": 0.06, "lb": "A Over 1.5", "mu": "Alder @ Birch",
           "cm": (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    q = {row["k"]: {"c": 0.47, "am": 113, "av": 19, "e": 0.07}}

    class _Loop:
        src = {"rows": [row, {"k": "other", "v": "kalshi", "f": 0.5}]}

        def prices(self):
            return q
    store, posts = {"pre/takesent": json.dumps({"d": "2000-01-01", "n": 0, "s": {}})}, []

    class _Ref:
        def __init__(self, p):
            self.p = p

        def get(self):
            return store.get(self.p)

        def set(self, v):
            store[self.p] = v
    keep = (R._FAST[0], dict(R._TAKE), alerts._cfg, alerts._post, rt.ref, alerts._quiet)
    try:
        R._FAST[0], alerts._cfg, rt.ref = _Loop(), (lambda d: {"topic": "t"}), (lambda path, d=None: _Ref(path))
        alerts._post = lambda cfg, title, body, **kw: posts.append((title, body, kw))
        alerts._quiet = lambda cfg, now: False
        R._TAKE.update(st=None, n=0)
        # a post the phone service refuses is not marked sent: it goes again on the next pass, and the log says the status
        logs, keep_log = [], R.log

        def refuse(cfg, title, body, **kw):
            raise urllib.error.HTTPError("https://x", 429, "Too Many", None, None)
        alerts._post, R.log = refuse, logs.append
        try:
            assert R._take_minute() == 0 and json.loads(store["pre/takesent"])["s"] == {} and json.loads(store["pre/takesent"])["n"] == 0
            assert any("429" in x and "ProphetX" in x for x in logs), logs
            assert R._take_minute() == 0 and R._take_minute() == 0
            assert R._take_minute() == 0 and len([x for x in logs if "429" in x]) == 3      # three tries, then it is left alone
            assert len(json.loads(store["pre/takesent"])["s"]) == 1
        finally:
            R.log = keep_log
        alerts._post = lambda cfg, title, body, **kw: posts.append((title, body, kw))
        store["pre/takesent"] = json.dumps({"d": "2000-01-01", "n": 0, "s": {}})
        R._TAKE.update(st=None, n=0, tries={})
        assert R._take_minute() == 1 and len(posts) == 1
        title, body, kw = posts[0]
        assert title.startswith("TAKE +7.0 pts: A Over 1.5") and kw["click"].endswith("/#/bet/live") and "lineID=L9" in kw["actions"] and "ProphetX slip" in kw["actions"]
        assert json.loads(store["pre/takesent"])["n"] == 1
        assert R._take_minute() == 0 and len(posts) == 1                  # once
        R._TAKE.update(st=None)                                          # a new watcher reads what the last one sent
        assert R._take_minute() == 0 and len(posts) == 1
        store["pre/takesent"] = json.dumps({"d": "2000-01-01", "n": 0, "s": {"zz": 1}})
        R._TAKE.update(st=None)
        alerts._quiet = lambda cfg, now: True                            # quiet hours: marked, nothing sent
        assert R._take_minute() == 0 and len(posts) == 1 and len(json.loads(store["pre/takesent"])["s"]) == 1
        alerts._quiet = lambda cfg, now: False
        assert R._take_minute() == 0                                     # and not sent in the morning either
        alerts._cfg = lambda d: {"topic": "t", "takes": False}           # the switch
        store["pre/takesent"] = json.dumps({"d": "2000-01-01", "n": 0, "s": {"zz": 1}})
        R._TAKE.update(st=None)
        assert R._take_minute() == 0 and len(posts) == 1
    finally:
        R._FAST[0], alerts._cfg, alerts._post, rt.ref, alerts._quiet = keep[0], keep[2], keep[3], keep[4], keep[5]
        R._TAKE.clear()
        R._TAKE.update(keep[1])


def test_takes_piece():
    """Dec 27: while another writer (the always-on box, on older code) keeps pre/fast, the watcher's scan-only pass also reads
    the take rows with their books and publishes them as their own piece (pre/takes), which the site lays over the fast read
    and the alert step prices from; and the watcher counts as the scan's keeper, so its scan runs every pass, not every other"""
    import direct as D
    import fastbooks as FB
    import rt
    store = {}

    class _Ref:
        def __init__(self, p):
            self.p = p

        def get(self):
            return store.get(self.p)

        def update(self, d):
            store.update({f"{self.p}/{k}": v for k, v in d.items()})
    e = {"gameId": "g1", "market": "player_shots_on_goal", "side": "Over", "point": 1.5, "player": "P. Rowan", "book": "prophetx", "lid": "L9",
         "vl": "https://www.prophetx.co/x/a-b-77", "fair": 0.54, "edge": 0.06, "fairWeight": 4, "label": "P. Rowan Over 1.5", "commence": "2099-01-01T00:00:00Z"}
    plain = dict(e, side="Under", lid="L8", fairWeight=1)                              # an edge that is not a take
    store["pre/fastsrc"], store["pre/fastsrcAt"] = rt.z(FB.source([e, plain], [])), "s1"

    def books(src, now, skip=(), log=print):
        bk = D.Books()
        bk.ok["prophetx"], bk.px_ev = True, {77}
        bk.px = {"L9": {"lv": [(0.45, 10.0), (0.47, 30.0)]}, "L8": {"lv": [(0.5, 10.0)]}}
        books.rows = [r["k"] for r in src["rows"]]
        return bk
    keep = (FB.books, rt.ref)
    try:
        FB.books, rt.ref = books, (lambda path, d=None: _Ref(path))
        lp = FB.Loop("/nonexistent", log=lambda *_: None, who="watch")
        r = lp.step(scan_only=True)
        assert r and books.rows == [FB.key(e)], books.rows                             # only the take row is read (no watched rows here)
        assert "pre/fast" not in store and "pre/fastAt" not in store                   # the other writer's piece is left alone
        tk = FB.unz(store["pre/takes"])
        assert tk["by"] == "watch" and list(tk["q"]) == [FB.key(e)] and len(tk["q"][FB.key(e)]["lv"]) == 2, tk
        assert lp.prices() == tk["q"]                                                  # what the alert step prices from
        assert "1 of 1 takes with their book" in r[3], r[3]
        assert lp.scan_stale() is True                                                 # its own stamp: it is the keeper, so it runs again next pass
        store["pre/arbfastAt"] = "box|" + store["pre/arbfastAt"].split("|", 1)[1]
        assert lp.scan_stale() is False                                                # another writer keeps the scan
        store["pre/takesAt"] = store["pre/arbfastAt"]
        assert lp.takes_stale() is False
        store["pre/takesAt"] = "box|2026-01-01T00:00:00Z"
        assert lp.takes_stale() is True
    finally:
        FB.books, rt.ref = keep


def test_poly_arb_leg_size():
    """Dec 27 (Vince: "a lot of size unknown for poly lines ... so we can both have better arb"): a Polymarket arb leg's book is
    read by the fast pass like a take's, so the leg carries real dollars and is priced where the money is; the watcher's
    scan-only pass reads it too and sends it in the takes piece, which the site lays over the arb"""
    import direct as D
    import fastbooks as FB
    import rt
    arb = {"key": "A1", "kind": "arb", "legs": [{"book": "bovada", "am": 150}, {"book": "polymarket_us", "pm": "slug-x:long", "fair": 0.4, "am": 140}]}
    edge = {"gameId": "g1", "market": "h2h", "side": "A", "point": None, "book": "polymarket_us", "pm": "slug-y:long", "fair": 0.5, "edge": 0.002, "fairWeight": 4}
    rows = FB.source([edge], [arb])["rows"]
    assert [(r["k"], r.get("d")) for r in rows] == [(FB.key(edge), None), ("A1#1", 1)], rows      # the leg is marked for a book read; a plain edge is not

    class Bk:
        ok = {"polymarket_us": True}

        def take(self, venue, pe, pe_opp, eid=None):
            return (0.41, None)
    q = FB.price({"rows": rows}, Bk(), depth={"A1#1": [(0.41, 0.03), (0.44, 90.0)], FB.key(edge): [(0.41, 50.0)]})
    leg = q["A1#1"]
    assert abs(leg["c"] - M.all_in_prob(0.44, "polymarket")) < 1e-4 and leg["av"] == 39 and abs(leg["t0"] - M.all_in_prob(0.41, "polymarket")) < 1e-4, leg
    assert "lv" not in q[FB.key(edge)] and "av" not in q[FB.key(edge)]                         # neither a take nor a leg: top of book, size unknown

    store = {"pre/fastsrc": rt.z(FB.source([edge], [arb])), "pre/fastsrcAt": "s1"}

    class _Ref:
        def __init__(self, p):
            self.p = p

        def get(self):
            return store.get(self.p)

        def update(self, d):
            store.update({f"{self.p}/{k}": v for k, v in d.items()})

    def books(src, now, skip=(), log=print):
        bk = D.Books()
        bk.ok["polymarket_us"] = True
        bk.pmk = {"slug-x": {"bestBidQuote": {"value": "0.39"}, "bestAskQuote": {"value": "0.41"}}}
        bk._pm_get = lambda path: {"marketData": {"offers": [{"px": {"value": "0.41"}, "qty": "0.03"}, {"px": {"value": "0.44"}, "qty": "90"}], "bids": []}}
        books.rows = [r["k"] for r in src["rows"]]
        return bk
    keep = (FB.books, rt.ref)
    try:
        FB.books, rt.ref = books, (lambda path, d=None: _Ref(path))
        lp = FB.Loop("/nonexistent", log=lambda *_: None, who="watch")
        assert lp.step(scan_only=True) and books.rows == ["A1#1"], books.rows                 # the leg is read though nothing is a take
        tk = FB.unz(store["pre/takes"])
        assert list(tk["q"]) == ["A1#1"] and tk["q"]["A1#1"]["av"] == 39 and tk["q"]["A1#1"]["t0"], tk
    finally:
        FB.books, rt.ref = keep


def test_acctbets():
    """Auto-logging bets from the exchanges' own account reads (Dec 27), stage 1 = a dry run that places and writes nothing:
    each venue's fills become one shape (venue, id, key = the venue's own market id, stake all-in, pay, at), the board's
    quotes index those ids to the bet's name, and each fill is matched to a bet already logged by hand or listed as new"""
    import acctbets as AB
    # ProphetX wagers: matched stake at American odds; an unmatched order is not a bet
    px = AB.fills_prophetx({"data": {"wagers": [
        {"wager_id": "w1", "line_id": "L9", "matched_stake": 0.72, "odds": 138, "created_at": "2026-12-27T10:24:36Z", "status": "open", "winning_status": "tbd"},
        {"wager_id": "w2", "line_id": "L7", "matched_stake": 10, "odds": -125, "created_at": "2026-12-27T11:00:00Z", "status": "settled", "winning_status": "won", "profit": 8},
        {"wager_id": "w3", "line_id": "L6", "matched_stake": 0, "odds": 150, "created_at": "2026-12-27T09:00:00Z"}]}})
    assert [f["id"] for f in px] == ["w1", "w2"] and px[0]["key"] == "L9" and px[0]["stake"] == 0.72 and abs(px[0]["pay"] - 0.72 * 2.38) < 1e-6
    assert abs(px[1]["pay"] - 18) < 1e-6 and px[1]["result"] == "won" and px[0]["result"] is None and px[0]["venue"] == "prophetx"
    # one order filled in pieces (the same line within a few minutes) is one bet; a few cents left behind by an order is not a bet
    parts = AB.fills_prophetx({"data": {"wagers": [
        {"wager_id": "a", "line_id": "L1", "matched_stake": 35.8, "odds": 35, "created_at": "2026-12-25T00:40:10Z"},
        {"wager_id": "b", "line_id": "L1", "matched_stake": 12.62, "odds": 52, "created_at": "2026-12-25T00:40:12Z"},
        {"wager_id": "c", "line_id": "L1", "matched_stake": 0.81, "odds": 116, "created_at": "2026-12-25T00:40:15Z"},
        {"wager_id": "d", "line_id": "L1", "matched_stake": 20, "odds": 40, "created_at": "2026-12-25T03:00:00Z"},
        {"wager_id": "e", "line_id": "L2", "matched_stake": 0.02, "odds": 50, "created_at": "2026-12-25T20:49:00Z"}]}})
    assert [(f["id"], f["stake"]) for f in parts] == [("a", 49.23), ("d", 20)] and abs(parts[0]["pay"] - (35.8 * 1.35 + 12.62 * 1.52 + 0.81 * 2.16)) < 1e-6, parts
    assert AB.fills_novig({"s": {"items": [{"fillId": "f", "orderId": "o", "outcomeId": "N", "qty": 17, "cost": "0.07", "fee": "0", "ts": 1798336448913}]}}) == []
    # Novig fills: qty x 0.01 = what it pays, cost + fee = what it cost; fills of one order are one bet
    nv = AB.fills_novig({"sub": {"items": [
        {"fillId": "f1", "orderId": "o1", "outcomeId": "N1", "qty": 6000, "cost": "29.50", "fee": "0.45", "ts": 1798336448913},
        {"fillId": "f2", "orderId": "o1", "outcomeId": "N1", "qty": 4812, "cost": "19.6946", "fee": "0.35434", "ts": 1798336449000},
        {"fillId": "f3", "orderId": "o2", "outcomeId": "N2", "qty": 5739, "cost": "9.7563", "fee": "0.24294", "ts": 1798336448913}]}})
    assert len(nv) == 2 and nv[0]["id"] == "o1" and nv[0]["key"] == "N1" and abs(nv[0]["stake"] - 49.99894) < 1e-6 and abs(nv[0]["pay"] - 108.12) < 1e-9
    assert nv[0]["at"].startswith("2026-12-2") and nv[0]["venue"] == "novig"
    # Kalshi fills: buys only; price of the side bought x contracts + fee; a contract pays $1
    ka = AB.fills_kalshi({"fills": [
        {"action": "buy", "order_id": "k1", "ticker": "T-1", "side": "yes", "count_fp": "25.00", "yes_price_dollars": "0.5500", "no_price_dollars": "0.4500",
         "fee_cost": "0.4332", "created_time": "2026-11-23T00:37:03.060019Z"},
        {"action": "buy", "order_id": "k2", "ticker": "T-2", "side": "no", "count_fp": "1.00", "yes_price_dollars": "0.0600", "no_price_dollars": "0.9400",
         "fee_cost": "0.0040", "created_time": "2026-11-23T01:00:00Z"},
        {"action": "sell", "order_id": "k3", "ticker": "T-2", "side": "no", "count_fp": "1.00", "no_price_dollars": "0.95", "fee_cost": "0", "created_time": "2026-11-23T02:00:00Z"}]})
    assert [(f["key"], round(f["stake"], 4), f["pay"]) for f in ka] == [("T-1:yes", 14.1832, 25.0), ("T-2:no", 0.944, 1.0)], ka
    # Polymarket trades: buys of a side; shares x price plus its fee; tiny dust fills are dropped
    trade = lambda slug, intent, sh, px_, oid: {"type": "ACTIVITY_TYPE_TRADE", "trade": {"id": "t" + oid, "aggressorExecution": {"order": {
        "id": oid, "marketSlug": slug, "intent": intent, "insertTime": "2026-12-27T10:09:31.956Z"}, "lastShares": str(sh), "lastPx": {"value": str(px_)}}}}
    pm = AB.fills_polymarket({"activities": [trade("slug-a", "ORDER_INTENT_BUY_LONG", 40, 0.70, "a"), trade("slug-b", "ORDER_INTENT_BUY_SHORT", 10, 0.30, "b"),
                                             trade("slug-c", "ORDER_INTENT_BUY_LONG", 0.01, 0.55, "c"), trade("slug-a", "ORDER_INTENT_SELL_LONG", 5, 0.8, "d"),
                                             {"type": "ACTIVITY_TYPE_POSITION_RESOLUTION"}]})
    assert [(f["key"], f["pay"]) for f in pm] == [("slug-a:long", 40.0), ("slug-b:short", 10.0)], pm
    assert abs(pm[0]["stake"] - 40 * M.all_in_prob(0.70, "polymarket")) < 1e-6 and abs(pm[1]["stake"] - 10 * M.all_in_prob(0.70, "polymarket")) < 1e-6

    # the board's quotes name each id
    g = {"id": "g1", "league": "NHL", "away": "Alder", "home": "Birch", "commence": "2026-12-28T00:10:00Z", "links": {},
         "lines": [{"market": "h2h", "point": None, "isMain": True, "fair": {"Alder": 0.45, "Birch": 0.55}, "fairAm": {"Alder": 122, "Birch": -122}, "fairWeight": 5,
                    "quotes": [{"book": "novig", "name": "Novig", "venue": True, "stale": False,
                                "prices": {"Alder": {"am": 130, "cost": 0.44, "edge": 0.01, "nid": "N1"}, "Birch": {"am": -140, "cost": 0.59, "edge": -0.04, "nid": "N2"}}}]}]}
    p = {"id": "g1", "league": "NHL", "away": "Alder", "home": "Birch", "commence": "2026-12-28T00:10:00Z", "market": "player_shots_on_goal", "links": {},
         "rows": [{"player": "P. Rowan", "team": "BIR", "point": 1.5, "fair": {"Over": 0.48, "Under": 0.52}, "fairAm": {"Over": 108, "Under": -108}, "fairWeight": 4,
                   "quotes": [{"book": "prophetx", "name": "ProphetX", "venue": True, "stale": True,
                               "prices": {"Over": {"am": 138, "cost": 0.42, "edge": 0.06, "lid": "L9"}}}]}]}
    idx = AB.index([g], [p])
    a = idx[("novig", "N1")]
    assert a["gameId"] == "g1" and a["market"] == "h2h" and a["side"] == "Alder" and a["label"] == "Alder ML" and a["fair"] == 0.45 and a["matchup"] == "Alder @ Birch"
    b = idx[("prophetx", "L9")]                                                       # a stale quote still names its id
    assert b["player"] == "P. Rowan" and b["point"] == 1.5 and b["side"] == "Over" and b["label"] == "P. Rowan Over 1.5 shots on goal" and b["team"] == "BIR"
    assert ("novig", "N2") in idx and len(idx) == 3
    # the saved board past 70 MB has no venue / name / kind / stale on its quotes (parts.fit_docs): the index still names every id
    # (Dec 27: KeyError 'venue' stopped every read from the first busy board on, so no fill logged itself)
    import parts as PT
    slim = lambda docs, key: json.loads(PT.fit_docs(docs, key, slim_mb=0))
    sg, sp = slim([g], "lines"), slim([p], "rows")
    assert "venue" not in sg[0]["lines"][0]["quotes"][0] and "name" not in sp[0]["rows"][0]["quotes"][0]
    assert AB.index(sg, sp) == idx

    # the bet a fill would log, in the ledger's own shape
    d = AB.to_doc(px[0], b)
    assert d["id"] == "auto-prophetx-w1" and d["venue"] == "prophetx" and d["venueName"] == "ProphetX" and d["stake"] == 0.72 and abs(d["dec"] - 2.38) < 1e-6
    assert d["am"] == 138 and d["status"] == "pending" and d["source"] == "auto" and d["auto_log"] is True and d["createdAt"] == "2026-12-27T10:24:36Z"
    assert d["gameId"] == "g1" and d["market"] == "player_shots_on_goal" and d["side"] == "Over" and d["point"] == 1.5 and d["player"] == "P. Rowan"
    assert d["legs"] == [{k: d[k] for k in ("gameId", "league", "commence", "matchup", "market", "side", "point", "player", "team", "label")} | {"fair": 0.48}]
    assert d["fairAtLog"] == 0.48 and d["date"] == "2026-12-27"                       # the Pacific day it was placed
    # matching a fill to a bet already logged by hand: same venue and the same named bet, or (no name) the stake and the time
    hand = [{"id": "mwclpx1", "venue": "prophetx", "gameId": "g1", "market": "player_shots_on_goal", "side": "Over", "point": 1.5, "player": "P. Rowan",
             "stake": 0.72, "createdAt": "2026-12-27T10:24:00Z"},
            {"id": "mwclnv1", "venue": "novig", "gameId": "g9", "market": "spreads", "side": "Kings", "point": 2.5, "stake": 199.99, "createdAt": "2026-12-27T01:50:00Z"},
            {"id": "mwclpx2", "venue": "prophetx", "gameId": "g1", "market": "player_shots_on_goal", "side": "Over", "point": 2.5, "player": "P. Rowan",
             "stake": 5, "createdAt": "2026-12-27T10:00:00Z"}]
    assert AB.match(px[0], b, hand) == "mwclpx1"
    assert AB.match(dict(px[0], stake=40), b, hand) == "mwclpx1"                      # the same bet topped up is still that bet
    assert AB.match(px[0], dict(b, point=3.5), hand) is None                           # another number: a new bet
    f = {"venue": "novig", "id": "o9", "key": "zz", "stake": 199.99, "pay": 248.5, "at": "2026-12-27T01:53:00Z", "result": None}
    assert AB.match(f, None, hand) == "mwclnv1"                                       # not on the board any more: stake and time
    assert AB.match(dict(f, at="2026-12-27T09:00:00Z"), None, hand) is None and AB.match(dict(f, stake=150), None, hand) is None
    assert AB.match(px[0], b, hand, used={"mwclpx1"}) is None                          # a hand bet answers one fill
    # the dry run's report: every fill once, what it is and what would happen; counts for the log
    rep = AB.report([px[0], f, nv[0], dict(ka[0], at="2026-12-27T00:00:00Z")], idx, hand)
    assert [r["what"] for r in rep["rows"]] == ["matched", "matched", "new", "unmapped"], rep["rows"]
    assert rep["rows"][2]["doc"]["label"] == "Alder ML" and rep["rows"][0]["hand"] == "mwclpx1" and "doc" not in rep["rows"][3]
    assert rep["counts"] == {"prophetx": {"matched": 1}, "novig": {"matched": 1, "new": 1}, "kalshi": {"unmapped": 1}}


def test_acctbets_sync():
    """Bets logging themselves, stage 2 (Dec 27, Vince: "finish the work I asked for last night"): a fill the exchange reports
    that no logged bet accounts for becomes a ledger bet, once. The first run only marks what is already there; a fill
    matching a bet logged by hand is left to it (each hand bet stands for one fill); a fill whose market has left the board
    is counted, not guessed; and a bet logged by hand after its fill logged itself is not logged twice"""
    import tempfile
    from datetime import datetime, timedelta, timezone
    import acctbets as AB
    idx = {("novig", "N1"): {"gameId": "g1", "league": "NHL", "commence": "2026-12-28T00:10:00Z", "matchup": "Alder @ Birch", "market": "h2h", "side": "Alder",
                             "point": None, "player": None, "team": "Alder", "label": "Alder ML", "fair": 0.45},
           ("kalshi", "T-1:yes"): {"gameId": "g2", "league": "NBA", "commence": "2026-12-28T01:10:00Z", "matchup": "Cedar @ Dune", "market": "player_points",
                                   "side": "Over", "point": 19.5, "player": "P. Rowan", "team": "Cedar", "label": "P. Rowan Over 19.5 points", "fair": 0.52}}
    f1 = {"venue": "novig", "id": "o1", "key": "N1", "stake": 25.0, "pay": 55.0, "at": "2026-12-27T17:00:00Z", "result": None}
    f2 = {"venue": "kalshi", "id": "k1", "key": "T-1:yes", "stake": 14.18, "pay": 25.0, "at": "2026-12-27T17:05:00Z", "result": None}
    f3 = {"venue": "prophetx", "id": "w9", "key": "L404", "stake": 8.0, "pay": 20.0, "at": "2026-12-27T17:06:00Z", "result": None}
    # the first run marks what is there and logs nothing (those bets were logged by hand before the switch-on)
    docs, st = AB.plan([f1], idx, {}, [])
    assert docs == [] and st["seeded"] and st["done"] == {"novig:o1": "seed"} and not AB.pending([f1], st)
    assert AB.pending([f1, f2], st) and not AB.pending([f1, f2], {})            # an unseeded state has nothing waiting on a ledger read
    # a new named fill nobody logged becomes a bet; one a hand-logged bet accounts for does not; one off the board is counted
    hand = {"id": "mwclx", "venue": "kalshi", "gameId": "g2", "market": "player_points_alternate", "side": "Over", "point": 19.5, "player": "P. Rowan",
            "stake": 14.18, "createdAt": "2026-12-27T17:06:30Z", "source": "manual"}
    docs, st2 = AB.plan([f1, f2, f3], idx, st, [hand])
    assert docs == [] and st2["done"]["kalshi:k1"] == "hand:mwclx" and st2["done"]["prophetx:w9"] == "unmapped" and len(st2["unmapped"]) == 1
    docs, st2 = AB.plan([f1, f2, f3], idx, st, [])
    assert [d["id"] for d in docs] == ["auto-kalshi-k1"] and docs[0]["stake"] == 14.18 and docs[0]["source"] == "auto" and docs[0]["status"] == "pending"
    assert docs[0]["gameId"] == "g2" and docs[0]["player"] == "P. Rowan" and st2["done"]["kalshi:k1"] == "auto-kalshi-k1"
    assert st2["made"][-1]["id"] == "auto-kalshi-k1" and AB.plan([f1, f2, f3], idx, st2, [])[0] == []          # once
    assert st["done"] == {"novig:o1": "seed"}                                                                  # the state handed in is not changed
    # two fills on the same bet, one logged by hand: the hand bet stands for one of them, the other logs itself (also on a later run)
    f4 = dict(f2, id="k2", at="2026-12-27T17:20:00Z", stake=30.0, pay=55.0)
    docs, st3 = AB.plan([f2, f4], idx, st, [hand])
    assert [d["id"] for d in docs] == ["auto-kalshi-k2"]
    docs, st3 = AB.plan([f2], idx, st, [hand])
    docs, st3 = AB.plan([f2, f4], idx, st3, [hand])
    assert [d["id"] for d in docs] == ["auto-kalshi-k2"], docs
    # a venue first read later than the others (Novig refuses some runners): what he bet since the switch-on is not swallowed by its seeding
    late = {"seeded": ["kalshi"], "onAt": "2026-12-27T16:00:00Z", "done": {}}
    docs, st4 = AB.plan([f1, dict(f1, id="o0", at="2026-12-27T15:00:00Z")], idx, late, [], read=["kalshi", "novig"])
    assert [d["id"] for d in docs] == ["auto-novig-o1"] and st4["done"]["novig:o0"] == "seed" and st4["seeded"] == ["kalshi", "novig"]
    assert AB.plan([f1], idx, dict(late, onAt="2026-12-27T18:00:00Z"), [], read=["kalshi", "novig"])[0] == []
    assert AB.plan([f1], idx, late, [], read=["kalshi"])[0] == []                    # not read this time: nothing said about it
    # an auto bet is never taken for a hand bet
    assert [d["id"] for d in AB.plan([f2, f4], idx, st, [dict(hand, id="auto-kalshi-k9", source="auto")])[0]] == ["auto-kalshi-k1", "auto-kalshi-k2"]

    # twin: a bet about to be logged by hand that already logged itself (same venue and bet, about the same stake) -> the auto id
    made = st2["made"]
    assert AB.twin(dict(hand, stake=14.2), made) == "auto-kalshi-k1"
    assert AB.twin(dict(hand, stake=40), made) is None                      # a second, bigger bet on the same thing is its own bet
    assert AB.twin(dict(hand, venue="novig"), made) is None and AB.twin(dict(hand, point=20.5), made) is None
    assert AB.twin({"venue": "kalshi", "market": None, "stake": 14.18, "createdAt": "2026-12-27T17:06:00Z", "legs": [{}, {}]}, made) is None   # a parlay is never a fill's twin

    # sync: reads, plans, writes each new bet once, and removes its own copy when the same bet turns up logged by hand
    class _Doc:
        def __init__(self, db, path):
            self.db, self.path = db, path

        def get(self):
            class S:
                exists = self.path in self.db.docs
            return S()

        def set(self, d):
            self.db.docs[self.path] = d

        def update(self, d):
            self.db.docs[self.path].update(d)

        def delete(self):
            self.db.docs.pop(self.path, None)

    class _Sn:
        def __init__(self, k, v):
            self.id, self._v = k.split("/")[1], v

        def to_dict(self):
            return self._v

    class _Db:
        def __init__(self):
            self.docs, self.reads = {}, 0

        def document(self, path):
            return _Doc(self, path)

        def collection(self, name):
            return self

        def where(self, *a):
            self.reads += 1
            return self

        def stream(self):
            return [_Sn(k, v) for k, v in self.docs.items()]
    with tempfile.TemporaryDirectory() as dd:
        os.makedirs(os.path.join(dd, "latest"))
        db, logs = _Db(), []
        now = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)
        run = lambda fills, t=now: AB.sync(db, dd, now=t, log=logs.append, fills=fills, idx=idx)
        assert run([f1]) == 0 and db.docs == {} and db.reads == 0                                      # seeded, nothing read or written
        assert run([f1], now + timedelta(minutes=1)) is None                                           # read at most every few minutes
        assert run([f1, f2], now + timedelta(minutes=10)) == 1 and db.reads == 1
        d = db.docs["bets/auto-kalshi-k1"]
        assert d["label"] == "P. Rowan Over 19.5 points" and d["venue"] == "kalshi" and d["stake"] == 14.18
        assert any("1 logged" in x for x in logs), logs
        assert run([f1, f2], now + timedelta(minutes=20)) == 0 and db.reads == 1                       # nothing new: no ledger read
        # he logs the same bet by hand on the site afterwards: the engine's own copy goes (his stays) at the hourly look
        db.docs["bets/abc"] = dict(hand, id="abc")
        assert run([f1, f2], now + timedelta(minutes=30)) == 0 and "bets/auto-kalshi-k1" in db.docs   # not yet an hour
        assert run([f1, f2], now + timedelta(minutes=95)) == 0 and "bets/auto-kalshi-k1" not in db.docs and "bets/abc" in db.docs
        assert json.load(open(os.path.join(dd, "latest", "acctbets_state.json")))["done"]["kalshi:k1"] == "hand:abc"
        # the switch
        os.makedirs(os.path.join(dd, "config"))
        json.dump({"off": True}, open(os.path.join(dd, "config", "acctbets.json"), "w"))
        assert run([f1, f2, f4], now + timedelta(minutes=200)) is None and "bets/auto-kalshi-k2" not in db.docs

    # the inbox: a hand-logged bet that already logged itself is not created again; what the hand entry knows is added to it
    import ledger as L
    with tempfile.TemporaryDirectory() as dd:
        os.makedirs(os.path.join(dd, "latest"))
        os.makedirs(os.path.join(dd, "fixes"))
        json.dump({"seeded": True, "done": {}, "made": made}, open(os.path.join(dd, "latest", "acctbets_state.json"), "w"))
        json.dump([{"op": "bet", "id": "h1", "doc": dict(hand, id="mwclh1", note="from his slip", group={"id": "a1", "kind": "arb", "i": 0})},
                   {"op": "bet", "id": "h2", "doc": dict(hand, id="mwclh2", venue="bovada")}], open(os.path.join(dd, "fixes", "new.json"), "w"))
        db = _Db()
        db.docs["bets/auto-kalshi-k1"] = {"id": "auto-kalshi-k1", "note": "Logged by itself."}
        assert L.apply_inbox(db, dd, log=lambda *a: None) == 1
        assert "bets/mwclh1" not in db.docs and "bets/mwclh2" in db.docs
        assert db.docs["bets/auto-kalshi-k1"]["group"] == {"id": "a1", "kind": "arb", "i": 0} and "from his slip" in db.docs["bets/auto-kalshi-k1"]["note"]
        assert set(json.load(open(os.path.join(dd, "latest", "inbox_state.json")))["done"]) == {"h1", "h2"}


def test_region_mode():
    """Nevada mode: only the books he can use there are venues, the fair still uses every book, and nothing built for the
    California apps (pick'em edges, discounted lines, the minute scan) is listed"""
    import copy, tempfile
    import arbscan as AS, discounts, region as RG
    ca = copy.deepcopy(C.BOOKS)
    nv = C.apply_region(copy.deepcopy(C.BOOKS), "NV")
    assert [k for k, b in nv.items() if b.get("venue")] == ["betmgm"]
    assert C.apply_region(copy.deepcopy(C.BOOKS), "CA") == ca and C.apply_region(copy.deepcopy(C.BOOKS), "mars") == ca
    assert all(nv[k]["weight"] == ca[k]["weight"] for k in ca)                      # the fair is built from the same books either way
    # where the region comes from: the environment, else the data repo's config/region.json, else California
    with tempfile.TemporaryDirectory() as dd:
        assert C.region_of({}, dd) == "CA"
        os.makedirs(os.path.join(dd, "config"))
        fn = os.path.join(dd, "config", "region.json")
        json.dump({"region": "NV"}, open(fn, "w"))
        assert C.region_of({}, dd) == "NV" and C.region_of({"SL_REGION": "CA"}, dd) == "CA" and C.region_of({"SL_REGION": "nv"}, dd) == "NV"
        json.dump({"region": "mars"}, open(fn, "w"))
        assert C.region_of({}, dd) == "CA"
        open(fn, "w").write("not json")
        assert C.region_of({}, dd) == "CA"
    # the books the sweeps name
    assert {"bovada", "novig", "kalshi", "prophetx", "polymarket_us"} <= set(C.sweep_books("CA"))
    nvs = C.sweep_books("NV")
    assert "betmgm" in nvs and {"pinnacle", "betonlineag", "lowvig"} <= set(nvs) and len(nvs) <= 10
    assert not {"bovada", "novig", "kalshi", "prophetx", "polymarket_us"} & set(nvs)
    nvl = C.sharp_lines_books("NV")
    assert "betmgm" in nvl and "bovada" not in nvl and len(nvl) <= 10 and "pinnacle" in nvl
    assert "bovada" in C.sharp_lines_books("CA") and "betmgm" not in C.sharp_lines_books("CA")

    doc = {"id": "g1", "league": "NBA", "sport": "basketball_nba", "home": "Warriors", "away": "Mavericks", "commence": "2026-12-29T03:40:00Z",
           "market": "player_points", "links": {}, "rows": [{
               "player": "Dan Gafford", "point": 10.5, "outcomes": ["Over", "Under"], "fair": {"Over": 0.62, "Under": 0.38}, "fairWeight": 6,
               "quotes": [], "mean": 12.0,
               "dfs": [{"book": "prizepicks", "name": "PrizePicks", "side": "Over", "point": 10.5, "p": 0.62, "edge": 0.043,
                        "disc": "main", "pOver": 0.66, "std": 14.5}]}]}
    old = {k: C.BOOKS[k].get("venue") for k in ("prizepicks", "novig", "bovada")}
    try:
        assert [e["book"] for e in build.edges([], [doc])] == ["prizepicks"]                       # California: the pick'em edge is listed
        assert [x["book"] for x in discounts.find([doc], "2026-12-28T00:00:00Z")] == ["prizepicks"]
        for k in old:
            C.BOOKS[k].pop("venue", None)
        assert build.edges([], [doc]) == []                                                        # Nevada: PrizePicks is not a venue
        assert discounts.find([doc], "2026-12-28T00:00:00Z") == []
    finally:
        for k, v in old.items():
            if v:
                C.BOOKS[k]["venue"] = v
    # the minute scan starts from an exchange he can use: none in Nevada, so nothing is watched (and nothing alerts)
    def quote(book, kind, over, under, venue, **ids):
        pr = {"Over": {"cost": over, "am": 100, **({"nid": ids["nid"]} if ids.get("nid") else {})},
              "Under": {"cost": under, "am": 100, **({"nid": ids["onid"]} if ids.get("onid") else {})}}
        return {"book": book, "name": book.title(), "kind": kind, "venue": venue, "stale": False, "prices": pr}
    def arb_doc(exch_venue):
        row = {"player": "Dan Gafford", "point": 10.5, "outcomes": ["Over", "Under"], "fair": {"Over": 0.52, "Under": 0.48},
               "quotes": [quote("novig", "exchange", 0.48, 0.54, exch_venue, nid="n-over", onid="n-under"), quote("betmgm", "book", 0.56, 0.49, True)]}
        return dict(doc, rows=[row])
    assert [x["book"] for x in AS.watch([], [arb_doc(True)], "2026-12-28T12:00:00Z")] == ["novig"]
    assert AS.watch([], [arb_doc(False)], "2026-12-28T12:00:00Z") == []

    # the switch on the site reaches the engine: settings/owner.region is copied to the data repo, where the next run reads it
    class _Snap:
        def __init__(self, d):
            self.d = d
        def to_dict(self):
            return self.d
    class _Ref:
        def __init__(self, d):
            self.d = d
        def get(self, timeout=None):
            return _Snap(self.d)
    class _Db:
        def __init__(self, d):
            self.d, self.reads = d, 0
        def document(self, path):
            assert path == "settings/owner"
            self.reads += 1
            return _Ref(self.d)
    from datetime import datetime, timezone
    now = datetime(2026, 12, 28, 20, 0, tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory() as dd:
        logs = []
        fn = os.path.join(dd, "config", "region.json")
        assert RG.sync(_Db({"bankroll": 500}), dd, now, log=logs.append) is None and not os.path.exists(fn)        # never set: nothing written
        assert RG.sync(_Db({"region": "NV"}), dd, now, log=logs.append) == "NV"
        saved = json.load(open(fn))
        assert saved["region"] == "NV" and saved["by"] == "site" and saved["at"].startswith("2026-12-28T20:00")
        assert RG.sync(_Db({"region": "NV"}), dd, now, log=logs.append) is None and json.load(open(fn)) == saved  # no change: not rewritten
        assert RG.sync(_Db({"region": "mars"}), dd, now, log=logs.append) is None and json.load(open(fn)) == saved
        assert RG.sync(_Db({"region": "CA"}), dd, now, log=logs.append) == "CA" and json.load(open(fn))["region"] == "CA"
        assert RG.sync(None, dd, now, log=logs.append) is None
        assert any("Nevada" in l for l in logs) and any("California" in l for l in logs)
    assert RG.status(now.isoformat(), "CA") == {"region": "CA"}
    assert RG.note("CA") == "" and "BetMGM" in RG.note("NV") and "Nevada app" in RG.note("NV")
    stt = RG.stamp({"updated": "x", "regionName": "Nevada", "regionVenues": ["BetMGM"], "regionSince": "y"}, "/nonexistent", "CA")
    assert stt == {"updated": "x", "region": "CA"}                                            # back home: the Nevada fields come off
    st = RG.status("2026-12-28T19:00:00Z", "NV")
    assert st["region"] == "NV" and st["regionName"] == "Nevada" and st["regionVenues"] == ["BetMGM"] and st["regionSince"] == "2026-12-28T19:00:00Z"

def test_closemkt_leg_not_started():
    """a parlay settled early on a lost leg: a later leg's game has no close yet, so nothing is measured or cached for it"""
    import tempfile
    from datetime import datetime, timezone
    import closemkt as CMK
    with tempfile.TemporaryDirectory() as dd:
        os.makedirs(os.path.join(dd, "latest"))
        leg = {"gameId": "g1", "market": "h2h", "side": "Home Team"}
        r = CMK.bet_close(dd, [leg], 2.0, lambda g: "icehockey_nhl", lambda g: "2026-12-27T03:00:00Z",
                          now=datetime(2026, 12, 26, 5, tzinfo=timezone.utc))
        assert r["pending"] and r["clv"] is None and r["closeAge"] is None
        assert json.load(open(os.path.join(dd, "latest", "closemkt_cache.json"))) == {}
        r = CMK.bet_close(dd, [leg], 2.0, lambda g: "icehockey_nhl", lambda g: "2026-12-27T03:00:00Z",
                          now=datetime(2026, 12, 27, 5, tzinfo=timezone.utc))
        assert not r.get("pending") and r["legs"][0]["why"].startswith("no pull")


def test_closemkt_main_number_moved():
    """Jan 1 audit: a main-line pick at a number the main line left by the close (Under 220.5, main 219.5) was measured
    "no consensus at this number" from the lines pull and the event pull's alternates at 220.5 were never read"""
    import tempfile, gzip
    import closemkt as CMK
    gid = "gmoved"
    def ev(markets):
        return {"id": gid, "sport_key": "basketball_nba", "commence_time": "2026-12-31T00:10:00Z",
                "home_team": "Detroit Pistons", "away_team": "New Orleans Pelicans",
                "bookmakers": [{"key": b, "title": b, "last_update": "2026-12-31T00:05:00Z", "markets": markets} for b in ("pinnacle", "draftkings", "fanduel")]}
    def tot(key, pt, o, u):
        return {"key": key, "last_update": "2026-12-31T00:05:00Z",
                "outcomes": [{"name": "Over", "price": o, "point": pt}, {"name": "Under", "price": u, "point": pt}]}
    with tempfile.TemporaryDirectory() as dd:
        os.makedirs(os.path.join(dd, "snapshots", "2026-12-31"))
        with gzip.open(os.path.join(dd, "snapshots", "2026-12-31", "000700_basketball_nba_lines.json.gz"), "wt") as f:
            json.dump([ev([tot("totals", 219.5, 1.91, 1.91)])], f)
        with gzip.open(os.path.join(dd, "snapshots", "2026-12-31", "000700_basketball_nba_event_gmoved.json.gz"), "wt") as f:
            json.dump(ev([tot("totals", 219.5, 1.91, 1.91), tot("alternate_totals", 220.5, 1.99, 1.83)]), f)
        leg = {"gameId": gid, "market": "totals", "side": "Under", "point": 220.5}
        r = CMK.leg_close(dd, leg, "basketball_nba", "2026-12-31T00:10:00Z")
        assert r.get("p") is not None and 0.5 < r["p"] < 0.56 and r["src"].endswith("E"), r
        leg2 = {"gameId": gid, "market": "totals", "side": "Under", "point": 219.5}
        r2 = CMK.leg_close(dd, leg2, "basketball_nba", "2026-12-31T00:10:00Z")
        assert r2["src"].endswith("L") and abs(r2["p"] - 0.5) < 0.01, r2
        leg3 = {"gameId": gid, "market": "totals", "side": "Under", "point": 230.5}
        r3 = CMK.leg_close(dd, leg3, "basketball_nba", "2026-12-31T00:10:00Z")
        assert r3["p"] is None and r3["why"] == "no consensus at this number", r3


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
    print("all tests passed")
