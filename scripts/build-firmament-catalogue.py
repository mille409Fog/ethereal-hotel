"""Build `/firmament`'s star catalogue, and check that the committed one is current.

    npm run build:firmament-catalogue   # fetch the pinned HYG CSV, write the .sqlite
    npm run check:firmament-catalogue   # what CI runs: is the committed file current?

`backend/data/firmament.sqlite` is a second database beside the hotel's, and the
opposite of it: built once from a pinned source, committed, and opened read-only.
FIRMAMENT.md §Decisions has why. This file is the only thing that writes it.

## The source

HYG v4.1 (David Nash, astronexus.com), pinned to one commit of its GitHub archive
and to the SHA-256 of the CSV at that commit. The build is reproducible from that
pair and nothing else: the CSV is downloaded once into `.cache/firmament/`
(ignored by git), and a file whose digest differs is refused rather than used.
HYG is CC BY-SA 4.0, so the database built from it is too, and it says so itself
in its `provenance` table. `docs/firmament-credits.md` is the human-readable
half of that.

## What is changed on the way in, and why

- **The cut is apparent magnitude 6.5**, the naked-eye limit under a dark sky.
  FIRMAMENT.md records the counts at 6.5, 7.5 and 8.5 and the reasons for this
  one. The `CHECK` on `mag` carries the same number, so a row past the cut
  cannot be inserted by anybody.
- **The distance sentinel becomes NULL.** HYG writes 100000 pc for a star with
  missing or dubious parallax. Left as a number it would dominate any
  `AVG(distance)`. HYG also *derived* `absmag` and x/y/z from that sentinel,
  which would put 206 stars near absolute magnitude -14 on the H-R diagram, so
  those columns go NULL with it. The `CHECK`s hold the four together.
- **The Sun is not a row.** HYG's id 0 is Sol, at RA 0 and Dec 0, which is not
  where it is; it has no constellation either. The Sun is the origin of x/y/z,
  and a query that wants it as a starting point names (0, 0, 0).
- **Galactic l and b are computed here**, by the Hipparcos rotation from ICRS
  (ESA SP-1200, vol. 1, §1.5.3), and rounded to 1e-6 degrees. The rounding is
  for the check, not the picture: libm differs between Windows and Linux in the
  last bit, and an unrounded value would make the digest a function of the OS.
- **`spectral_class` is one Morgan-Keenan letter, O B A F G K M, or NULL.** It
  is read from `spectral_type` after a subdwarf (`sd`) or dwarf (`d`) prefix.
  Types off that sequence (white dwarfs `D…`, carbon stars `C`/`R`/`N`, `S`
  stars, Wolf-Rayet `W…`, `pec`) keep their text in `spectral_type` and have no
  class, because none of them is a temperature class on the MK sequence.
- **Constellation names come from the IAU's list** of 88 (iau.org), as a table
  in this file. HYG carries only the three-letter code. The build fails if HYG
  uses a code the table does not have.

## The indexes, and the queries that chose them

Each index is there for a query a later phase of FIRMAMENT.md will run, and the
build fails if SQLite's planner stops using it for that query (`INDEX_PROOFS`
below). The plans, as `EXPLAIN QUERY PLAN` printed them on the committed file:

`star_mag`: the default plate, painted faint stars first.

    SELECT id, ra, dec, mag, bv FROM star ORDER BY mag DESC
    `--SCAN star USING INDEX star_mag

`star_distance`: a distance range ("only the stars within fifty parsecs").

    SELECT id FROM star WHERE distance BETWEEN 0 AND 50
    `--SEARCH star USING COVERING INDEX star_distance (distance>? AND distance<?)

`star_constellation_mag`: one constellation, brightest first. This is also the
order `ROW_NUMBER() OVER (PARTITION BY constellation ORDER BY mag)` wants, and
it is the index the foreign key's checks use.

    SELECT id, mag FROM star WHERE constellation = 'Ori' ORDER BY mag
    `--SEARCH star USING COVERING INDEX star_constellation_mag (constellation=?)

Both of those are *covering*: every column the query names is in the index, so
SQLite never reads the table itself. A query that also wants `ra` and `dec`
reads the same index and then the table, and the plan drops the word.

`star_x`: the neighbourhood's self-join, narrowed by a bounding box on x
before the exact distance is computed.

    SELECT a.id, b.id FROM star AS a JOIN star AS b
      ON b.x BETWEEN a.x - 3 AND a.x + 3
     AND b.y BETWEEN a.y - 3 AND a.y + 3
     AND b.z BETWEEN a.z - 3 AND a.z + 3
     WHERE a.distance <= 20
    |--SEARCH a USING INDEX star_distance (distance<?)
    `--SEARCH b USING INDEX star_x (x>? AND x<?)

No index on `spectral_class`: it has seven values across nine thousand rows,
so a lookup per class reads most of the table by a slower path than a scan.
None on `bv` or `absmag` either: the H-R diagram groups every selected row, so
it scans whatever it is given.

## Why `--check` compares rows and not bytes

SQLite does not promise the same pages from the same rows across versions, and
CI runs two Pythons with two SQLites. So `digest()` hashes what the database
*says*: every schema statement, then every row of every table in primary-key
order, each value as `repr()`, which round-trips a float exactly. `--check`
builds a fresh file from the pinned CSV in a temporary directory and fails if
its digest differs from the committed file's. Editing one magnitude by hand
fails it, and `backend/tests/test_firmament_catalogue.py` proves that.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import math
import os
import sqlite3
import sys
import tempfile
import urllib.request
from collections.abc import Iterable, Iterator
from dataclasses import astuple, dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT = REPO_ROOT / "backend" / "data" / "firmament.sqlite"
CACHE = REPO_ROOT / ".cache" / "firmament"

HYG_VERSION = "v4.1"
HYG_COMMIT = "3bf37f4b2d5460e1278286320d1d62fab9b493c1"
HYG_FILE = "hygdata_v41.csv"
HYG_URL = (
    "https://raw.githubusercontent.com/astronexus/HYG-Database/"
    f"{HYG_COMMIT}/hyg/CURRENT/{HYG_FILE}"
)
HYG_SHA256 = "d9f69fd86bbf90a4e4d52b4c5c53eacfa6dfc0bfdef85bfd94f095e0bebe4ebd"
HYG_LICENCE = "CC BY-SA 4.0"

LIMITING_MAGNITUDE = 6.5
"""The cut. FIRMAMENT.md has the counts it was chosen from."""

DISTANCE_SENTINEL = 100_000.0
"""HYG's "no good parallax": any `dist` at or above this is not a distance."""

