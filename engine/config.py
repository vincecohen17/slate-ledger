"""Slate Ledger engine configuration.

Everything tunable lives here: which sports and markets we pull, which books
count as sharp, which venues Vince can actually bet in California, and the
credit budget rules that keep The Odds API usage under control.
"""

API_BASE = "https://api.the-odds-api.com/v4"

# Sports we cover. key -> short label used on the site.
SPORTS = {
    "basketball_nba": "NBA",
    "basketball_wnba": "WNBA",
    "icehockey_nhl": "NHL",
    "americanfootball_nfl": "NFL",
    "americanfootball_ncaaf": "NCAAF",
    "baseball_mlb": "MLB",
    "basketball_ncaab": "NCAAB",
    "soccer_epl": "EPL",
    "soccer_uefa_champs_league": "UCL",
    "soccer_uefa_europa_league": "UEL",
    "soccer_usa_mls": "MLS",
    "soccer_spain_la_liga": "La Liga",
    "soccer_germany_bundesliga": "Bundesliga",
    "soccer_italy_serie_a": "Serie A",
    "soccer_france_ligue_one": "Ligue 1",
    "soccer_mexico_ligamx": "Liga MX",
    "mma_mixed_martial_arts": "UFC",
    "boxing_boxing": "Boxing",
}

def label(sport):
    """Short league label; tennis tournaments come and go, so they are labelled by tour."""
    if sport in SPORTS:
        return SPORTS[sport]
    if sport.startswith("tennis_"):
        return "ATP" if "_atp_" in sport else "WTA"
    return sport


def wanted(sport):
    return sport in SPORTS or sport.startswith("tennis_atp") or sport.startswith("tennis_wta")


# Game-line pulls: one request per sport covers every game.
GAME_MARKETS = ["h2h", "spreads", "totals"]
GAME_REGIONS = ["us", "us2", "us_ex", "eu"]

# Player props, pulled per event. Full menus; MOCK_PROP_MARKETS limits the
# free-tier test so the 500 credits last.
PROP_MARKETS = {
    "basketball_nba": [
        "player_points", "player_rebounds", "player_assists", "player_threes",
        "player_points_rebounds_assists", "player_points_rebounds",
        "player_points_assists", "player_rebounds_assists", "player_blocks",
        "player_steals", "player_blocks_steals", "player_turnovers",
        "player_double_double", "player_triple_double", "player_first_basket",
    ],
    "icehockey_nhl": [
        "player_points", "player_goals", "player_assists", "player_shots_on_goal",
        "player_power_play_points", "player_blocked_shots",
        "player_goal_scorer_anytime", "player_goal_scorer_first",
        "player_total_saves",
    ],
    "americanfootball_nfl": [
        "player_pass_yds", "player_pass_tds", "player_pass_completions",
        "player_pass_attempts", "player_pass_interceptions", "player_pass_longest_completion",
        "player_rush_yds", "player_rush_attempts", "player_rush_longest",
        "player_receptions", "player_reception_yds", "player_reception_longest",
        "player_rush_reception_yds", "player_anytime_td", "player_1st_td",
        "player_sacks", "player_tackles_assists", "player_kicking_points",
        "player_field_goals",
    ],
    "americanfootball_ncaaf": [
        "player_pass_yds", "player_rush_yds", "player_reception_yds",
        "player_receptions", "player_anytime_td",
    ],
    "baseball_mlb": [
        "batter_hits", "batter_total_bases", "batter_home_runs", "batter_rbis",
        "batter_runs_scored", "batter_hits_runs_rbis", "batter_singles",
        "batter_doubles", "batter_walks", "batter_strikeouts", "batter_stolen_bases",
        "pitcher_strikeouts", "pitcher_outs", "pitcher_hits_allowed",
        "pitcher_earned_runs", "pitcher_walks", "totals_1st_1_innings",
    ],
}
MOCK_PROP_MARKETS = {
    "basketball_nba": ["player_points", "player_rebounds", "player_assists", "player_threes"],
    "icehockey_nhl": ["player_shots_on_goal", "player_points"],
    "americanfootball_nfl": ["player_pass_yds", "player_rush_yds", "player_reception_yds", "player_receptions"],
    "baseball_mlb": ["pitcher_strikeouts", "batter_total_bases"],
}
PROP_REGIONS = ["us", "us_dfs", "us_ex", "eu"]
MOCK_PROP_REGIONS = ["us", "us_dfs", "us_ex"]

