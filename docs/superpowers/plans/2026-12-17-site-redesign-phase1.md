# Site redesign, phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Five-destination navigation with a Today home screen, linkable Bet tabs, a phone bottom bar and a shorter Ledger summary, checked in a local preview.

**Architecture:** Existing views stay as they are and are re-homed: `app.js` gets a route table with aliases, a new `views/today.js` composes existing building blocks (arb cards, edge cards, `projectedCard`, wallet state), `views/research.js` is an index page. A preview harness swaps `js/fb.js` for a stub that feeds local JSON so headless Chrome can render every screen at phone and laptop widths.

**Tech Stack:** plain ES modules, no build step; Python (http.server, playwright with /usr/bin/google-chrome) for the preview; Node for unit checks.

**Spec:** docs/superpowers/specs/2026-12-17-site-redesign-design.md

## Global Constraints

- No bets, picks, odds or the owner's email in the repo: preview data lives outside it (`PREVIEW_DATA` dir), never committed.
- No extra Firestore reads or writes per view (free Spark plan). Today uses only what `S` already holds.
- Old links keep working: `#/edges`, `#/reports`, `#/picks`, `#/lab`, `#/live`, `#/ledger`, `#/promos`, `#/game/<id>`, `#/final/<key>`.
- Every price shows American · implied % · decimal (util `odds` / `oddsP`), never `am()` alone.
- Warnings stay visible: unverified arbs, estimated payouts, paper-only records.

## Review Focus

- Empty state: no arbs, no edges, no open bets, no wallet check-ins. Today must still render, each block saying what is missing in one line. (Task 3 test: `today_empty`.)
- A link to an unknown tab (`#/bet/nope`) lands on the default tab, not a blank screen. (Task 4 test: `tabOf("nope") === "opps"`.)
- An old link (`#/edges`, `#/reports`) highlights the right new nav item. (Task 2 test: `navOf`.)
- Phone width 390 px: no horizontal page scroll on Today or Bet; the bottom bar never covers the last card (page bottom padding). (Task 6 screenshots.)
- A re-render while typing in a field must not steal focus (existing `onChange` guard stays as is). (Task 2: guard untouched; checked by reading the diff.)

---

### Task 1: Preview harness

**Files:**
- Create: `tests/preview/fb_stub.js`, `tests/preview/serve.py`, `tests/preview/make_data.py`, `tests/preview/shoot.py`

**Interfaces:**
- Produces: `python tests/preview/make_data.py <data repo dir> <out dir>` writes `rt.json` ({"pre": {path: string}, "live": {...}}) and `fs.json` ({collection: {id: doc}}); `python tests/preview/serve.py <out dir> [port]` serves `site/` with `/js/fb.js` replaced by the stub and `/__data/*.json` from `<out dir>`; `python tests/preview/shoot.py <out dir> <png dir> route...` saves `<route>_390.png` and `<route>_1280.png`.

- [ ] Stub exports every name `site/js/fb.js` exports; `onAuthStateChanged` fires a fake user; `onSnapshot` and `onValue` answer from the two JSON files; writes are no-ops.
- [ ] `make_data.py` builds the `pre` tree with `engine/rt.pre_pieces` from the data repo's `latest/` files.
- [ ] Verify: `shoot.py` on `edges` and `ledger` produces four non-blank PNGs of the current site.
- [ ] Commit (code only).

### Task 2: Navigation and routes

**Files:**
- Create: `site/js/nav.js`, `site/js/views/research.js`, `tests/node/nav_test.mjs`
- Modify: `site/index.html`, `site/js/app.js`, `site/css/styles.css`

**Interfaces:**
- Produces: `navOf(base: string): "today"|"bet"|"promos"|"ledger"|"research"`; `renderResearch(el)`.

