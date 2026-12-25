# Projected-profit card: views by day, game and swing (short design)

Approved by Vince in chat, Dec 24: "ok sounds good get that going all the changes you listed."

## Intent
The projected-profit card (Today, Ledger, Live, Picks) should say at a glance which open bets move the result most and
when each chunk of money comes back, without scrolling through every full-size ticket.

## Goals
- Three views, chosen by buttons on the card and remembered for the session: **Day** (default), **Game**, **Swing**.
  - Day: a section per settle day (the Pacific day of the bet's last game), each with a header: bets, staked,
    projected, worst, best. Rows inside by earliest start.
  - Game: the same sections per game, the score and clock (or the start time) in the header; bets that span games sit
    under "Across games".
  - Swing: one flat list, biggest win-to-loss gap first, each row tagged with its day.
- Every bet is one compact line: what it is, the chance now, a swing bar from the losing result to the winning one with
  a marker at the expected value, and the expected amount. Opening the line shows what the ticket shows today (legs,
  live progress, hedge, the math).
- Bets on the same number (an arb, a middle, a hedge) fold into one row. A pair that pays about the same either way
  reads "locked"; a pair that does not shows both ends. A rare both-win result (a middle landing) is named beside the
  row and left out of the swing.
- The three tiles on top (projected, chance to finish up, range) stay as they are.

## Non-goals
No change to how a bet's chance, expected value, linked groups or the overall range are computed. No new data.

## Definitions
- Swing of a bet: win minus lose (a free bet loses 0, so it counts from 0 up).
- Swing of a linked group: best minus worst over its results that have a 5%+ chance; results under 5% that pay outside
  that band are listed as "also" (the middle).
- Locked: the group cannot lose and its swing is at most 2% of the money staked on it (5 cents at least).
- Section worst / best: the sum of its rows' worst / best, as the card's own range does.

## Approaches considered
1. **Views inside the one card (chosen).** One component everywhere it appears; the day split, the game split and the
   swing order are the same rows regrouped.
2. A separate "Exposure" screen. More room, but a second place to look, and the card stays a long list.
3. Only a sort menu on the current tickets. Smallest change, but full-size tickets stay, and pairs still show twice.

## Left to the builder
Exact wording, bar styling, and how the open / closed state of a row is kept between the card's minute-by-minute
re-renders.