GALACTIC_DECIMALS = 6

MK_CLASSES = "OBAFGKM"

# ICRS -> galactic, Hipparcos (ESA SP-1200, vol. 1, eq. 1.5.11), row by row.
ICRS_TO_GALACTIC = (
    (-0.0548755604162154, -0.8734370902348850, -0.4838350155487132),
    (+0.4941094278755837, -0.4448296299600112, +0.7469822444972189),
    (-0.8676661490190047, -0.1980763734312015, +0.4559837761750669),
)

# The IAU's 88: code, name, genitive. Serpens is one constellation in two
# parts, and HYG gives both parts the one code, as the IAU does.
CONSTELLATIONS: tuple[tuple[str, str, str], ...] = (
    ("And", "Andromeda", "Andromedae"),
    ("Ant", "Antlia", "Antliae"),
    ("Aps", "Apus", "Apodis"),
    ("Aqr", "Aquarius", "Aquarii"),
    ("Aql", "Aquila", "Aquilae"),
    ("Ara", "Ara", "Arae"),
    ("Ari", "Aries", "Arietis"),
    ("Aur", "Auriga", "Aurigae"),
    ("Boo", "Boötes", "Boötis"),
    ("Cae", "Caelum", "Caeli"),
    ("Cam", "Camelopardalis", "Camelopardalis"),
    ("Cnc", "Cancer", "Cancri"),
    ("CVn", "Canes Venatici", "Canum Venaticorum"),
    ("CMa", "Canis Major", "Canis Majoris"),
    ("CMi", "Canis Minor", "Canis Minoris"),
    ("Cap", "Capricornus", "Capricorni"),
    ("Car", "Carina", "Carinae"),
    ("Cas", "Cassiopeia", "Cassiopeiae"),
    ("Cen", "Centaurus", "Centauri"),
    ("Cep", "Cepheus", "Cephei"),
    ("Cet", "Cetus", "Ceti"),
    ("Cha", "Chamaeleon", "Chamaeleontis"),
    ("Cir", "Circinus", "Circini"),
    ("Col", "Columba", "Columbae"),
    ("Com", "Coma Berenices", "Comae Berenices"),
    ("CrA", "Corona Australis", "Coronae Australis"),
    ("CrB", "Corona Borealis", "Coronae Borealis"),
    ("Crv", "Corvus", "Corvi"),
    ("Crt", "Crater", "Crateris"),
    ("Cru", "Crux", "Crucis"),
    ("Cyg", "Cygnus", "Cygni"),
    ("Del", "Delphinus", "Delphini"),
    ("Dor", "Dorado", "Doradus"),
    ("Dra", "Draco", "Draconis"),
    ("Equ", "Equuleus", "Equulei"),
    ("Eri", "Eridanus", "Eridani"),
    ("For", "Fornax", "Fornacis"),
    ("Gem", "Gemini", "Geminorum"),
    ("Gru", "Grus", "Gruis"),
    ("Her", "Hercules", "Herculis"),
    ("Hor", "Horologium", "Horologii"),
    ("Hya", "Hydra", "Hydrae"),
    ("Hyi", "Hydrus", "Hydri"),
    ("Ind", "Indus", "Indi"),
    ("Lac", "Lacerta", "Lacertae"),
    ("Leo", "Leo", "Leonis"),
    ("LMi", "Leo Minor", "Leonis Minoris"),
    ("Lep", "Lepus", "Leporis"),
    ("Lib", "Libra", "Librae"),
    ("Lup", "Lupus", "Lupi"),
    ("Lyn", "Lynx", "Lyncis"),
    ("Lyr", "Lyra", "Lyrae"),
    ("Men", "Mensa", "Mensae"),
    ("Mic", "Microscopium", "Microscopii"),
    ("Mon", "Monoceros", "Monocerotis"),
    ("Mus", "Musca", "Muscae"),
    ("Nor", "Norma", "Normae"),
    ("Oct", "Octans", "Octantis"),
    ("Oph", "Ophiuchus", "Ophiuchi"),
    ("Ori", "Orion", "Orionis"),
    ("Pav", "Pavo", "Pavonis"),
    ("Peg", "Pegasus", "Pegasi"),
    ("Per", "Perseus", "Persei"),
    ("Phe", "Phoenix", "Phoenicis"),
    ("Pic", "Pictor", "Pictoris"),
    ("Psc", "Pisces", "Piscium"),
    ("PsA", "Piscis Austrinus", "Piscis Austrini"),
    ("Pup", "Puppis", "Puppis"),
    ("Pyx", "Pyxis", "Pyxidis"),
    ("Ret", "Reticulum", "Reticuli"),
    ("Sge", "Sagitta", "Sagittae"),
    ("Sgr", "Sagittarius", "Sagittarii"),
    ("Sco", "Scorpius", "Scorpii"),
    ("Scl", "Sculptor", "Sculptoris"),
    ("Sct", "Scutum", "Scuti"),
    ("Ser", "Serpens", "Serpentis"),
    ("Sex", "Sextans", "Sextantis"),
    ("Tau", "Taurus", "Tauri"),
    ("Tel", "Telescopium", "Telescopii"),
    ("Tri", "Triangulum", "Trianguli"),
    ("TrA", "Triangulum Australe", "Trianguli Australis"),
    ("Tuc", "Tucana", "Tucanae"),
    ("UMa", "Ursa Major", "Ursae Majoris"),
    ("UMi", "Ursa Minor", "Ursae Minoris"),
    ("Vel", "Vela", "Velorum"),
    ("Vir", "Virgo", "Virginis"),
    ("Vol", "Volans", "Volantis"),
    ("Vul", "Vulpecula", "Vulpeculae"),
)

