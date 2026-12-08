"""Project configuration, loaded once and imported everywhere.

Nothing here holds a literal secret. Values come from the environment,
which direnv populates from ``.env``, which git ignores.

Two levels of strictness live in this module on purpose:

- API keys go through :func:`_require` and fail loudly. They are
  per-person and unguessable, so a missing one should fail right away.
- Database settings fall back to defaults. They are not secrets; they
  match ``docker-compose.yml`` and are the same for anyone who clones
  the repository.
"""

import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv


def _find_repo_root(start: Path) -> Path:
    """Locate the repository root by searching upward for ``pyproject.toml``.

    Parameters
    ----------
    start : Path
        Path to begin the search from, usually this file.

    Returns
    -------
    Path
        The first directory, from ``start`` upward, that contains
        ``pyproject.toml``.

    Raises
    ------
    RuntimeError
        If no ancestor of ``start`` contains ``pyproject.toml``.

    Notes
    -----
    Keeps working if this file moves. A fixed ``parents[2]`` would not.
    """
    for candidate in (start, *start.parents):
        if (candidate / "pyproject.toml").exists():
            return candidate
    raise RuntimeError(f"no pyproject.toml found above {start}")


ROOT = _find_repo_root(Path(__file__).resolve())

# exact path, so it doesn't depend on where a script is run from.
# no-op if direnv already loaded it
load_dotenv(ROOT / ".env")

DATA = ROOT / "data"
RAW = DATA / "raw"
INTERIM = DATA / "interim"
PROCESSED = DATA / "processed"
EXTERNAL = DATA / "external"
CONF = ROOT / "conf"

# Study area: Ohio plus its PJM neighbours.
STATES = ("OH", "PA", "WV", "KY", "IN", "MI")

# Two-digit state FIPS codes, keyed by postal abbreviation.
STATE_FIPS = {
    "OH": "39",
    "PA": "42",
    "WV": "54",
    "KY": "21",
    "IN": "18",
    "MI": "26",
}

# Geographic coordinates for storage and exchange.
CRS_WGS84 = "EPSG:4326"

# CONUS Albers Equal Area (NAD83), for area and distance calculations.
CRS_ALBERS = "EPSG:5070"

# Bounding box covering all six states, in Overpass order:
# (south, west, north, east), decimal degrees.
OVERPASS_BBOX = (36.49, -89.58, 48.31, -74.68)


def _require(name: str) -> str:
    """Fetch an environment variable, failing loudly if it is absent.

    Parameters
    ----------
    name : str
        Name of the environment variable.

    Returns
    -------
    str
        The variable's value.

    Raises
    ------
    RuntimeError
        If the variable is unset or empty.

    Notes
    -----
    Fails here instead of as a 403 from the API later.
    """
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is not set. Add it to .env and run 'direnv allow'.")
    return value


# keys are read in functions, not at import, so importing this module
# works even if a key isn't set yet (e.g. PJM still pending)
def eia_key() -> str:
    """Return the EIA API key.

    Returns
    -------
    str
        Value of ``EIA_API_KEY``.
    """
    return _require("EIA_API_KEY")


def census_key() -> str:
    """Return the Census API key.

    Returns
    -------
    str
        Value of ``CENSUS_API_KEY``.
    """
    return _require("CENSUS_API_KEY")


def epa_key() -> str:
    """Return the EPA CAMPD API key.

    Returns
    -------
    str
        Value of ``EPA_CAMPD_API_KEY``.
    """
    return _require("EPA_CAMPD_API_KEY")


def pjm_key() -> str:
    """Return the PJM Data Miner API key.

    Returns
    -------
    str
        Value of ``PJM_API_KEY``.
    """
    return _require("PJM_API_KEY")


def pg_url() -> str:
    """Build the SQLAlchemy connection string for the local PostGIS container.

    Returns
    -------
    str
        A ``postgresql+psycopg://`` URL built from the ``PG*`` environment
        variables, with defaults matching ``docker-compose.yml``.

    Notes
    -----
    User and password go through ``quote_plus`` so an ``@`` in the
    password isn't read as the host separator. Host, port and database
    are left as is.

    ``+psycopg`` pins psycopg3. Plain ``postgresql://`` makes SQLAlchemy
    look for psycopg2, which isn't installed.
    """
    user = quote_plus(os.environ.get("PGUSER", "ogw"))
    password = quote_plus(os.environ.get("PGPASSWORD", "ogw_local_dev"))
    host = os.environ.get("PGHOST", "localhost")
    port = os.environ.get("PGPORT", "5433")
    database = os.environ.get("PGDATABASE", "ogw")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{database}"
