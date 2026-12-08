"""File integrity and Git provenance shared by source snapshots."""

import hashlib
import subprocess
from pathlib import Path

from ogw.settings import ROOT


def sha256(path: Path) -> str:
    """Return the SHA-256 hex digest of a file.

    Parameters
    ----------
    path : Path
        File to hash.

    Returns
    -------
    str
        Hex digest.
    """
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checksums(out: Path, pattern: str = "*.json") -> dict[str, str]:
    """Checksum matching files in a snapshot except the manifest.

    Parameters
    ----------
    out : pathlib.Path
        Snapshot folder.
    pattern : str
        Glob pattern for material files to include.

    Returns
    -------
    dict of str to str
        Path relative to ``out`` -> sha256.
    """
    # manifest can't checksum itself, it changes when the checksum is written
    return {
        str(p.relative_to(out)): sha256(p)
        for p in sorted(out.rglob(pattern))
        if p.is_file() and p.name != "manifest.json" and p.suffix != ".part"
    }


def git_commit() -> str | None:
    """Return the current git commit, or None if unavailable.

    Returns
    -------
    str or None
        Short commit hash, with ``-dirty`` if there are uncommitted changes.
    """
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
        ).strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True)
        return f"{sha}-dirty" if dirty.strip() else sha
    except (OSError, subprocess.CalledProcessError):
        return None
