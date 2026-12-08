# FIRMAMENT — the sky as a query

A third visual piece, after `/murmuration` and `/watershed`, and the first whose picture comes out
of a database. This is the whole plan: what the piece is, the decisions already taken and why, and
the phases still to do, each with a Definition of Done so that one instance can build a phase and
another can verify it. Nothing has landed yet.

**Phases are deleted as they land and the rest renumbered from 0**, as `ROADMAP.md` does. The
reasoning that survives a finished phase moves into the header of the file it describes. So a
phase number is a position in a queue; never cite one from outside this file.

## The piece

A plate of the whole sky, drawn from a star catalogue, in the colours the stars actually are.
Beside it, set as quietly as a caption, is the SQL that drew it.

The visitor does not paint anything. They change the question: _only the stars within fifty
parsecs; only the red giants; only Orion; only what you could see from a city_. The server builds
that question into a query, runs it against the catalogue, and the plate is redrawn from the rows
that come back, with the new SQL beneath it. A second plane, the Hertzsprung–Russell diagram, shows
the same rows by colour and true brightness, and a region drawn on one plane selects on the other.
The main sequence, scattered across the sky, is the moment the piece exists for.

It is two things at once and must stay both:

- **For a visitor, a beautiful, still object.** Nine thousand points of real colour on a dark
  field, with nothing moving that the visitor did not move.
- **For the owner, a ladder of query practice.** Every phase below introduces one family of SQL —
  filtering, dynamic composition, grouping, joins, window functions, a recursive CTE — and the
  piece cannot advance without it. The order of the phases is the order of the ladder.

### What is real, and what is drawn

Every star on the plate is a row, and every row on the plate was returned by the query printed
under it. The positions, magnitudes, colour indices and distances are the catalogue's; the
projection, the point size and the colour conversion are this route's, and they are named on
screen as such.

Two consequences worth stating, because both are tempting:

- **No constellation stick figures.** The lines between stars are a culture's drawing, not a
  column. The catalogue says which constellation a star is in, and the piece shows that as
  membership — a selection, a label at the brightest star — never as a line nobody measured.
- **No twinkle.** Twinkling is the atmosphere, and the catalogue has none. A star that flickers
  would be the first invented thing on the plate.

### Two states, said on screen

The dashboard tells a visitor which transport their numbers came from. This route does the same
with its plate, in one line of ordinary text under the SQL:

| State     | When                              | What is drawn                                                    |
| --------- | --------------------------------- | ---------------------------------------------------------------- |
| `queried` | The API answered                  | The rows the printed query returned, just now                    |
| `fixture` | The API is unreachable or errored | The default query's rows, committed earlier; the controls freeze |

In `fixture` the line says that the plate is the default query's result captured on a stated
date, and the controls are disabled rather than silently doing nothing. A visitor must never change
a control and see a picture that did not come from their question.

## Decisions already taken

Each of these was a fork. They are recorded so the next instance does not reopen them without a
measurement.

- **The catalogue is HYG.** The HYG database (David Nash, astronexus.com) merges Hipparcos, Yale
  Bright Star and Gliese, and is licensed **CC BY-SA 4.0**. That licence needs attribution on
  screen and in `docs/firmament-credits.md`, and share-alike on the database we derive from it. The
  derived SQLite is therefore CC BY-SA too, and says so. Note the version and the SHA-256 of the
  source CSV at fetch time; the build is reproducible from that pair and nothing else.
- **A second database, not a second schema in the hotel's.** The hotel's SQLite is a throwaway
  that each Vercel instance seeds at cold start. The catalogue is the opposite: committed, built
  once, opened **read-only** (`file:…?mode=ro&uri=true`) through its own engine. It shares nothing
  with `db/models.py` and no migration touches it. Alembic is for data that changes; this data
  doesn't.