# Written by hand, and stored verbatim in sqlite_master, comments and all, so
# `.schema` in the sqlite3 shell explains the table it shows.
SCHEMA = f"""
CREATE TABLE provenance (
  source    TEXT PRIMARY KEY,
  version   TEXT NOT NULL,
  url       TEXT NOT NULL,
  sha256    TEXT NOT NULL CHECK (length(sha256) = 64),
  licence   TEXT NOT NULL,
  notice    TEXT NOT NULL
);

CREATE TABLE constellation (
  code      TEXT PRIMARY KEY CHECK (length(code) = 3),
  name      TEXT NOT NULL UNIQUE,
  genitive  TEXT NOT NULL
);

CREATE TABLE star (
  id             INTEGER PRIMARY KEY,  -- HYG's own id, so a row traces to the source
  hip            INTEGER UNIQUE CHECK (hip > 0),
  proper         TEXT CHECK (proper <> ''),
  ra             REAL NOT NULL CHECK (ra >= 0 AND ra < 24),     -- hours, J2000
  dec            REAL NOT NULL CHECK (dec BETWEEN -90 AND 90),  -- degrees, J2000
  gal_l          REAL NOT NULL CHECK (gal_l >= 0 AND gal_l < 360),
  gal_b          REAL NOT NULL CHECK (gal_b BETWEEN -90 AND 90),
  distance       REAL CHECK (distance > 0 AND distance < {DISTANCE_SENTINEL:.0f}),
  x              REAL,  -- parsecs, equatorial; the Sun is the origin
  y              REAL,
  z              REAL,
  mag            REAL NOT NULL CHECK (mag BETWEEN -2 AND {LIMITING_MAGNITUDE}),
  absmag         REAL CHECK (absmag BETWEEN -12 AND 20),
  bv             REAL CHECK (bv BETWEEN -0.5 AND 6),  -- B-V; NULL when unmeasured
  spectral_type  TEXT CHECK (spectral_type <> ''),
  spectral_class TEXT CHECK (spectral_class IN
                   ('O', 'B', 'A', 'F', 'G', 'K', 'M')),
  constellation  TEXT NOT NULL REFERENCES constellation (code),
  -- Everything HYG derived from a parallax goes NULL with the distance.
  CHECK ((distance IS NULL) = (absmag IS NULL)),
  CHECK ((distance IS NULL) = (x IS NULL)
     AND (distance IS NULL) = (y IS NULL)
     AND (distance IS NULL) = (z IS NULL)),
  CHECK (spectral_class IS NULL OR spectral_type IS NOT NULL)
);

CREATE INDEX star_mag ON star (mag);
CREATE INDEX star_distance ON star (distance);
CREATE INDEX star_constellation_mag ON star (constellation, mag);
CREATE INDEX star_x ON star (x);
"""

