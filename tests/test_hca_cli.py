"""The download command exits non-zero when a snapshot isn't complete."""

import json
import sys

import pytest

from ogw.ingest import hca


def _fake_save(status):
    def save_full(layer_url, source_id, out_root, resume=None):
        out = out_root / "2026-01-01T000000Z"
        out.mkdir(parents=True)
        (out / "manifest.json").write_text(json.dumps({"status": status}))
        return out

    return save_full


@pytest.fixture
def cli(monkeypatch, tmp_path):
    """Run main() offline against a temp raw folder."""
    monkeypatch.setattr(hca, "RAW", tmp_path)
    monkeypatch.setattr(hca, "check_layer_name", lambda url, name: None)
    monkeypatch.setattr(sys, "argv", ["hca", "--utility", "aes", "--layer", "0"])
    return monkeypatch


def test_incomplete_exits_1(cli):
    """Incomplete snapshot -> exit code 1."""
    cli.setattr(hca, "save_full", _fake_save("incomplete"))
    with pytest.raises(SystemExit) as e:
        hca.main()
    assert e.value.code == 1


def test_complete_exits_0(cli):
    """Complete snapshot -> returns normally."""
    cli.setattr(hca, "save_full", _fake_save("complete"))
    hca.main()


def test_resume_wrong_folder_refused(cli, tmp_path):
    """--resume pointing at another layer's folder -> error before any download."""
    other = tmp_path / "hca" / "aes" / "layer1" / "2026-01-01T000000Z"
    other.mkdir(parents=True)
    cli.setattr(sys, "argv", ["hca", "--utility", "aes", "--layer", "0", "--resume", str(other)])
    cli.setattr(hca, "save_full", _fake_save("complete"))
    with pytest.raises(SystemExit) as e:
        hca.main()
    assert e.value.code == 2
