from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional, Tuple


HASH_CHUNK_SIZE = 4 * 1024 * 1024  # 4 MiB


@dataclass
class FileRecord:
    absolute_path: Path
    relative_path: Path
    size_bytes: int
    modified_time: float
    sha256: Optional[str] = None
    error: Optional[str] = None


def iter_files(root: Path) -> Iterator[Path]:
    for dirpath, _dirnames, filenames in os.walk(root):
        for filename in filenames:
            yield Path(dirpath) / filename


def hash_file(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(HASH_CHUNK_SIZE)
            if not chunk:
                break
            sha.update(chunk)
    return sha.hexdigest()


def gather_file_record(root: Path, path: Path) -> FileRecord:
    stat = path.stat()
    return FileRecord(
        absolute_path=path,
        relative_path=path.relative_to(root),
        size_bytes=stat.st_size,
        modified_time=stat.st_mtime,
    )


def copy_file_preserve_relative(source_root: Path, destination_root: Path, record: FileRecord, overwrite: bool = False) -> bool:
    source_path = record.absolute_path
    target_path = destination_root / record.relative_path
    target_dir = target_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    if target_path.exists() and not overwrite:
        return False
    shutil.copy2(source_path, target_path)
    return True


def build_destination_hash_set(destination_root: Path) -> set[str]:
    hashes: set[str] = set()
    for path in iter_files(destination_root):
        try:
            file_hash = hash_file(path)
            hashes.add(file_hash)
        except Exception:
            # Ignore unreadable files in destination; they won't block copying
            continue
    return hashes


def metadata_key_for_path(path: Path, include_mtime: bool = False) -> Tuple[str, int, Optional[int]]:
    stat = path.stat()
    name_lower = path.name.lower()
    size = stat.st_size
    mtime_int: Optional[int] = int(stat.st_mtime) if include_mtime else None
    return name_lower, size, mtime_int


def metadata_key_for_record(record: FileRecord, include_mtime: bool = False) -> Tuple[str, int, Optional[int]]:
    name_lower = record.absolute_path.name.lower()
    size = record.size_bytes
    mtime_int: Optional[int] = int(record.modified_time) if include_mtime else None
    return name_lower, size, mtime_int


def build_destination_metadata_set(destination_root: Path, include_mtime: bool = False) -> set[Tuple[str, int, Optional[int]]]:
    keys: set[Tuple[str, int, Optional[int]]] = set()
    for path in iter_files(destination_root):
        try:
            key = metadata_key_for_path(path, include_mtime=include_mtime)
            keys.add(key)
        except Exception:
            continue
    return keys