# Each index and a query from a later phase that it exists for. The build
# fails if the planner stops choosing the index for its query.
INDEX_PROOFS: tuple[tuple[str, str], ...] = (
    ("star_mag", "SELECT id, ra, dec, mag, bv FROM star ORDER BY mag DESC"),
    ("star_distance", "SELECT id FROM star WHERE distance BETWEEN 0 AND 50"),
    (
        "star_constellation_mag",
        "SELECT id, mag FROM star WHERE constellation = 'Ori' ORDER BY mag",
    ),
    (
        "star_x",
        "SELECT a.id, b.id FROM star AS a JOIN star AS b"
        " ON b.x BETWEEN a.x - 3 AND a.x + 3"
        " AND b.y BETWEEN a.y - 3 AND a.y + 3"
        " AND b.z BETWEEN a.z - 3 AND a.z + 3"
        " WHERE a.distance <= 20",
    ),
)


@dataclass(frozen=True)
class Star:
    id: int
    hip: int | None
    proper: str | None
    ra: float
    dec: float
    gal_l: float
    gal_b: float
    distance: float | None
    x: float | None
    y: float | None
    z: float | None
    mag: float
    absmag: float | None
    bv: float | None
    spectral_type: str | None
    spectral_class: str | None
    constellation: str


def galactic(ra_hours: float, dec_deg: float) -> tuple[float, float]:
    """Galactic longitude and latitude, in degrees, of a J2000 RA/Dec."""
    ra = math.radians(ra_hours * 15)
    dec = math.radians(dec_deg)
    v = (math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec))
    gx, gy, gz = (
        sum(m * c for m, c in zip(row, v, strict=True)) for row in ICRS_TO_GALACTIC
    )
    lon = round(math.degrees(math.atan2(gy, gx)) % 360, GALACTIC_DECIMALS) % 360
    lat = round(math.degrees(math.asin(max(-1.0, min(1.0, gz)))), GALACTIC_DECIMALS)
    return lon, lat