- **The file is `.sqlite`, not `.db`.** `vercel.json` excludes `**/*.db` from the Python function
  bundle, rightly, because it is how the hotel's local database stays out of the deployment. A
  catalogue named `.db` would build, pass every local test, and be missing in production without a
  sound. Do not "fix" this by narrowing the exclude.
- **Visitors compose queries; they never write them.** The controls produce a `StarQuery`, a
  Pydantic model of whitelisted fields (magnitude range, distance range, spectral classes,
  constellations, a grouping, an ordering, a limit). A service turns it into a SQLAlchemy Core
  `select()`. There is no free-text SQL box: see §Deliberately not doing.
- **The SQL on screen is the SQL that ran.** The service compiles the statement once with
  `literal_binds` for display and executes the same statement object with bound parameters. A test
  holds the two to one source, so the caption cannot drift into an illustration of the query.
- **Every query has a ceiling.** A server-side row cap (start at 20,000; measure), a
  `set_progress_handler` that aborts a statement past a fixed budget of VM steps, and a 422 in the
  repo's error contract when either fires, naming the limit. A visitor who asks for too much is
  told so, not shown a truncated sky.
- **Layering as everywhere else.** `routers/firmament.py` validates and delegates;
  `services/firmament.py` composes and runs queries and imports nothing from FastAPI;
  `db/catalogue.py` owns the read-only engine. The composer is the part worth reading in an
  interview, so it is a pure function from `StarQuery` to `Select` and is tested as one.
- **Colour comes from B−V through a blackbody.** Temperature from the colour index by Ballesteros
  (2012), then a Planck spectrum through the CIE 1931 matching functions to sRGB, normalised so the
  brightest channel is 1. That is a physical claim, so it has a unit test against published
  reference temperatures (the Sun, B−V 0.65, near 5,800 K). Stars with no B−V are drawn neutral
  and counted on screen, not dropped silently.
- **Brightness is flux, not radius.** Point area scales with `10^(−0.4·m)`, clamped at the faint
  end so the limit of the query is still visible. The soft edge of each point is the point spread
  of a lens. It is content, because its size is the measurement, in the same way `/gallery`'s orbs
  carry their colour. It is not glow, and nothing outside the canvas gets one.
- **Hammer projection for the whole sky.** Equal-area, so the density of stars on the plate is the
  density on the sky, with a closed-form inverse that a region drawn by the visitor needs. Galactic
  coordinates, so the Milky Way's band is horizontal; the conversion from RA/Dec is one rotation
  matrix and is tested at the galactic poles.
- **Canvas 2D, not WebGL.** Nine thousand points redraw in a few milliseconds without a context, a
  shader or a compile, and the route stays out of `verify:shader`'s business. If a later phase
  wants the full 119,000 and canvas measures too slow, that is the moment to reopen this, with the
  measurement.
- **Not a spectacle.** `/murmuration` and `/watershed` hold an exemption from the interface rules
  because they exist to be beautiful and argue nothing. This piece argues something: that the
  picture is the query. So it takes no exemption. Nothing moves unless the visitor moved it, a
  redraw is a redraw rather than a transition, and its controls obey every rule in `CLAUDE.md` as
  they stand.

## Phases

### 0 — The catalogue

Build the data, and practise the part of SQL that comes before `SELECT`.

- `scripts/build-firmament-catalogue.py` (run via `npm run build:firmament-catalogue`) downloads
  the pinned HYG CSV, checks its SHA-256, and writes `backend/data/firmament.sqlite`.
- Schema, written as DDL by hand, not by the ORM: `star` (id, hip, proper name, ra, dec, galactic
  l and b, distance in parsecs or NULL, apparent and absolute magnitude, B−V or NULL, spectral
  type, spectral class as one letter, constellation code), and `constellation` (code, IAU name,
  genitive). `CHECK` constraints on ranges, a `FOREIGN KEY` from star to constellation, and indexes
  chosen from the queries in the later phases rather than guessed.
- The cut: the brightest stars only, at a limiting magnitude chosen so the file stays under ~3 MB.
  Measure the counts at 6.5, 7.5 and 8.5, write them here, pick one, and say why.