# ---------------------------------------------------------------------------
# Books
# kind: sharp | exchange | book | dfs
# weight: weight in the sharp consensus (0 = shown but not used for fair)
# venue: True when Vince can bet it from California (or it stands in for a
#        CA product, e.g. DraftKings for DK Predictions)
# fee: fee model applied to the displayed price to get the all-in price
BOOKS = {
    "pinnacle":       {"name": "Pinnacle",        "kind": "sharp",    "weight": 4.0},
    "betfair_ex_eu":  {"name": "Betfair Ex",      "kind": "exchange", "weight": 3.0},
    "matchbook":      {"name": "Matchbook",       "kind": "exchange", "weight": 2.5},
    "novig":          {"name": "Novig",           "kind": "exchange", "weight": 2.0, "venue": True, "fee": "novig"},
    "prophetx":       {"name": "ProphetX",        "kind": "exchange", "weight": 2.0, "venue": True, "fee": "prophetx"},
    "kalshi":         {"name": "Kalshi",          "kind": "exchange", "weight": 1.5, "venue": True, "fee": "kalshi"},
    "polymarket_us":  {"name": "Polymarket US",   "kind": "exchange", "weight": 1.5, "venue": True, "fee": "polymarket"},
    "polymarket":     {"name": "Polymarket",      "kind": "exchange", "weight": 1.0, "fee": "polymarket"},
    "betopenly":      {"name": "BetOpenly",       "kind": "exchange", "weight": 0.5},
    "limitless":      {"name": "Limitless",       "kind": "exchange", "weight": 0.5},
    "lowvig":         {"name": "LowVig",          "kind": "sharp",    "weight": 1.5},
    "betonlineag":    {"name": "BetOnline",       "kind": "sharp",    "weight": 1.5},
    "circasports":    {"name": "Circa",           "kind": "sharp",    "weight": 3.0},
    # DK Predictions and FanDuel Predicts carry the same prices as the DraftKings and FanDuel books,
    # so the book feeds are shown under the names of the products Vince can use. Both apps add 2 cents a contract on top
    # (oddsmath.pred2c_fee, from his slips, Dec 25): their costs, edges and arb legs are all-in.
    "draftkings":     {"name": "DK Predictions",  "kind": "book",     "weight": 0.5, "venue": True, "twin": "DraftKings", "fee": "pred2c"},
    "fanduel":        {"name": "FanDuel Predicts", "kind": "book",    "weight": 0.75, "venue": True, "twin": "FanDuel", "fee": "pred2c"},
    "fliff":          {"name": "Fliff",           "kind": "book",     "weight": 0.0, "venue": True},
    "courtside":      {"name": "Courtside",       "kind": "book",     "weight": 0.0, "venue": True},
    "bovada":         {"name": "Bovada",          "kind": "book",     "weight": 0.25, "venue": True},
    "betmgm":         {"name": "BetMGM",          "kind": "book",     "weight": 0.25},
    "williamhill_us": {"name": "Caesars",         "kind": "book",     "weight": 0.25},
    "betrivers":      {"name": "BetRivers",       "kind": "book",     "weight": 0.25},
    "espnbet":        {"name": "theScore Bet",    "kind": "book",     "weight": 0.25},
    "fanatics":       {"name": "Fanatics",        "kind": "book",     "weight": 0.25},
    "prizepicks":     {"name": "PrizePicks",      "kind": "dfs",      "weight": 0.0, "venue": True},
    "underdog":       {"name": "Underdog",        "kind": "dfs",      "weight": 0.0, "venue": True},
    "pick6":          {"name": "DK Pick6",        "kind": "dfs",      "weight": 0.0, "venue": True},
    "dabble_us_dfs":  {"name": "Dabble",          "kind": "dfs",      "weight": 0.0, "venue": True},
    "betr_us_dfs":    {"name": "Betr",            "kind": "dfs",      "weight": 0.0, "venue": True},
}
DEFAULT_BOOK = {"kind": "other", "weight": 0.0}

