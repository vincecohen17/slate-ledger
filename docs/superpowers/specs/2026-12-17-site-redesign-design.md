# Site redesign: five screens built around what gets used

Date: 2026-12-17. Approved by Vince in chat ("good with whatever you think is best"), with his usage notes below.

## Intent

The site grew one feature at a time: 8 top-level screens, 5 tabs on Edges, 11 report sections, 13 analysis sections. Vince
uses a handful of them. He bets with the laptop open and the phone in hand, or follows a phone alert straight to an arb or
an edge. The redesign makes the things he does daily one tap away and moves the rest out of the way without deleting it.

What he said he looks at most: edges, arbs, the wallet, the ledger and its projected profit. The analysis pages are "too
much information".

## Goals

- Open the site and see what can be bet now and where today's money stands, on one screen.
- Phone links land on the exact thing (an arb, an edge tab), not a screen to dig through.
- Phone and laptop both first-class: thumb-reach navigation on the phone, wide layouts on the laptop.
- Every number that exists today is still reachable. Nothing is deleted, only moved or folded.

## Non-goals

- No new data, models or engine work. No change to how bets are logged or graded.
- No visual rebrand: same dark theme, fonts and components. Every price keeps American · implied % · decimal.

## Anti-goals

- A prettier site that takes more taps to reach arbs, edges, the wallet or projected profit.
- Hiding a warning (unverified arb, estimated payout, paper-only record) to make a screen cleaner.

## Constraints

- Plain ES modules on Firebase Hosting, no build step, free Spark plan (no extra reads or writes per view).
- Public repo: no bets, picks or odds in code, docs or test fixtures.
- Old links (#/edges, #/reports, ...) keep working.

## Approaches considered

1. **Regroup the navigation and add a Today screen; keep the existing screens as the building blocks (picked).** Five
   destinations, old routes aliased, sections folded where they are too long. Lowest risk: each existing view keeps
   working and is cleaned up one at a time, checked in a local preview at phone and laptop widths.
2. Rewrite every screen from scratch on a new layout. Cleanest result, but weeks of regressions on a site used daily,
   with no way to compare old and new side by side.
3. Only declutter (fold sections, rename tabs) and leave the navigation. Cheap, but the daily path stays three taps deep
   and nothing answers "what do I do now".

## Design

Navigation (top bar on laptop, bottom bar on phone):

    Today | Bet | Promos | Ledger | Research

- **Today** (new, the home screen): in this order
  1. Arbs you can take now (verified first; the ones past his 3% bar on top), each linking to its card.
  2. Best edges and take orders right now (top five, proven kinds only).
  3. Open bets with projected profit for today (the card he already reads on the Ledger).
  4. Wallet strip: what each app holds, and the arb fund.
  5. Promos waiting to be used; open picks (one line each, tap through).
- **Bet**: the current Edges screen. Tabs: Arbs | Edges | Take | Make | Teasers, each with its own link
  (#/bet/arbs ...) so phone alerts land on the right tab. Bet Lab opens from here.
- **Promos**: unchanged in this pass.
- **Ledger**: Bets | Wallet | Summary | Our picks. Summary is the Analysis page cut to what answers "am I winning and
  why" (headline numbers, the calendar, closing line value, where it wins and loses); the other sections sit under one
  "More detail" fold.
- **Research**: an index page linking Board, Live, Picks, Bet Lab and Reports.

Phases, each checked in the local preview at 390 px and 1280 px before it ships:

1. Navigation, route aliases, Today, Bet tab links, phone bottom bar, Summary fold.
2. Bet screen cards: one card layout for arbs, edges, take and make; less text per card.
3. Ledger and Wallet pass. 4. Promos pass. 5. Research index and Reports trim.

## Left to the builder

- Exact card contents on Today beyond the order above; breakpoints; which analysis sections count as "Summary".
- The local preview harness (a stub for the Firebase module fed from local files, never committed with data).