- Parsecs from parallax are only trustworthy for a nearby star. The HYG sentinel for "no good
  distance" becomes `NULL`, not a huge number, so `AVG(distance)` cannot be poisoned by it. A test
  asserts that no distance is above the sentinel's threshold.
- `npm run check:firmament-catalogue` fails when the committed file differs from what the script
  would build from the pinned CSV (compare a digest of the rows in id order, not the bytes;
  SQLite pages are not deterministic across versions).

**Query practice:** `CREATE TABLE`, constraints, `CREATE INDEX`, and `EXPLAIN QUERY PLAN` on each
index to prove it is used.

**DoD:** the file builds from a clean checkout. The check passes, and fails after one magnitude is
edited by hand. `docs/firmament-credits.md` names HYG, its version, its licence and the
share-alike. `EXPLAIN QUERY PLAN` output for each index is quoted in the build script's header.

### 1 — The plate

One query, one picture. No controls yet.

- `GET /api/firmament/stars` returns the default query's rows, by column (`ra`, `dec`, `mag`,
  `bv`… as parallel arrays) rather than as an array of objects, along with the SQL, the row count
  and the count of rows with no colour.
- `/firmament` draws them in the Hammer projection, faint stars first so bright ones sit on top,
  with the SQL in a `<pre>` beneath and the state line under that.
- The `fixture` state: `public/firmament-default.json` is the default response, committed and
  written by a script, never by hand.

**Query practice:** `SELECT` with a projection, `WHERE`, `ORDER BY`, `LIMIT`. Ordering by
magnitude **descending** is the painter's algorithm, and that is the first time `ORDER BY` decides
a picture.

**DoD:** the plate renders from the live API and from the fixture, and the state line says which.
A unit test checks that the projection maps the galactic centre to the middle of the plate and
both galactic poles to its top and bottom edges. The blackbody colour test passes. axe is clean.

### 2 — The composer

The visitor changes the question.

- Controls: a magnitude limit, a distance range, spectral classes (O B A F G K M, multi-select), a
  constellation picker. Each change is a new `StarQuery`, debounced, and a new plate and SQL.
- `services/firmament.py` gains `compose(q: StarQuery) -> Select`. Each optional field adds a
  clause only when set. NULL distances are excluded only when a distance filter is set, and the
  generated SQL shows exactly that.
- **Golden tests:** one `StarQuery` per test and the exact SQL string it must compile to. A change
  to the composer that alters the SQL has to change a golden on purpose.
- **Agreement tests:** for each golden, a hand-written raw SQL query, written separately, must
  return the same row ids. Two implementations that agree are the composer's proof, in the same
  spirit as `verify:watershed` holding the shaders to the reference model.
- The ceilings from §Decisions, with tests that trip each one.

**Query practice:** dynamic `WHERE` built clause by clause, `BETWEEN`, `IN` with a bound list,
`IS NULL`/`IS NOT NULL`, and why bound parameters are not string formatting.

**DoD:** every control changes the printed SQL and the plate together. Goldens and agreement tests
pass. A `StarQuery` with an unknown field is a 422 on the field that caused it, rendered next to
that control, as `/booking` does. The ceiling message names its limit.

### 3 — The diagram

A second plane: the same rows by colour and true brightness.

- `GET /api/firmament/hr` returns the selection **binned**: `GROUP BY` the B−V and absolute
  magnitude rounded to a grid, `COUNT(*)` per cell. The diagram is drawn as density, not as one
  point a star, and it says so.
- **Brushing**: a rectangle drawn on the diagram becomes a B−V range and an absolute-magnitude
  range in the `StarQuery`, so the plate shows where in the sky those stars are. A region drawn on
  the plate becomes a galactic l/b box, and the diagram shows what kind of stars live there.
- `HAVING` hides cells under a minimum count, and the control that sets it is labelled for what it
  does.