# Region (Dec 28). Where he is decides which books he can bet: the venue flags above are California's. In another region
# only that region's books are venues (edges, arbs, alerts, sweeps and the site's lists all follow the flag); the fair is
# still built from every book. The region is read once, when this module loads: SL_REGION, else the data repo's
# config/region.json {"region": "NV"} (region.sync copies the site's switch there), else California.
REGIONS = {"CA": {"name": "California"},
           "NV": {"name": "Nevada", "venues": ("betmgm",)}}


def apply_region(books, region):
    """the book table with the region's venue flags; California (and any unknown region) leaves it as written"""
    venues = (REGIONS.get(region) or {}).get("venues")
    if not venues:
        return books
    for k, b in books.items():
        b.pop("venue", None)
        if k in venues:
            b["venue"] = True
    return books


def region_of(env, data_dir):
    r = (env.get("SL_REGION") or "").strip().upper()
    if not r:
        try:
            import json, os
            r = str(json.load(open(os.path.join(data_dir, "config", "region.json"))).get("region") or "").upper()
        except Exception:
            r = ""
    return r if r in REGIONS else "CA"


def _region():
    import os
    return region_of(os.environ, os.environ.get("DATA_DIR", "data"))


REGION = _region()
apply_region(BOOKS, REGION)

def book(key, title=None):
    b = dict(DEFAULT_BOOK)
    b.update(BOOKS.get(key, {"name": title or key}))
    b.setdefault("name", title or key)
    b["key"] = key
    return b

# Pick'em break-even per leg (2-pick power at 3x). Used to judge DFS lines.
DFS_BREAKEVEN = 0.5774

# Dabble payouts (Dec 16, re-fit Dec 17 on Vince's slips). The feed's Dabble price is not a payout: it is 1 + the app's
# per-pick multiplier (a standard pick is 2.0 = "1x"; a discounted pick shows 0.6x, 0.4x in the app). A 2-pick entry pays
# 3x times each pick's multiplier, and never less than 2.1x:
#     entry = max(2.1, 3 x m1 x m2),  m = feed - 1
# Slips: two standard picks 3x; a 0.6x pick + a standard one 2.1x (3 x 0.6 = 1.8, floored); 0.4x + 0.6x 2.1x; and the Dec 16
# slip the first rule missed (feed 1.77 and 1.75: 3 x 0.77 x 0.75 = 1.73, floored to the 2.1x the app showed; feed x 0.866
# said 2.32x). Per pick the engine uses the payout of an entry of two like picks: max(sqrt(2.1), 1.732 x m). Boosted picks
# (feed over 2.0) are unconfirmed, so they take the smaller of 1.732 x m and 1.732 x feed / 2. The feed carries only Dabble's
# main lines; its discounted alternate lines are not in it. Larger entries: the app's table times the multipliers, floors
# unknown. DFS_PRICE_SCALE stays as the list of feeds whose price needs converting (and the Dec 16 factor fix_pay undoes).
DFS_PRICE_SCALE = {"dabble_us_dfs": 0.8660}
DABBLE_BASE = {2: 3.0, 3: 6.0, 4: 10.0, 5: 20.0, 6: 35.0}
DABBLE_FLOOR2 = 2.1
PAY_RULE_V = 2          # edgecard.fix_pay / pickprices re-price anything logged under an older rule


def dabble_mult(feed):
    """the app's per-pick multiplier from the feed's price"""
    return max(0.05, min(feed - 1, feed / 2) if feed > 2 else feed - 1)


def dabble_entry(feeds):
    """what a Dabble entry of these feed prices pays (2-pick floor 2.1x; other sizes the table x multipliers, floor unknown)"""
    n = len(feeds)
    m = DABBLE_BASE.get(n, 3.0 ** (n / 2))
    for f in feeds:
        m *= dabble_mult(f)
    return round(max(DABBLE_FLOOR2, m) if n == 2 else m, 3)


def dfs_dec(book_key, dec):
    """a pick'em quote's {side: decimal} as the per-pick payout: for Dabble, a pick's share of an entry of two like picks"""
    if book_key not in DFS_PRICE_SCALE:
        return dec
    return {k: round(max(DABBLE_FLOOR2 ** 0.5, 3 ** 0.5 * dabble_mult(v)), 4) for k, v in dec.items() if isinstance(v, (int, float))}

