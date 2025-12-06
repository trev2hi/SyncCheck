from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from queue import Queue
from typing import Callable, Optional

from file_utils import (
    FileRecord,
    build_destination_metadata_set,
    gather_file_record,
    hash_file,
    iter_files,
    metadata_key_for_record,
)


@dataclass
class ScanProgress:
    phase: str  # "counting", "dest", or "source"
    scanned: int
    matched_in_dest: int
    not_in_dest: int
    message: str = ""
    total: Optional[int] = None  # Total items in current phase (for progress bar)


@dataclass
class ScanResults:
    mode: str
    include_mtime: bool
    destination_index: dict
    source_index: dict
    source_only: list[FileRecord] = field(default_factory=list)


class Scanner:
    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start_scan(
        self,
        source_root: Path,
        destination_root: Path,
        on_progress: Callable[[ScanProgress], None],
        on_source_only: Callable[[FileRecord], None],
        on_complete: Callable[[str, ScanResults], None],
        progress_queue: Optional[Queue] = None,
        mode: str = "metadata",  # "metadata" or "hash"
        include_mtime: bool = False,
    ) -> None:
        if self.is_running():
            raise RuntimeError("Scan already in progress")

        self._cancel_event.clear()

        def run() -> None:
            try:
                # Phase 0: Count files for progress reporting
                on_progress(ScanProgress(phase="counting", scanned=0, matched_in_dest=0, not_in_dest=0, message="Counting files..."))
                
                dest_file_count = 0
                for _ in iter_files(destination_root):
                    if self._cancel_event.is_set():
                        on_complete("Cancelled", ScanResults(mode=mode, include_mtime=include_mtime, destination_index={}, source_index={}, source_only=[]))
                        return
                    dest_file_count += 1
                
                source_file_count = 0
                for _ in iter_files(source_root):
                    if self._cancel_event.is_set():
                        on_complete("Cancelled", ScanResults(mode=mode, include_mtime=include_mtime, destination_index={}, source_index={}, source_only=[]))
                        return
                    source_file_count += 1
                
                on_progress(ScanProgress(phase="counting", scanned=0, matched_in_dest=0, not_in_dest=0, 
                                        message=f"Found {dest_file_count} dest, {source_file_count} source files",
                                        total=dest_file_count + source_file_count))

                # Phase 1: destination index (key -> list[FileRecord])
                on_progress(ScanProgress(phase="dest", scanned=0, matched_in_dest=0, not_in_dest=0, 
                                        message="Building destination index...", total=dest_file_count))
                destination_index: dict = {}
                dest_key_set = set()
                dest_scanned = 0
                for path in iter_files(destination_root):
                    if self._cancel_event.is_set():
                        on_complete("Cancelled", ScanResults(mode=mode, include_mtime=include_mtime, destination_index=destination_index, source_index={}, source_only=[]))
                        return
                    dest_scanned += 1
                    rec = gather_file_record(destination_root, path)
                    if mode == "hash":
                        rec.sha256 = hash_file(path)
                        key = rec.sha256
                    else:
                        key = metadata_key_for_record(rec, include_mtime=include_mtime)
                    destination_index.setdefault(key, []).append(rec)
                    dest_key_set.add(key)
                    # Emit progress every 50 files to reduce UI overhead
                    if dest_scanned % 50 == 0 or dest_scanned == dest_file_count:
                        on_progress(ScanProgress(phase="dest", scanned=dest_scanned, matched_in_dest=0, not_in_dest=0, 
                                                message=f"Indexing destination: {dest_scanned}/{dest_file_count}", total=dest_file_count))
                
                on_progress(ScanProgress(phase="dest", scanned=dest_scanned, matched_in_dest=0, not_in_dest=0, 
                                        message=f"Indexed {len(dest_key_set)} destination entries", total=dest_file_count))

                # Phase 2: source scan
                scanned = 0
                matched = 0
                missing = 0
                source_index: dict = {}
                source_only_accum: list[FileRecord] = []
                for path in iter_files(source_root):
                    if self._cancel_event.is_set():
                        on_complete("Cancelled", ScanResults(mode=mode, include_mtime=include_mtime, destination_index=destination_index, source_index=source_index, source_only=source_only_accum))
                        return
                    scanned += 1
                    try:
                        record = gather_file_record(source_root, path)
                        if mode == "hash":
                            record.sha256 = hash_file(path)
                            key = record.sha256
                        else:
                            key = metadata_key_for_record(record, include_mtime=include_mtime)
                        source_index.setdefault(key, []).append(record)
                        if key in dest_key_set:
                            matched += 1
                        else:
                            missing += 1
                            source_only_accum.append(record)
                            on_source_only(record)
                    except Exception as ex:
                        rec = gather_file_record(source_root, path)
                        rec.error = str(ex)
                        missing += 1
                        source_only_accum.append(rec)
                        on_source_only(rec)

                    # Emit progress every file for source (user wants to see missing count update)
                    on_progress(ScanProgress(phase="source", scanned=scanned, matched_in_dest=matched, not_in_dest=missing, 
                                            total=source_file_count))

                results = ScanResults(
                    mode=mode,
                    include_mtime=include_mtime,
                    destination_index=destination_index,
                    source_index=source_index,
                    source_only=source_only_accum,
                )
                on_complete("Done", results)
            except Exception as ex:
                on_complete(f"Error: {ex}", ScanResults(mode=mode, include_mtime=include_mtime, destination_index={}, source_index={}, source_only=[]))

        self._thread = threading.Thread(target=run, name="synccheck-scan", daemon=True)
        self._thread.start()