**Query practice:** `GROUP BY` on expressions, aggregate functions, `HAVING`, and the difference
between filtering rows (`WHERE`) and filtering groups (`HAVING`).

**DoD:** selecting the giant branch on the diagram redraws the plate with only giants, and the
printed SQL contains the absolute-magnitude range that did it. The binned counts sum to the plate's
row count, and a test holds them to it.

### 4 — The constellations

Membership as data, and the first window function.

- Each visible constellation is labelled once, at its brightest member in the current selection,
  found with `ROW_NUMBER() OVER (PARTITION BY constellation ORDER BY mag)` and kept where it is 1.
- A ranked list beside the plate gives each constellation's star count and total flux in the
  selection. Total flux is `SUM(power(10, -0.4 * mag))`. SQLite's math functions depend on how it
  was compiled, so check `power` exists in both Python runtimes (3.11 and Vercel's 3.12). If it does
  not, register it with `create_function` and say why in the header.
- The constellation's IAU name comes from a `JOIN`, never from a frontend lookup table.

**Query practice:** `JOIN`, window functions with `PARTITION BY`, a subquery or CTE to filter on a
window's result (which `WHERE` cannot do directly, and that is the lesson).

**DoD:** labels move to a different star when a filter removes the brightest one, and a test pins
one such case (Orion without its B stars). The ranked list's counts sum to the plate's.

### 5 — The neighbourhood

The one recursive query, and the piece's last image.

- Stars within 20 parsecs, drawn in 3D-to-2D as a local map around the Sun (x, y, z from the
  catalogue), still and turnable only by the visitor's drag.
- **Stepping stones:** starting at the Sun, which stars can be reached in hops of at most _d_
  parsecs? A recursive CTE walks it, with the hop and the path depth as columns. The map draws each
  hop as a line in the order the query found it. These lines are measurements, which is the
  difference from a stick figure.
- The self-join that finds neighbours has to use an index on a bounding box first, then the exact
  distance. `EXPLAIN QUERY PLAN` decides, quoted in the service header.

**Query practice:** `WITH RECURSIVE`, cycle prevention, self-joins, and reading a query plan to make
a join tractable.

**DoD:** for _d_ = 3 pc the reachable set matches a breadth-first search written in plain Python
over the same rows. The recursive query finishes inside the ceiling for every _d_ the control
offers.

### 6 — Wired in

- A card in `projects.data.ts`, a frame in `public/projects/` via `npm run frames:capture`, a
  rewrite in `vercel.json`, and the route in `scripts/emit-route-meta.mjs`, so a shared link gets
  the sky's card and not the home page's.
- e2e: the route under the network stub in both states, with axe.
- `CLAUDE.md`: a doc-map row update, and the claims above that are worth a failing build added to
  `check:docs`. The strongest candidates are the `.sqlite` extension, the read-only URI, no stick
  figures in the source, the caption and the statement sharing one object, and the credits file
  naming the licence.

**DoD:** all six gates and the e2e job pass. The card is on the home page. A shared link to
`/firmament` unfurls with its own title.

## Deliberately not doing

- **A free-text SQL box.** It can be made safe — a read-only connection, `set_authorizer` allowing
  only `SELECT` on two tables, a progress handler — but that is a security project with a sky
  attached, and the practice this piece exists for is composing queries, not sandboxing them.
- **Planets, the Moon, the visitor's horizon.** A sky for a place and time is an ephemeris, not a
  catalogue, and `/aubade` already reads the real sun. Keep the two apart.
- **Stick figures, mythology, star lore.** See §What is real.
- **An ORM model for the catalogue.** The point is to write the SQL. SQLAlchemy Core composes it;
  nothing maps a star to a Python object it doesn't need to be.
- **Postgres.** SQLite is what the deployment already runs, and every query on this ladder is
  standard enough to port. Moving costs a paid database or a cold one; the zero-cost rule forbids
  the first, and the second would break the `queried` state's promise.