# ---------------------------------------------------------------------------
# Data quality
MIN_DEC_PRICE = 1.015   # decimal prices at/under this (99c+) are placeholders with no liquidity
MIN_BOOK = 0.98         # a two-sided quote whose implied probs sum outside [MIN_BOOK, MAX_BOOK]
MAX_BOOK = 1.12         # is crossed or too wide to trust; it is shown but not used for the fair

# ---------------------------------------------------------------------------
# Signals
EDGE_LEAN = 0.015    # 1.5 pp over fair: worth a look
EDGE_STRONG = 0.03   # 3 pp: strong price
STALE_MINUTES = 20   # a book's market is stale if this far behind the freshest book

# ---------------------------------------------------------------------------
# Credit budget
MONTHLY_CREDITS = {"free": 500, "5m": 5_000_000}
MOCK_MAX_CREDITS = 260      # hard ceiling for one mock run
RESERVE_CREDITS = 40        # never go below this many remaining


# ---------------------------------------------------------------------------
# Plan + app-driven refresh
PLAN = "auto"            # "auto" reads the plan from the Odds API quota headers (500 = free, millions = 5m); or force "free" / "5m"
PLANS = {
    # per-run and per-day credit ceilings; props only on the paid plan
    "free": {"run_cap": 40, "day_cap": 80, "props": False, "min_lines_age": 120},
    "5m": {"run_cap": 6000, "day_cap": 175_000, "props": True, "min_lines_age": 0},
}
ACTIVE_MINUTES = 7       # the site counts as open if it pinged within this many minutes
# staleness (minutes) by how soon the game starts: (starts within hours, max age)
LINES_STALE = [(3, 5), (12, 15), (36, 60), (9999, 240)]
PROPS_STALE = [(3, 10), (12, 30), (36, 180)]          # no props beyond 36h
CLOSE_WINDOW_MIN = 25    # always capture prices for games starting this soon (CLV / grading)
CLOSE_STALE_MIN = 8
ROOM_MIN = 300           # a day's room under this (less than a few pulls) counts as the ceiling: closes only
CLOSE_OVERRUN = 40_000   # past the day's credit cap, close captures (games inside CLOSE_WINDOW_MIN) may spend this much more
EXTENDED_SLOWER = 3      # alternates, quarters/periods/innings and specials refresh 3x less often than core markets
# Hot games: on an open pick, one of Vince's pending bets, a live arb/middle, or a real edge (2%+, not muted / skip /
# estimated). Their prices refresh on this tighter clock whether or not the site is open (paid plan): (hours to start, minutes)
HOT_STALE = [(1, 4), (3, 6), (12, 12), (36, 30), (9999, 90)]
HOT_EDGE_MIN = 0.03
HOT_MAX = 60             # at most this many hot games (picks and bets first, then arbs, then the biggest edges)
HOT_DAY_SHARE = 0.85     # hot pulls with the site closed stop once the day has used this share of its paced cap
HOT_ASK_MIN = 5
# Background refresh (Dec 18, Vince: prices and alerts should not depend on the site being open). With the site closed
# every game still refreshes, on a slower clock than the site-open one (LINES_STALE / PROPS_STALE), while the day has used
# under BG_DAY_SHARE of its paced cap; that share opens up through the day (BG_HEAD of it from the day's first minute), so
# a busy morning cannot spend the evening's pulls. Hot games and closes keep their own faster clocks and budgets.
BG_LINES_STALE = [(3, 10), (12, 30), (36, 120), (9999, 480)]
BG_PROPS_STALE = [(3, 15), (12, 45), (36, 240)]          # no props beyond 36h
BG_DAY_SHARE = 0.7
BG_HEAD = 0.25
BG_ASK_MIN = 10          # the watcher asks for a board run this often while a game starts within BG_AHEAD_H
BG_AHEAD_H = 12
# Steam scanner (engine/steam.py, run by the watcher): main lines from the sharp books + Vince's venues every
# STEAM_EVERY_MIN for sports with a game starting within STEAM_AHEAD_H; a sharp move of STEAM_MOVE+ with a venue still
# at the old price worth STEAM_EDGE+ against the new fair is listed (site "Just moved") and alerted. 6 credits a sport a scan.
STEAM_EVERY_MIN = 5            # Nov 20: was 2 (up to 9.5k credits a day for ~5 windows a day; lag edges -16% on 65)
STEAM_AHEAD_H = 6
STEAM_WINDOW_MIN = 20
STEAM_MOVE = 0.02
STEAM_EDGE = 0.015
STEAM_DAY_MAX = 5000          # the watcher asks for an auto run this often while hot games are on the board
# Maker scan (engine/makerscan.py, from auto runs): early markets and fringe sports for the maker-order board. Main lines
# from sharp books + exchanges + Vince's books hourly (6 credits a sport; board sports only when their lines are 45+ min
# old; fringe sports with no exchange quotes skipped for a day), early alternates for NFL / NCAAF / NBA / NHL games
# 36-96 h out every 4 h (6 credits a game). Own daily cap.
MAKER_SCAN_EVERY_MIN = 60
MAKER_SCAN_ALT_EVERY_MIN = 240
MAKER_SCAN_DAY_MAX = 10000

