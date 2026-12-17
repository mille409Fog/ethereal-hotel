"""Hold the committed star catalogue to the claims its build script makes.

``backend/data/firmament.sqlite`` is written by
``scripts/build-firmament-catalogue.py`` and by nothing else; that script's
header is the reasoning. These tests read the committed file read-only and need
no network: ``npm run check:firmament-catalogue`` is what rebuilds from the
pinned CSV. What is here is what a rebuild cannot show on its own — that the
sentinel is gone, that the schema refuses what it says it refuses, and that the
check's digest notices a hand edit.
"""

import importlib.util
import shutil
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_CATALOGUE = _REPO_ROOT / "backend" / "data" / "firmament.sqlite"
_SCRIPT = _REPO_ROOT / "scripts" / "build-firmament-catalogue.py"


def _load_build_script() -> ModuleType:
    # The script's name has hyphens, as the repo's other build scripts do, so
    # it cannot be imported by name. Registered before it runs because its
    # dataclass looks its own module up in sys.modules.
    spec = importlib.util.spec_from_file_location("build_firmament_catalogue", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


build = _load_build_script()


@pytest.fixture
def catalogue() -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(f"{_CATALOGUE.as_uri()}?mode=ro", uri=True)
    yield db
    db.close()


def test_no_distance_reaches_the_sentinel(catalogue: sqlite3.Connection) -> None:
    """HYG's 100000 pc means "no parallax"; as a number it would own AVG(distance)."""
    (over,) = catalogue.execute(
        "SELECT COUNT(*) FROM star WHERE distance >= ?", (build.DISTANCE_SENTINEL,)
    ).fetchone()
    (missing,) = catalogue.execute(
        "SELECT COUNT(*) FROM star WHERE distance IS NULL"
    ).fetchone()
    (faked,) = catalogue.execute(
        "SELECT COUNT(*) FROM star WHERE distance IS NULL AND absmag IS NOT NULL"
    ).fetchone()

    assert build.DISTANCE_SENTINEL == 100_000
    assert over == 0
    assert missing > 0, "the sentinel rows should be NULL, not dropped"
    assert faked == 0, "absmag is derived from the distance, so it goes with it"


def test_the_cut_and_the_sun(catalogue: sqlite3.Connection) -> None:
    (faintest, count) = catalogue.execute(
        "SELECT MAX(mag), COUNT(*) FROM star"
    ).fetchone()
    assert faintest <= build.LIMITING_MAGNITUDE
    assert count == 8920, "FIRMAMENT.md quotes this count for the 6.5 cut"
    assert catalogue.execute("SELECT 1 FROM star WHERE id = 0").fetchone() is None


def test_every_star_is_in_a_constellation_the_table_names(
    catalogue: sqlite3.Connection,
) -> None:
    (constellations,) = catalogue.execute(
        "SELECT COUNT(*) FROM constellation"
    ).fetchone()
    assert constellations == 88
    assert catalogue.execute("PRAGMA foreign_key_check").fetchall() == []


def test_the_schema_refuses_a_star_past_the_cut(tmp_path: Path) -> None:
    copy = tmp_path / "firmament.sqlite"
    shutil.copyfile(_CATALOGUE, copy)
    db = sqlite3.connect(copy)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute("UPDATE star SET mag = 7 WHERE id = (SELECT MIN(id) FROM star)")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute(
                "UPDATE star SET distance = ? WHERE id = (SELECT MIN(id) FROM star)",
                (build.DISTANCE_SENTINEL,),
            )
    finally:
        db.close()


def test_the_digest_notices_one_magnitude_edited_by_hand(tmp_path: Path) -> None:
    copy = tmp_path / "firmament.sqlite"
    shutil.copyfile(_CATALOGUE, copy)
    before = build.digest(copy)

    db = sqlite3.connect(copy)
    db.execute("UPDATE star SET mag = mag + 0.01 WHERE proper = 'Betelgeuse'")
    db.commit()
    db.close()

    assert build.digest(copy) != before


@pytest.mark.parametrize(
    ("ra_hours", "dec", "expected_b"),
    [
        (192.85948 / 15, 27.12825, 90.0),  # north galactic pole
        (12.85948 / 15, -27.12825, -90.0),  # south galactic pole
    ],
)
def test_galactic_latitude_at_the_poles(
    ra_hours: float, dec: float, expected_b: float
) -> None:
    _, b = build.galactic(ra_hours, dec)
    assert b == pytest.approx(expected_b, abs=1e-4)


def test_galactic_centre_is_the_origin() -> None:
    lon, b = build.galactic(266.40499 / 15, -28.93617)
    assert min(lon, 360 - lon) == pytest.approx(0, abs=1e-3)
    assert b == pytest.approx(0, abs=1e-3)


@pytest.mark.parametrize(
    ("spectral_type", "expected"),
    [
        ("G2V", "G"),
        ("M1-2Ia-Iab", "M"),
        ("sdG0", "G"),
        ("dK6", "K"),
        ("DA2", None),  # white dwarf: off the MK sequence
        ("C5II", None),  # carbon star
        ("WN5 (SB1)", None),  # Wolf-Rayet
        ("pec", None),
        (None, None),
    ],
)
def test_spectral_class_is_a_morgan_keenan_letter(
    spectral_type: str | None, expected: str | None
) -> None:
    assert build.spectral_class(spectral_type) == expected
