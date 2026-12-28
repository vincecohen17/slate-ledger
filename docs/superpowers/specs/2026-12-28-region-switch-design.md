# Region switch

**Why.** The board is built around the apps Vince can bet in California. Away from California most of them do not work, so
every edge, arb and alert at those apps is noise, and the one book he can use there is not treated as a venue at all.

**Goal.** One switch he flips himself. In a region other than California only that region's books are venues; everything
that lists, ranks or alerts on "a venue" follows. Flipping back restores the usual board.

**Non-goals.** No location detection. No new odds source: the feed's price for a state-licensed book is its national price,
so the site says to check the state's app. No change to the fair, to open bets, to grading or to the paper records.

**Approaches considered.**
1. A site-only filter. Fast, but phone alerts, the sweeps and the pick runs would still work the California apps.
2. A flag on every engine function that reads venues. Many call sites, easy to miss one.
3. (Chosen) Rewrite the venue flags once, where the book table is defined, from a region read at start-up. Every consumer of
   the flag follows with no change; the few places that ignored the flag get a check. The site filters at once as a bridge
   until the next engine run.

**Design.** `config.REGIONS`, `config.apply_region`, `config.REGION` (env, else the data repo's `config/region.json`, else CA).
`engine/region.py` copies the site's `settings/owner.region` to that file each run, stamps the status doc and words the alert
note. `site/js/region.js` mirrors the region table for the switch, the header pill, the Today note and the Bet tabs that are
off away from California.

**Tests.** `test_region_mode` (engine), `tests/node/region_test.mjs` (site).