def spectral_class(spectral_type: str | None) -> str | None:
    """The Morgan-Keenan letter of a spectral type, or None if it has none."""
    if not spectral_type:
        return None
    for prefix in ("sd", "d"):
        rest = spectral_type[len(prefix) :]
        if spectral_type.startswith(prefix) and rest[:1] in tuple(MK_CLASSES):
            spectral_type = rest
            break
    letter = spectral_type[:1]
    return letter if letter in tuple(MK_CLASSES) else None


def _optional_float(text: str) -> float | None:
    return float(text) if text.strip() else None


def _optional_text(text: str) -> str | None:
    return text.strip() or None


def parse(rows: Iterable[dict[str, str]]) -> Iterator[Star]:
    """The HYG rows on the plate, as stars, with the changes the header lists."""
    for row in rows:
        if row["id"] == "0":  # Sol
            continue
        mag = float(row["mag"])
        if mag > LIMITING_MAGNITUDE:
            continue
        ra, dec = float(row["ra"]), float(row["dec"])
        lon, lat = galactic(ra, dec)
        parallax_good = float(row["dist"]) < DISTANCE_SENTINEL
        spect = _optional_text(row["spect"])
        yield Star(
            id=int(row["id"]),
            hip=int(row["hip"]) if row["hip"] else None,
            proper=_optional_text(row["proper"]),
            ra=ra,
            dec=dec,
            gal_l=lon,
            gal_b=lat,
            distance=float(row["dist"]) if parallax_good else None,
            x=float(row["x"]) if parallax_good else None,
            y=float(row["y"]) if parallax_good else None,
            z=float(row["z"]) if parallax_good else None,
            mag=mag,
            absmag=float(row["absmag"]) if parallax_good else None,
            bv=_optional_float(row["ci"]),
            spectral_type=spect,
            spectral_class=spectral_class(spect),
            constellation=row["con"],
        )


def build(csv_path: Path, out: Path) -> None:
    """Write the catalogue from the HYG CSV at `csv_path` to `out`."""
    with csv_path.open(encoding="utf-8", newline="") as handle:
        stars = sorted(parse(csv.DictReader(handle)), key=lambda s: s.id)

    known = {code for code, _, _ in CONSTELLATIONS}
    unknown = {s.constellation for s in stars} - known
    if len(known) != 88 or unknown:
        raise SystemExit(
            f"Constellation table is wrong: {len(known)} codes, unknown {unknown}"
        )

    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    db = sqlite3.connect(partial)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        with db:
            db.execute(
                "INSERT INTO provenance VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "HYG",
                    HYG_VERSION,
                    HYG_URL,
                    HYG_SHA256,
                    HYG_LICENCE,
                    "Derived from the HYG database by David Nash (astronexus.com), "
                    "CC BY-SA 4.0. This database is a derivative and is licensed "
                    "CC BY-SA 4.0 in turn: https://creativecommons.org/licenses/by-sa/4.0/",
                ),
            )
            db.executemany("INSERT INTO constellation VALUES (?, ?, ?)", CONSTELLATIONS)
            db.executemany(
                f"INSERT INTO star VALUES ({', '.join('?' * 17)})",
                (astuple(s) for s in stars),
            )
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise SystemExit("A star names a constellation that is not in the table.")
        prove_indexes(db)
        db.execute("VACUUM")
    finally:
        db.close()
    os.replace(partial, out)