# Monthly pacing on the 5M plan: the billing cycle restarts on this day of the month; part of each cycle is kept for
# historical-odds backtests; the rest is spread over the days left, weighted toward big slates.
LIVE_BOARD_CLEAR_MIN = 360  # free watcher passes rewrite a live board older than this (Dec 8: a Dec 4 board stayed up)
LIVE_DAY_CAP = 30_000     # credits a day for in-play prices (lines for every live game, props for the one being watched)
LIVE_PROP_EVERY_MIN = 2   # live props for the watched game refresh at most this often
LIVE_DIRECT_MAX = 5       # games in play a live pass re-prices from the exchanges' own books (the watched game and bet games first; ~3 s a game)
CYCLE_DAY = 27
HISTORY_RESERVE = 500_000
DAY_WEIGHT = {0: 1.0, 1: 0.85, 2: 0.85, 3: 1.1, 4: 0.9, 5: 1.6, 6: 1.7}   # Mon..Sun

# Books for event-level pulls: naming books costs 1 unit per 10 books, cheaper than whole regions.
EVENT_BOOKS = ["pinnacle", "betfair_ex_eu", "novig", "prophetx", "kalshi", "polymarket_us", "polymarket", "draftkings",
               "fanduel", "betonlineag", "lowvig",
               "prizepicks", "underdog", "pick6", "dabble_us_dfs", "betr_us_dfs", "bovada", "fliff", "betmgm", "espnbet"]

# Arb sweep (Dec 22): core markets from Vince's own venues only (under 10 books = 1 unit a market, half a full event pull) for
# games ARB_SWEEP_HRS out, every ARB_SWEEP_MIN minutes, so a new arb there is found in minutes, not in the 45 min - 4 h the
# full pulls take that far out. Leagues: where the arb record has them (NBA 38 a day at 3%+, NFL 5, NHL 1; college under 1).
# Dec 23 (Vince): Fliff takes no single picks, so it is never an arb leg (finder, minute scan) and the sweep does not pull it.
ARB_SKIP = ("fliff",)
# Dec 25 (Vince: "updating pinnacle and sharp books more frequently and consistently"): the sweep carries the sharp books that price
# props too (Pinnacle, BetOnline, LowVig), so the fair moves with them between full pulls: 10 books, still 1 unit a market.
def sweep_books(region):
    """his venues in the region plus the sharp books that price props (and, away from California, DraftKings and FanDuel,
    which the fair still weighs)"""
    venues = (REGIONS.get(region) or {}).get("venues")
    keep = (("bovada", "novig", "prophetx", "kalshi", "polymarket_us", "draftkings", "fanduel") if not venues
            else tuple(venues) + ("draftkings", "fanduel")) + ("pinnacle", "betonlineag", "lowvig")
    return [k for k in EVENT_BOOKS if k in keep]


