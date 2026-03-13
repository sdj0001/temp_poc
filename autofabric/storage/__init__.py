"""
Abstract storage layer: workflow config/templates and run step I/O.

All modules (run_store, backend, activities) use only get_storage() and the Storage
interface. The concrete implementation can be switched (e.g. to S3) via set_storage();
no other code or execution flow needs to change.
Default implementation: LocalDirStorage (local directory).
"""
from __future__ import annotations

from typing import Optional

from autofabric.storage.base import RunStorage, Storage, WorkflowStorage
from autofabric.storage.local import LocalDirStorage, _storage_root

_default_storage: Optional[Storage] = None


def get_storage() -> Storage:
    """Return the current storage implementation (default: local directory). Lazy singleton."""
    global _default_storage
    if _default_storage is None:
        _default_storage = LocalDirStorage()
    return _default_storage


def set_storage(storage: Storage) -> None:
    """Set the storage implementation (e.g. S3). All callers of get_storage() will use this; no other code change needed."""
    global _default_storage
    _default_storage = storage


__all__ = [
    "Storage",
    "WorkflowStorage",
    "RunStorage",
    "LocalDirStorage",
    "get_storage",
    "set_storage",
    "_storage_root",
]
