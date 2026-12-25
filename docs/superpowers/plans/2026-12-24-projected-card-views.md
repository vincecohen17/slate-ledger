# Projected-card views Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Regroup the projected-profit card into Day / Game / Swing views with one compact, expandable line per bet and linked pairs folded into one row.

**Architecture:** A new import-free module `site/js/pjview.js` turns the card's projected rows into "units" (a bet, or a linked group) with worst / best / swing, and groups units into sections; `site/js/projected.js` renders sections and rows and keeps the chosen view and open rows across re-renders. No change to `project`, `summary` or `linked`.

**Tech Stack:** plain ES modules, Node's built-in assert for tests, the Playwright preview in `tests/preview/`.

**Spec:** docs/superpowers/specs/2026-12-24-projected-card-views-design.md

## Global Constraints
- The repo is public: no bets, odds data or picks in code, tests or docs (tests use invented names and amounts).
- Prices keep the site's three-way display helpers; money through the card's `fmt`.
- No sideways scroll at 390 px; rows are `<details>` so they work without script.

## Review Focus
- A linked group whose every result is under 5% likely, or a single result: swing 0, never NaN or -Infinity.
- A bet with no known start or day: sorts last, lands in a "Date not known" / "Other" section, never dropped.
- A pushed bet or one with no chance (p null): swing 0, still listed.
- A free bet (lose 0): bar starts at zero, not left of it.
- Units mode (picks): staked reads units, no dollar signs forced.

---

### Task 1: pjview.js and lastStart

**Files:**
- Create: `site/js/pjview.js`
- Modify: `site/js/pjmath.js` (add `lastStart`)
- Test: `tests/node/pjview_test.mjs`, `tests/node/pjmath_test.mjs`

**Interfaces:**
- Produces: `lastStart(b, startOf) -> iso | ""` (latest leg start, mirrors `firstStart`).
- Produces: `unitsOf(rows, meta) -> unit[]`; `rows` are `project()` rows after `summary()` set `r.link`; `meta(b) -> {day, start, games: string[]}`.
  `unit = {kind: "bet"|"group", key, name, rows, worst, best, swing, ev, p, staked, locked, also: [{label, p, pay}], regions, day, start, games}`.
- Produces: `sections(units, view) -> [{key, units, n, staked, ev, worst, best, start}]`, view in `"day" | "game" | "swing"`; game key is the game id or `"*"`.
- Produces: `barOf(u, M) -> {l, r, e}` percentages on a track whose middle (50) is zero and whose half-width is `M` dollars; `scaleOf(units) -> M`.

- [ ] Step 1: write `tests/node/pjview_test.mjs` covering: single bet swing = win - lose; free bet (lose 0); push / p null -> swing 0; a two-bet middle (regions 49% +1.48, 2% +102.98, 49% +1.50) -> one unit, worst 1.48, best 1.50, locked, `also` holds the 2% result; an unlocked pair (+6.18 / -30.36) -> swing 36.54, not locked; day sections ordered by day with unknown last and rows by start; game sections with a two-game parlay under `"*"`; swing view sorted by swing; `barOf` for a loss/win bet and a free bet; `lastStart`.
- [ ] Step 2: run `node tests/node/pjview_test.mjs` — Expected: FAIL (module not found).
- [ ] Step 3: implement `site/js/pjview.js` and `lastStart`.
- [ ] Step 4: run `node tests/node/pjview_test.mjs && node tests/node/pjmath_test.mjs` — Expected: both print their "ok" line.
- [ ] Step 5: commit.

### Task 2: the card

**Files:**
- Modify: `site/js/projected.js` (`projectedCard`), `site/css/styles.css`

**Interfaces:**
- Consumes: Task 1's exports; `summary(rows)` (sets `r.link`), `gameState`, `progress`, `mathFold`, `hedgeHtml`.

- [ ] Step 1: in `projectedCard`, after `summary`, build units with `meta` from `dayOf` (else `ptDay(lastStart)`), `firstStart` and each bet's leg game ids; render the view buttons (`data-pjv`), sections with headers, and each unit as `<details class="pj-row" data-pjr>`; the old ticket body (legs, hedge, math) becomes the row body; the separate linked-groups block goes (its regions move into the group row's body).
- [ ] Step 2: keep `VIEW` (sessionStorage `sl.pjview`, try/catch) and `OPEN_ROW` at module level; one document `click` listener on `[data-pjv]` sets the view and re-renders through a `hashchange` event; the existing `toggle` listener also tracks `data-pjr`.
- [ ] Step 3: styles for `.pj-views`, `.pj-sec`, `.pj-row`, `.pj-sw` in `site/css/styles.css`.
- [ ] Step 4: run every Node test (`for f in tests/node/*_test.mjs; do node $f; done`) — Expected: each prints ok, exit 0.

### Task 3: preview and ship

- [ ] Step 1: build preview data from a private copy of the data files plus today's open bets (outside git), run `python tests/preview/shoot.py <data> <png> "" ledger/bets live` — Expected: exit 0 (no page error, no sideways scroll); read the 390 px shots of each view.
- [ ] Step 2: add the CLAUDE.md note, merge to main, push.