ARB_SWEEP_BOOKS = sweep_books(REGION)
ARB_SWEEP_SPORTS = ("basketball_nba", "americanfootball_nfl", "icehockey_nhl")
ARB_SWEEP_HRS = (0.25, 36)     # to 36 h since Dec 24 (as far as full pulls carry props); from 15 min before the start since Dec 25 (was 3 h)
ARB_SWEEP_MIN = 10             # Dec 25: was 15
ARB_SWEEP_DAY_MAX = 35_000     # credits a Pacific day (refresh_state sweep {day, used})

# Sharp lines sweep (Dec 25): game lines (h2h / spreads / totals) from the sharp books and his sportsbooks, by name (under 10 books
# = 1 unit a market, 3 credits a sport against 12 for a full pull), for any sport with a game inside SHARP_LINES_HRS whose lines are
# over SHARP_LINES_MIN old when its full pull is not due. Merged into the cached lines; the exchanges are read from their own books.
def sharp_lines_books(region):
    venues = (REGIONS.get(region) or {}).get("venues")
    return ["pinnacle", "circasports", "betfair_ex_eu", "matchbook", "lowvig", "betonlineag"] + (list(venues) if venues else ["bovada"]) + ["draftkings", "fanduel"]


SHARP_LINES_BOOKS = sharp_lines_books(REGION)
SHARP_LINES_HRS = 36
SHARP_LINES_MIN = 5
SHARP_LINES_DAY_MAX = 8_000    # credits a Pacific day (refresh_state sharpLines {day, used})

# Every market The Odds API offers per sport (event endpoint), from its betting-markets catalog.
# Usage counts only the markets a game actually returns, so asking for everything costs nothing extra.
_GAME_ALT = ["alternate_spreads", "alternate_totals", "team_totals", "alternate_team_totals"]
_PERIOD_KINDS = ["h2h", "h2h_3_way", "spreads", "alternate_spreads", "totals", "alternate_totals", "team_totals", "alternate_team_totals"]


def _periods(periods, kinds=_PERIOD_KINDS, extra=()):
    return [f"{k}_{p}" for p in periods for k in list(kinds) + list(extra)]


_QH = ("q1", "q2", "q3", "q4", "h1", "h2")
_BB_GAME = _GAME_ALT + _periods(_QH)
_FB_GAME = _GAME_ALT + _periods(_QH)
_CBB_GAME = _GAME_ALT + _periods(("h1", "h2"))
_HK_GAME = _GAME_ALT + ["h2h_3_way", "btts"] + _periods(("p1", "p2", "p3"), extra=("btts",))
_MLB_GAME = _GAME_ALT + [f"{k}_1st_{n}_innings" for n in (1, 3, 5, 7)
                         for k in ("h2h", "h2h_3_way", "spreads", "alternate_spreads", "totals", "alternate_totals")]
_TEN_GAME = ["alternate_spreads", "alternate_totals", "h2h_s1", "h2h_s2", "spreads_s1", "alternate_set_spreads", "totals_s1",
             "alternate_set_totals", "alternate_totals_s1", "alternate_totals_s2"]
_SOC_GAME = ["alternate_spreads", "alternate_totals", "team_totals", "alternate_team_totals", "btts", "draw_no_bet", "double_chance",
             "h2h_h1", "h2h_h2", "totals_h1", "totals_h2", "spreads_h1", "alternate_totals_h1", "btts_h1", "btts_h2", "double_chance_h1",
             "alternate_spreads_corners", "alternate_totals_corners", "alternate_team_totals_corners", "corners_1x2",
             "alternate_spreads_cards", "alternate_totals_cards", "correct_score", "correct_score_h1", "halftime_fulltime", "to_qualify"]

_BB_P = ["player_points", "player_points_q1", "player_rebounds", "player_rebounds_q1", "player_assists", "player_assists_q1",
         "player_threes", "player_blocks", "player_steals", "player_blocks_steals", "player_turnovers",
         "player_points_rebounds_assists", "player_points_rebounds", "player_points_assists", "player_rebounds_assists",
         "player_field_goals", "player_frees_made", "player_frees_attempts", "player_first_basket", "player_first_team_basket",
         "player_double_double", "player_triple_double", "player_method_of_first_basket", "player_fantasy_points"]