- [ ] Test (`node tests/node/nav_test.mjs`): `navOf("")==="today"`, `navOf("edges")==="bet"`, `navOf("bet")==="bet"`, `navOf("reports")==="research"`, `navOf("game")==="research"`, `navOf("board")==="research"`, `navOf("live")==="research"`, `navOf("picks")==="research"`, `navOf("lab")==="research"`, `navOf("ledger")==="ledger"`, `navOf("promos")==="promos"`, `navOf("whatever")==="today"`.
- [ ] `index.html`: nav links Today `#/`, Bet `#/bet`, Promos, Ledger, Research `#/research` (data-r = the navOf value). CSS: under 720 px the nav is a fixed bottom bar with five equal items and `main` gets bottom padding of 76 px plus the safe-area inset.
- [ ] `app.js`: routes `""`/`today` -> renderToday, `bet`/`edges` -> renderEdges, `research` -> renderResearch, `board` -> renderBoard; the rest unchanged. Highlight by `navOf(base)`. The live count pill moves to the Research item.
- [ ] `research.js`: five link cards (Board, Live with the in-play count, Picks with the open count, Bet Lab, Reports), each one line of what it is for.
- [ ] Run the node test; commit.

### Task 3: Today

**Files:**
- Create: `site/js/views/today.js`
- Modify: `site/js/views/edges.js` (export `oppCard`, `arbMin`), `site/js/views/ledger.js` (export the open-bets item builder if it is not already reachable)

**Interfaces:**
- Consumes: `oppCard(o)`, `edgeCard(e)`, `bindLog(root)`, `projectedCard({items,title})`, `walletAll()`, `fundState()`, `takeItems()`.
- Produces: `renderToday(el)`.

- [ ] Blocks in order: Arbs now (confirmed, not suspect, start in the future; arbs at or past `arbMin()` first; top 3, "all N" link to `#/bet/arbs`), Best edges now (unmuted, not avoid, top 5 by score, link `#/bet/edges`), Open bets (projectedCard, link `#/ledger`), Wallet strip (one chip per app: name, cash, bonus; arb fund value if started; link to the wallet tab), To use (unused promos count and open picks count as two link rows).
- [ ] Empty states: each block prints one muted line ("No arbs clear the checks right now", ...).
- [ ] Preview test `today_empty`: with empty `rt.json` / `fs.json` the screen renders five headings and no console error.
- [ ] Commit.

### Task 4: Bet tabs with links

**Files:** Modify `site/js/views/edges.js`, `site/js/app.js`; Create `tests/node/tabs_test.mjs`

**Interfaces:**
- Produces: `tabOf(slug: string): "opps"|"edges"|"takes"|"makers"|"teasers"` exported from `site/js/nav.js` (`arbs` -> `opps`, `take` -> `takes`, `make` -> `makers`, unknown -> `opps`); `renderEdges(el, slug?)`.

- [ ] Test: `tabOf("arbs")==="opps"`, `tabOf("edges")==="edges"`, `tabOf("take")==="takes"`, `tabOf("make")==="makers"`, `tabOf("teasers")==="teasers"`, `tabOf("nope")==="opps"`, `tabOf(undefined)==="opps"`.
- [ ] Tab order and labels: Arbs | Edges | Take | Make | Teasers. A tab click sets `location.hash = "#/bet/<slug>"`; `#/edges` keeps opening the Edges tab.
- [ ] Commit.

### Task 5: Ledger summary

**Files:** Modify `site/js/views/ledger.js`

- [ ] The Analysis tab is labelled "Summary". Its tab groups become: Summary (Day by day, Skill vs luck, Closing line value, Where you win and lose) and More detail (every other section). Tab order My bets | Wallet | Summary | Our picks.
- [ ] Commit.

### Task 6: Check and ship

- [ ] `node --check` on every changed module; `node tests/node/nav_test.mjs`; `node tests/node/tabs_test.mjs`; `node tests/node/promo_check.mjs corpus`; `python engine/tests/test_build.py`.
- [ ] `shoot.py` for `today bet/arbs bet/edges bet/take ledger research` at both widths; read every PNG: no horizontal overflow at 390, bottom bar clear of content, no blank block.
- [ ] Update `CLAUDE.md` (site section) and push (deploys the site).
