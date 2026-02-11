"""Tests for FilesystemBlobStorage — round-trip read/write, directory structure."""

from __future__ import annotations

import os

import pytest

from src.common.storage import FilesystemBlobStorage, create_blob_storage


class TestFilesystemBlobStorage:
    """FilesystemBlobStorage core operations."""

    def test_write_and_read_round_trip(self, tmp_path):
        store = FilesystemBlobStorage(base_dir=str(tmp_path / "blobs"))
        content = b"This is a raw transcript segment."
        uri = store.write("restricted/meeting-1/seg-1.txt", content)

        assert uri.startswith("file://")
        assert store.read("restricted/meeting-1/seg-1.txt") == content

    def test_exists_true_after_write(self, tmp_path):
        store = FilesystemBlobStorage(base_dir=str(tmp_path / "blobs"))
        assert not store.exists("restricted/test.txt")
        store.write("restricted/test.txt", b"data")
        assert store.exists("restricted/test.txt")

    def test_exists_false_for_missing(self, tmp_path):
        store = FilesystemBlobStorage(base_dir=str(tmp_path / "blobs"))
        assert not store.exists("restricted/nonexistent.txt")

    def test_read_missing_raises_file_not_found(self, tmp_path):
        store = FilesystemBlobStorage(base_dir=str(tmp_path / "blobs"))
        with pytest.raises(FileNotFoundError):
            store.read("restricted/missing.txt")

    def test_creates_restricted_and_analysis_dirs(self, tmp_path):
        base = tmp_path / "blobs"
        FilesystemBlobStorage(base_dir=str(base))
        assert (base / "restricted").is_dir()
        assert (base / "analysis").is_dir()

    def test_nested_path_creation(self, tmp_path):
        store = FilesystemBlobStorage(base_dir=str(tmp_path / "blobs"))
        store.write("restricted/meeting-42/seg-99/deep.txt", b"deep content")
        assert store.read("restricted/meeting-42/seg-99/deep.txt") == b"deep content"

    def test_write_returns_uri_with_full_path(self, tmp_path):
        store = FilesystemBlobStorage(base_dir=str(tmp_path / "blobs"))
        uri = store.write("analysis/m1/seg.txt", b"redacted")
        # URI should contain the full resolved path
        assert "analysis" in uri
        assert "seg.txt" in uri

    def test_overwrite_existing_content(self, tmp_path):
        store = FilesystemBlobStorage(base_dir=str(tmp_path / "blobs"))
        store.write("restricted/file.txt", b"version 1")
        store.write("restricted/file.txt", b"version 2")
        assert store.read("restricted/file.txt") == b"version 2"

    def test_restricted_and_analysis_separation(self, tmp_path):
        """Restricted and analysis writes go to separate directories."""
        store = FilesystemBlobStorage(base_dir=str(tmp_path / "blobs"))
        store.write("restricted/m1/raw.txt", b"raw with PII")
        store.write("analysis/m1/redacted.txt", b"redacted safe")

        assert store.read("restricted/m1/raw.txt") == b"raw with PII"
        assert store.read("analysis/m1/redacted.txt") == b"redacted safe"

        # They should be different files
        assert not store.exists("restricted/m1/redacted.txt")
        assert not store.exists("analysis/m1/raw.txt")


class TestCreateBlobStorage:
    """Factory function for blob storage backends."""

    def test_default_creates_filesystem(self, tmp_path, monkeypatch):
        monkeypatch.setenv("BLOB_STORAGE_BACKEND", "filesystem")
        monkeypatch.setenv("BLOB_STORAGE_DIR", str(tmp_path / "blobs"))
        storage = create_blob_storage()
        assert isinstance(storage, FilesystemBlobStorage)

    def test_filesystem_explicit(self, tmp_path, monkeypatch):
        monkeypatch.setenv("BLOB_STORAGE_BACKEND", "filesystem")
        monkeypatch.setenv("BLOB_STORAGE_DIR", str(tmp_path / "blobs"))
        storage = create_blob_storage()
        assert isinstance(storage, FilesystemBlobStorage)

    def test_azure_not_implemented(self, monkeypatch):
        monkeypatch.setenv("BLOB_STORAGE_BACKEND", "azure")
        with pytest.raises(NotImplementedError):
            create_blob_storage()

    def test_unknown_backend_raises(self, monkeypatch):
        monkeypatch.setenv("BLOB_STORAGE_BACKEND", "s3")
        with pytest.raises(ValueError, match="Unknown blob storage backend"):
            create_blob_storage()
