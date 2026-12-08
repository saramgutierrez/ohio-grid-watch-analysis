"""Access to the provenance codebook in ``conf/data_sources.yml``.

Ingest scripts get source URLs and metadata from here instead of
hardcoding them, so a changed URL only gets updated in one place.
"""

import re

import yaml

from ogw.settings import CONF

REQUIRED = {"name", "date_retrieved", "vintage"}

# XX runs catch vXXXX and 2026-09-XX but not words like 'exxon' or %XX
# url escapes. no \b around ??? since ? isn't a word char
PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z%])v?X{2,}(?![A-Za-z])|\b(?:TODO|TBD|CHANGEME)\b|\?{3,}",
    re.IGNORECASE,
)


def _check_placeholders(key: str, field: str, value) -> None:
    """Recursively reject unfinished placeholder values.

    Parameters
    ----------
    key : str
        Source key in the codebook, used in the error message.
    field : str
        Dotted path to the field being checked, e.g. ``notes`` or
        ``known_limitations[0]``.
    value : str, list or dict
        Field value. Lists and dicts are walked recursively; other types
        are ignored.

    Raises
    ------
    ValueError
        If any string matches :data:`PLACEHOLDER_RE`.
    """
    if isinstance(value, str):
        if PLACEHOLDER_RE.search(value):
            raise ValueError(f"source '{key}' field '{field}' still has a placeholder: {value!r}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _check_placeholders(key, f"{field}[{i}]", item)
    elif isinstance(value, dict):
        for sub, item in value.items():
            _check_placeholders(key, f"{field}.{sub}", item)


def load_sources() -> dict:
    """Read and validate the codebook.

    Returns
    -------
    dict
        Mapping of source key to its metadata entry. Empty if the file
        contains only comments.

    Raises
    ------
    ValueError
        If an entry is not a mapping, lacks a field in :data:`REQUIRED`,
        or still contains a placeholder.

    Notes
    -----
    Not cached, since the file gets edited a lot and a stale copy would
    disagree with what's on disk.
    """
    path = CONF / "data_sources.yml"
    with path.open() as fh:
        # a file with only comments parses to None
        sources = yaml.safe_load(fh) or {}

    for key, entry in sources.items():
        if not isinstance(entry, dict):
            raise ValueError(f"source '{key}' is not a mapping; check indentation")

        missing = REQUIRED - entry.keys()
        if missing:
            raise ValueError(f"source '{key}' missing required fields: {sorted(missing)}")

        for field, value in entry.items():
            _check_placeholders(key, field, value)

    return sources


def source(key: str) -> dict:
    """Fetch a single codebook entry.

    Parameters
    ----------
    key : str
        Source key, e.g. ``"eia860"``.

    Returns
    -------
    dict
        The validated metadata entry for ``key``.

    Raises
    ------
    KeyError
        If ``key`` is absent; the message lists the available keys.
    """
    sources = load_sources()
    if key not in sources:
        raise KeyError(f"no source '{key}'. Available: {sorted(sources)}")
    return sources[key]
