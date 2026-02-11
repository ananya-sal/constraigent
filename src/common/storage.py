"""Blob storage abstraction — filesystem for dev, Azure Blob for production.

Separates restricted (raw transcripts) from analysis (redacted) storage.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Protocol

logger = logging.getLogger("const_agent.storage")


class BlobStorage(Protocol):
    """Protocol for blob storage backends."""

    def write(self, path: str, content: bytes, metadata: dict[str, str] | None = None) -> str:
        """Write content to a storage path. Returns the URI."""
        ...

    def read(self, path: str) -> bytes:
        """Read content from a storage path."""
        ...

    def exists(self, path: str) -> bool:
        """Check if a path exists in storage."""
        ...


class FilesystemBlobStorage:
    """Filesystem-backed blob storage for dev/test.

    Directory structure:
        base_dir/
            restricted/   <- raw transcripts (PII present)
            analysis/     <- redacted transcripts (PII-free)
    """

    def __init__(self, base_dir: str = ".blob_storage") -> None:
        self._base_dir = Path(base_dir)
        self._base_dir.mkdir(parents=True, exist_ok=True)
        (self._base_dir / "restricted").mkdir(exist_ok=True)
        (self._base_dir / "analysis").mkdir(exist_ok=True)
        logger.info("FilesystemBlobStorage initialized at %s", self._base_dir.resolve())

    def write(self, path: str, content: bytes, metadata: dict[str, str] | None = None) -> str:
        """Write content to filesystem. Returns file:// URI."""
        full_path = self._base_dir / path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_bytes(content)
        uri = f"file://{full_path.resolve()}"
        logger.debug("Wrote %d bytes to %s", len(content), uri)
        return uri

    def read(self, path: str) -> bytes:
        """Read content from filesystem."""
        full_path = self._base_dir / path
        if not full_path.exists():
            raise FileNotFoundError(f"Blob not found: {path}")
        return full_path.read_bytes()

    def exists(self, path: str) -> bool:
        """Check if path exists on filesystem."""
        return (self._base_dir / path).exists()


def create_blob_storage() -> BlobStorage:
    """Factory: create the appropriate blob storage backend.

    Uses BLOB_STORAGE_BACKEND env var:
    - "filesystem" (default): local filesystem storage
    - "azure": Azure Blob Storage (not yet implemented)
    """
    backend = os.environ.get("BLOB_STORAGE_BACKEND", "filesystem")
    base_dir = os.environ.get("BLOB_STORAGE_DIR", ".blob_storage")

    if backend == "filesystem":
        return FilesystemBlobStorage(base_dir=base_dir)
    elif backend == "azure":
        raise NotImplementedError(
            "Azure Blob Storage backend not yet implemented. "
            "Set BLOB_STORAGE_BACKEND=filesystem for development."
        )
    else:
        raise ValueError(f"Unknown blob storage backend: {backend}")