_BB_ALT = [m + "_alternate" for m in ("player_points", "player_rebounds", "player_assists", "player_blocks", "player_steals",
           "player_turnovers", "player_threes", "player_points_assists", "player_points_rebounds", "player_rebounds_assists",
           "player_points_rebounds_assists", "player_fantasy_points")]
_FB_P = ["player_assists", "player_defensive_interceptions", "player_field_goals", "player_kicking_points", "player_pass_attempts",
         "player_pass_completions", "player_pass_interceptions", "player_pass_longest_completion", "player_pass_rush_yds",
         "player_pass_rush_reception_tds", "player_pass_rush_reception_yds", "player_pass_tds", "player_pass_yds", "player_pass_yds_q1",
         "player_pats", "player_receptions", "player_reception_longest", "player_reception_tds", "player_reception_yds",
         "player_rush_attempts", "player_rush_longest", "player_rush_reception_tds", "player_rush_reception_yds", "player_rush_tds",
         "player_rush_yds", "player_sacks", "player_solo_tackles", "player_tackles_assists", "player_tds_over", "player_tds",
         "player_1st_td", "player_anytime_td", "player_last_td"]
_FB_ALT = [m + "_alternate" for m in ("player_assists", "player_field_goals", "player_kicking_points", "player_pass_attempts",
           "player_pass_completions", "player_pass_interceptions", "player_pass_longest_completion", "player_pass_rush_yds",
           "player_pass_rush_reception_tds", "player_pass_rush_reception_yds", "player_pass_tds", "player_pass_yds", "player_pats",
           "player_receptions", "player_reception_longest", "player_reception_tds", "player_reception_yds", "player_rush_attempts",
           "player_rush_longest", "player_rush_reception_tds", "player_rush_reception_yds", "player_rush_tds", "player_rush_yds",
           "player_sacks", "player_solo_tackles", "player_tackles_assists")]
_MLB_P = ["batter_home_runs", "batter_first_home_run", "batter_hits", "batter_total_bases", "batter_rbis", "batter_runs_scored",
          "batter_hits_runs_rbis", "batter_singles", "batter_doubles", "batter_triples", "batter_walks", "batter_strikeouts",
          "batter_stolen_bases", "batter_fantasy_score", "pitcher_strikeouts", "pitcher_record_a_win", "pitcher_hits_allowed",
          "pitcher_walks", "pitcher_earned_runs", "pitcher_outs"]
_MLB_ALT = ["batter_total_bases_alternate", "batter_home_runs_alternate", "batter_hits_alternate", "batter_rbis_alternate",
            "batter_walks_alternate", "batter_strikeouts_alternate", "batter_runs_scored_alternate", "batter_hits_runs_rbis_alternate",
            "batter_singles_alternate", "batter_doubles_alternate", "batter_triples_alternate", "batter_fantasy_score_alternate",
            "pitcher_hits_allowed_alternate", "pitcher_walks_alternate", "pitcher_earned_runs_alternate",
            "pitcher_strikeouts_alternate", "pitcher_outs_alternate"]
_NHL_P = ["player_points", "player_power_play_points", "player_assists", "player_blocked_shots", "player_shots_on_goal",
          "player_goals", "player_total_saves", "player_faceoffs_won", "player_time_on_ice", "player_goal_scorer_first",
          "player_goal_scorer_last", "player_goal_scorer_anytime"]
_NHL_ALT = [m + "_alternate" for m in ("player_points", "player_assists", "player_power_play_points", "player_goals",
            "player_shots_on_goal", "player_blocked_shots", "player_total_saves", "player_faceoffs_won", "player_time_on_ice")]
_SOC_P = ["player_assists", "player_assists_alternate", "player_first_goal_scorer", "player_goal_scorer_anytime", "player_last_goal_scorer",
          "player_shots", "player_shots_alternate", "player_shots_on_target", "player_shots_on_target_alternate",
          "player_to_receive_card", "player_to_receive_red_card"]
_SOCCER = _SOC_GAME + _SOC_P

