import asyncio
from contextlib import closing
import hashlib
from types import SimpleNamespace

import pytest

from core import models
from core.db import repo
from core.ingest import importer
from core.search import SearchSetupError


def test_verified_requires_exact_size_and_digest(tmp_path):
    path = tmp_path / "model.bin"
    path.write_bytes(b"abc")
    digest = hashlib.sha256(b"abc").hexdigest()
    assert models.verified(path, (3, digest))
    assert not models.verified(path, (4, digest))
    assert not models.verified(path, (3, "0" * 64))
    assert not models.verified(tmp_path / "missing", (3, digest))


class Response:
    def __init__(self, status, body, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self.body = body

    def raise_for_status(self):
        pass

    async def aiter_bytes(self, size):
        yield self.body


class Client:
    def __init__(self, response, seen):
        self.response = response
        self.seen = seen

    def stream(self, method, url, headers):
        self.seen.append(headers)
        response = self.response

        class Context:
            async def __aenter__(self):
                return response

            async def __aexit__(self, *args):
                return False

        return Context()


def test_fetch_resumes_partial_download_and_verifies(tmp_path):
    spec = (3, hashlib.sha256(b"abc").hexdigest())
    target = tmp_path / "file.bin"
    target.with_name("file.bin.part").write_bytes(b"a")
    seen, progress = [], []
    response = Response(206, b"bc", {"content-range": "bytes 1-2/3"})
    asyncio.run(models._fetch(Client(response, seen), "https://example/model", target, spec,
                              lambda *args: progress.append(args)))
    assert target.read_bytes() == b"abc" and not target.with_name("file.bin.part").exists()
    assert seen == [{"Range": "bytes=1-"}]
    assert progress[-1] == (3, 3)


def test_fetch_rejects_bad_download_and_removes_part(tmp_path):
    spec = (3, hashlib.sha256(b"abc").hexdigest())
    target = tmp_path / "file.bin"
    with pytest.raises(SearchSetupError, match="invalid"):
        asyncio.run(models._fetch(Client(Response(200, b"xyz"), []), "https://example/model",
                                  target, spec, lambda *args: None))
    assert not target.exists() and not target.with_name("file.bin.part").exists()


def test_prepare_models_rebuilds_outdated_course_indexes(tmp_path, monkeypatch):
    database = tmp_path / "test.db"
    with closing(repo.connect(database)) as db:
        course_id = repo.create_course(db, "Python")
    calls = []
    monkeypatch.setattr(models, "install", lambda stage: calls.append("install"))
    monkeypatch.setattr(importer.embed, "model_digest", lambda settings: "new")
    monkeypatch.setattr(importer.pipeline, "index_status",
                        lambda db, cid, digest: {"calibration": "Rebuild needed"})
    monkeypatch.setattr(importer, "_prepare_search",
                        lambda db, cid, stage, force: calls.append((cid, force)))
    importer.prepare_models(database, lambda event: calls.append(event))
    assert calls[0] == "install" and calls[-1] == (course_id, True)


def test_model_status_reports_partial_downloads(tmp_path, monkeypatch):
    root = tmp_path / "models"
    folder = root / "fake"
    folder.mkdir(parents=True)
    spec = (4, hashlib.sha256(b"done").hexdigest())
    (folder / "model.bin").write_bytes(b"done")
    (folder / "other.bin.part").write_bytes(b"pa")
    files = {"model.bin": spec, "other.bin": (4, "x" * 64)}
    monkeypatch.setattr(models, "_groups", lambda root: [("Fake", "repo", "rev", files, folder)])
    info = models.model_status(root)
    assert info["components"] == [
        {"name": "Fake", "ready": False, "downloaded_bytes": 6, "total_bytes": 8}]
    assert info["partial_files"] == [{"name": "Fake/other.bin.part", "bytes": 2}]
    assert (info["downloaded_bytes"], info["total_bytes"]) == (6, 8)


def test_install_checks_free_space_before_downloading(tmp_path, monkeypatch):
    folder = tmp_path / "fake"
    files = {"model.bin": (10, "x" * 64)}
    monkeypatch.setattr(models, "_groups", lambda root: [("Fake", "repo", "rev", files, folder)])
    monkeypatch.setattr(models.shutil, "disk_usage", lambda path: SimpleNamespace(free=3))
    monkeypatch.setattr(models.anyio, "run", lambda *args: pytest.fail("download started"))
    with pytest.raises(SearchSetupError, match="Not enough disk space"):
        models.install(lambda event: None, root=tmp_path / "models")
