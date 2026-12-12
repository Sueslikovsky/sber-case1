"""Offline checks for a read-only model directory and a separate writable cache."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest

import voice


FILES = ("am/final.mdl", "graph/Gr.fst", "graph/HCLr.fst", "conf/mfcc.conf", "conf/model.conf")


@pytest.fixture
def paths(monkeypatch, tmp_path):
    mount = tmp_path / "voice-models"
    cache = tmp_path / ".runtime" / "voice-cache"
    model = mount / voice.NAME
    mount.mkdir()
    archive = mount / (voice.NAME + ".zip")
    with ZipFile(archive, "w") as z:
        for name in FILES:
            z.writestr(voice.NAME + "/" + name, b"fixture")
    monkeypatch.setattr(voice, "ROOT", mount)
    monkeypatch.setattr(voice, "ARCHIVE", archive)
    monkeypatch.setattr(voice, "MODEL", model)
    monkeypatch.setattr(voice, "CHECKSUM", sha256(archive.read_bytes()).hexdigest())
    monkeypatch.setenv("PULSE_VOICE_CACHE", str(cache))
    monkeypatch.setattr(voice, "urlopen", lambda *a, **k: pytest.fail("No download expected"))
    return mount, cache


def deny_writes(monkeypatch, mount):
    # Windows accepts mkdir on writable directories even after chmod(0555).
    # Fail any attempt at staging files on the model mount on all platforms.
    original = Path.mkdir

    def guarded(self, *args, **kwargs):
        if self.is_relative_to(mount):
            raise PermissionError(str(self))
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, "mkdir", guarded)


def test_archive_unpacks_off_mount_and_cache_can_be_reused(paths, monkeypatch):
    mount, cache = paths
    deny_writes(monkeypatch, mount)
    expected = cache / voice.NAME
    assert voice.prepare() == expected
    assert all((expected / f).is_file() for f in FILES)
    assert list(mount.iterdir()) == [voice.ARCHIVE]
    assert list(cache.iterdir()) == [expected]
    monkeypatch.setattr(voice, "ARCHIVE", mount / "absent.zip")
    assert voice.prepare() == expected


def test_preextracted_model_does_not_need_writable_storage(paths, monkeypatch):
    mount, cache = paths
    with ZipFile(voice.ARCHIVE) as z:
        z.extractall(mount)
    deny_writes(monkeypatch, mount.parent)
    assert voice.prepare() == voice.MODEL
    assert not cache.exists()


def test_no_env_keeps_original_location(paths, monkeypatch):
    _, cache = paths
    monkeypatch.delenv("PULSE_VOICE_CACHE")
    assert voice.prepare() == voice.MODEL
    assert not cache.exists()


def test_incomplete_mount_falls_back_to_archive(paths, monkeypatch):
    mount, cache = paths
    with ZipFile(voice.ARCHIVE) as z:
        z.extract(voice.NAME + "/am/final.mdl", mount)
    deny_writes(monkeypatch, mount)
    assert voice.prepare() == cache / voice.NAME


def test_invalid_checksum_rejected_before_publication(paths, monkeypatch):
    mount, cache = paths
    deny_writes(monkeypatch, mount)
    monkeypatch.setattr(voice, "CHECKSUM", "0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        voice.prepare()
    assert not (cache / voice.NAME).exists()


def test_offline_missing_model_never_tries_download(paths, monkeypatch):
    mount, cache = paths
    monkeypatch.setattr(voice, "ARCHIVE", mount / "absent.zip")
    with pytest.raises(FileNotFoundError):
        voice.prepare()
    assert not cache.exists()


def test_unwritable_cache_is_not_redirected_to_mount(paths, monkeypatch):
    mount, _ = paths
    deny_writes(monkeypatch, mount.parent)
    with pytest.raises(PermissionError):
        voice.prepare()
    assert list(mount.iterdir()) == [voice.ARCHIVE]
