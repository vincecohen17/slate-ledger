"""Odds math. Pure functions, no I/O."""
import math


def implied_from_decimal(d):
    return 1.0 / float(d)


def american_from_prob(p):
    p = float(p)
    if p <= 0 or p >= 1:
        return None
    return round(100.0 * (1 - p) / p) if p < 0.5 else round(-100.0 * p / (1 - p))


def american_from_decimal(d):
    d = float(d)
    if d <= 1:
        return None
    return round((d - 1) * 100) if d >= 2 else round(-100 / (d - 1))


def decimal_from_prob(p):
    return 1.0 / p


def no_vig(probs):
    """Multiplicative de-vig of a full set of outcome probabilities."""
    s = sum(probs)
    return [p / s for p in probs] if s > 0 else probs


def kalshi_fee(p):
    """Kalshi taker fee per $1 contract at price p (0-1): 0.07 p (1 - p). Charged on the whole order to a hundredth of a
    cent, not rounded up to a cent a contract: Vince's own fills (read from his account Dec 17) paid $0.4332 on 25 at 55c,
    $0.1506 on 16 at 16c, $0.0040 on 1 at 94c. The old cent-a-contract ceiling overcharged (2c against 1.73c at 55c)."""
    return 0.07 * p * (1 - p)


POLY_TAKER_K = 0.11      # app takers under $10k of 30-day volume (docs.polymarket.us/fees); $10k+ 0.10, $50k+ 0.09, API orders 0.0695


def polymarket_fee(p):
    """Polymarket US taker fee per $1 contract: K p (1 - p), K by the account's 30-day taker volume. Vince's own fills (his
    account's activity, Dec 15) paid $0.64 on 39.28 at 82c and $1.30 on 50 at 62c: K = 0.11. It was 0.05 here before."""
    return POLY_TAKER_K * p * (1 - p)


def novig_fee(p):
    """Novig taker fee per $1 contract: 0.03 p (1 - p). Measured on Vince's own fills (Dec 15: a 40.0% price cost 40.72%,
    a 33.0% price 33.67%); the feed's Novig price is before it. Makers pay nothing."""
    return 0.03 * p * (1 - p)


def prophetx_fee(p):
    """ProphetX taker fee per $1 contract: 0.025 x P x (1 - P), charged at the trade (its Fee Schedule for Straight Contracts,
    v1.1, Dec 9 2026; makers pay 0.01 x P x (1 - P), in makers.MAKER_FEE_K). Vince's Dec 17 fill agrees within 2 cents.
    The feed's and the venue's own ladder prices are before it."""
    return 0.025 * p * (1 - p)


def pred2c_fee(p):
    """DK Predictions and FanDuel Predicts: a flat 2 cents a $1 contract on top of the price the app shows, which is the
    sister sportsbook's implied price. From Vince's own slips (Dec 17-25): FanDuel Predicts $0.96 on 48.08 contracts at 50c,
    $0.74 on 36.76 at 66c, $0.45 on 23.93 at 19c, $0.43 on 21.75 at 21c; DK Predictions 54% cost 56c ($24.64 for 44),
    87% cost 89c ($34.71 for 39), 36% cost 38c ($9.88 for 26). Not a p (1 - p) fee: the same 2c at every price."""
    return 0.02


FEES = {"kalshi": kalshi_fee, "polymarket": polymarket_fee, "novig": novig_fee, "prophetx": prophetx_fee, "pred2c": pred2c_fee}


def all_in_prob(price_prob, fee_model=None):
    """Cost of one $1-payout contract including fees = break-even probability."""
    if not fee_model:
        return price_prob
    return min(0.999, price_prob + FEES[fee_model](price_prob))


def ev_per_dollar(fair_p, cost_p):
    """Expected profit per $1 staked when paying cost_p for a fair_p outcome."""
    return fair_p / cost_p - 1.0


def kelly_fraction(fair_p, cost_p):
    b = 1.0 / cost_p - 1.0
    if b <= 0:
        return 0.0
    f = (b * fair_p - (1 - fair_p)) / b
    return max(0.0, f)