EVENT_MARKETS = {
    "basketball_nba": _BB_GAME + _BB_P + _BB_ALT,
    "basketball_wnba": _BB_GAME + _BB_P + _BB_ALT,
    "basketball_ncaab": _CBB_GAME + _BB_P + _BB_ALT,
    "americanfootball_nfl": _FB_GAME + _FB_P + _FB_ALT,
    "americanfootball_ncaaf": _FB_GAME + _FB_P + _FB_ALT,
    "icehockey_nhl": _HK_GAME + _NHL_P + _NHL_ALT,
    "baseball_mlb": _MLB_GAME + _MLB_P + _MLB_ALT,
    "mma_mixed_martial_arts": [], "boxing_boxing": [],
}
for _s in SPORTS:
    if _s.startswith("soccer_"):
        EVENT_MARKETS[_s] = _SOCCER


def core_markets(sport):
    """main player props and full-game alternates/team totals: the markets refreshed at full pace"""
    period = ("_q1", "_q2", "_q3", "_q4", "_h1", "_h2", "_p1", "_p2", "_p3", "_innings", "_s1", "_s2", "_corners", "_cards")
    out = []
    for m in event_markets(sport):
        if m.endswith("_alternate") or any(p in m for p in period) or m in ("correct_score", "halftime_fulltime", "player_method_of_first_basket"):
            continue
        out.append(m)
    return out


def event_markets(sport):
    """Event-level market list for a sport key (tennis tournaments come and go, so match by prefix)."""
    if sport.startswith("tennis_"):
        return _TEN_GAME
    return EVENT_MARKETS.get(sport, [])


def venue_ids(pe, prices=None, o=None):
    """a venue's own ids for one price, carried onto edges and arb legs so the price can be re-read from the venue and its
    bet slip opened without matching anything: Kalshi kt ("TICKER:yes"), Novig nid (+ onid, the other outcome's id: its best
    bid is this side's ask), ProphetX lid (its bet-slip line id)"""
    out = {k: pe[k] for k in ("kt", "nid", "lid", "pm", "bsid") if pe.get(k)}      # bsid: Bovada's outcome id (its own page, Dec 25)
    if pe.get("nid") and prices and len(prices) == 2:
        opp = next((x for k, x in prices.items() if k != o), None) or {}
        if opp.get("nid"):
            out["onid"] = opp["nid"]
    return out


NV_APP = "https://go.novig.co/JHQQ"                # Novig's app-link service: deep_link_value = the web link's path
PX_APP = "https://prophetx.onelink.me/E5Yi"      # ProphetX's app-link service: on a phone it opens the app with the pick in the slip


def slip_link(x, stake=None, phone=False):
    """a link that opens the venue with this exact bet in its slip, or None when the venue only has a game page (the site's
    fast.js slipLink, kept the same). x: an edge or an arb leg carrying venue_ids (+ vl, its game page, for Kalshi's path).
    phone: the link is for a phone (alerts): ProphetX then gets its app link, which on a computer only opens the home page"""
    b = x.get("book")
    if b == "novig" and x.get("nid"):
        path = f"events/{x['nid']}/oddsapi/{round(float(stake), 2):g}" if stake and stake > 0 else f"events/{x['nid']}/oddsapi/0"
        return f"{NV_APP}?deep_link_value={path.replace('/', '%2F')}" if phone else f"https://novig.com/{path}"
    if b == "prophetx" and x.get("lid"):
        return f"{PX_APP if phone else 'https://www.prophetx.co/'}?action=addtobetslip&lineID={x['lid']}&currency=cash"
    if b == "prizepicks" and x.get("pp"):
        return f"https://app.prizepicks.com/?projections={x['pp']}"
    if b == "kalshi" and x.get("kt") and x.get("vl"):
        ticker, _, side = x["kt"].partition(":")
        event, series = "-".join(ticker.split("-")[:-1]), ticker.split("-")[0]
        parts = x["vl"].split("?")[0].split("/markets/")
        slug = parts[1].split("/")[1] if len(parts) > 1 and len(parts[1].split("/")) > 1 else None
        return f"https://kalshi.com/markets/{series}/{slug}/{event}?marketTicker={ticker}&orderSide={side or 'yes'}" if slug and event else None
    return None


def open_link(x, stake=None, phone=False):
    """the slip link, else the venue's page for the game (https only), else None"""
    vl = x.get("vl")
    return slip_link(x, stake, phone) or (vl if isinstance(vl, str) and vl.startswith("https://") else None)