def query_plan(db: sqlite3.Connection, sql: str) -> str:
    """EXPLAIN QUERY PLAN as the sqlite3 shell prints it."""
    rows = db.execute(f"EXPLAIN QUERY PLAN {sql}").fetchall()
    depth: dict[int, int] = {0: 0}
    lines = []
    for i, (node, parent, _, detail) in enumerate(rows):
        depth[node] = depth.get(parent, 0) + 1
        indent = "|  " * (depth[node] - 1)
        last = all(r[1] != parent for r in rows[i + 1 :])
        lines.append(f"{indent}{'`--' if last else '|--'}{detail}")
    return "\n".join(lines)


def prove_indexes(db: sqlite3.Connection) -> None:
    """Fail unless the planner uses every index for the query that chose it."""
    for index, sql in INDEX_PROOFS:
        plan = query_plan(db, sql)
        if f"INDEX {index}" not in plan:
            raise SystemExit(f"{index} is not used by its query:\n  {sql}\n{plan}")


def digest(path: Path) -> str:
    """A digest of what the database says: its schema, then every row in key order."""
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        h = hashlib.sha256()
        for (sql,) in db.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type, name"
        ):
            h.update(f"{sql}\n".encode())
        for table, key in (
            ("provenance", "source"),
            ("constellation", "code"),
            ("star", "id"),
        ):
            for row in db.execute(f"SELECT * FROM {table} ORDER BY {key}"):
                h.update(("\t".join(repr(v) for v in row) + "\n").encode())
        return h.hexdigest()
    finally:
        db.close()


def fetch() -> Path:
    """The pinned CSV, downloaded once and refused if its digest is not the pin's."""
    target = CACHE / HYG_FILE
    if target.exists() and _sha256(target) == HYG_SHA256:
        return target
    CACHE.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".partial")
    print(f"Fetching HYG {HYG_VERSION} ({HYG_COMMIT[:7]}) ...", file=sys.stderr)
    request = urllib.request.Request(HYG_URL, headers={"User-Agent": "firmament-build"})
    with (
        urllib.request.urlopen(request, timeout=120) as response,
        partial.open("wb") as out,
    ):
        while chunk := response.read(1 << 20):
            out.write(chunk)
    actual = _sha256(partial)
    if actual != HYG_SHA256:
        partial.unlink()
        raise SystemExit(
            f"{HYG_URL}\nhas SHA-256 {actual}, not the pinned {HYG_SHA256}."
        )
    os.replace(partial, target)
    return target


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if the committed catalogue differs from a fresh build",
    )
    args = parser.parse_args()
    source = fetch()

    if not args.check:
        build(source, OUTPUT)
        size = OUTPUT.stat().st_size
        print(f"Wrote {OUTPUT.relative_to(REPO_ROOT)} ({size / 1024:.0f} KB).")
        print(f"Row digest {digest(OUTPUT)}")
        return 0

    if not OUTPUT.exists():
        print(f"{OUTPUT.relative_to(REPO_ROOT)} is missing.", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as scratch:
        fresh = Path(scratch) / "firmament.sqlite"
        build(source, fresh)
        expected, committed = digest(fresh), digest(OUTPUT)
    if expected != committed:
        print(
            f"{OUTPUT.relative_to(REPO_ROOT)} is not what the pinned HYG CSV builds.\n"
            f"  committed {committed}\n  expected  {expected}\n"
            "Run `npm run build:firmament-catalogue` and commit the result, "
            "or undo the hand edit.",
            file=sys.stderr,
        )
        return 1
    print(f"Catalogue is current ({committed[:12]}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
