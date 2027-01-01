"""The read-only engine for ``/firmament``'s star catalogue, and its one table.

``backend/data/firmament.sqlite`` is a second database beside the hotel's and
the opposite of it: built once by ``scripts/build-firmament-catalogue.py`` from
a pinned source, committed, and never written at run time. FIRMAMENT.md
§Decisions has why. So it shares nothing with ``db.database``: not the engine,
not ``Base``, not a migration, and not ``DATABASE_URL``, which exists to point
the *hotel* somewhere else.

Two things here look like they could be simpler and should not be:

- **The file is opened through ``creator``, not a URL string.** The read-only
  open is a SQLite URI (``file:…?mode=ro``), and a path on this box has a space
  in it. ``Path.as_uri()`` percent-encodes the path correctly on Windows and
  Linux, which a hand-built ``sqlite:///file:…`` URL does not, and it is the
  same call the build script's ``digest()`` already makes.
- **The table is a Core ``Table``, not an ORM model.** The point of the piece
  is to write the SQL; SQLAlchemy Core composes it, and nothing maps a star to
  a Python object it doesn't need to be. Only the columns a query reads are
  declared. The schema itself, ``CHECK``\\ s and all, lives in the build script.
"""

import sqlite3
from pathlib import Path

from sqlalchemy import Column, Float, Integer, MetaData, Table, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool

CATALOGUE_PATH = Path(__file__).resolve().parent.parent / "data" / "firmament.sqlite"
"""The ``.sqlite`` extension is load-bearing: ``vercel.json`` drops ``**/*.db``."""


def _connect() -> sqlite3.Connection:
    # `mode=ro` makes a write fail rather than create a journal next to a file
    # the deployment cannot write to. `check_same_thread` is off because
    # FastAPI runs sync handlers on a thread pool and the pool below hands the
    # one connection to whichever thread asks; read-only, it has no state to race.
    return sqlite3.connect(
        f"{CATALOGUE_PATH.as_uri()}?mode=ro", uri=True, check_same_thread=False
    )


# One connection for the process. The file never changes, so there is nothing a
# second connection could see that the first cannot, and on a serverless
# instance a pool would only be opening the same file again.
engine: Engine = create_engine(
    "sqlite://", creator=_connect, poolclass=StaticPool, future=True
)

metadata = MetaData()

star = Table(
    "star",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("gal_l", Float, nullable=False),
    Column("gal_b", Float, nullable=False),
    Column("mag", Float, nullable=False),
    Column("bv", Float),
)
