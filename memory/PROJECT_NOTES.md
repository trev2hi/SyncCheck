## Project Memory: SyncCheck

### Goals
- Identify files present in source that do not exist anywhere in destination by content or metadata (configurable).
- Allow user to filter and select a subset to copy, preserving source-relative paths under destination.

### Approach
- Default: compare by metadata (filename + size, optional mtime) to maximize speed. Optional exact mode: SHA-256.
- Build destination index first (set of metadata keys or content hashes) then scan source.
- UI in Tkinter for portability (no external deps). Background threads for scanning/copying. Thread-safe queue to post progress/events to the main thread.
- Persist last used paths in `settings.json` at repo root.

### Data Structures
- `FileRecord`: path, relative_path, size, mtime, sha256 (only in hash mode), error.
- Destination: `set[str]` of hashes or `set[Tuple[str, int, Optional[int]]]` metadata keys.
- Results: list of `FileRecord` for source-only items.

### UX
- Top: pickers for Source, Destination; buttons: Scan, Cancel; status line.
- Compare Mode controls: Metadata vs Content Hash, include mtime toggle.
- Center: filter entry; results list with columns: RelPath, Size, Hash (optional), Error.
- Bottom: Copy Selected, Select All/None.

### Copy Behavior
- For each selected record, create `dest_root / relative_path` directories if missing and copy file bytes. If target exists but has different content, overwrite only if user confirms (future); for v1, skip overwrite.

### Future Enhancements
- Option to compare by size+mtime short-circuit before hashing.
- Overwrite/rename strategies for collisions.
- Export report (CSV/JSON).
- Parallel hashing with bounded workers.

### Version Control
- **GitHub Repository**: https://github.com/trev2hi/SyncCheck.git
- **Branch**: `main` (default)
- **Authentication**: Uses browser-based OAuth/Windows Credential Manager
- **Excluded Files**: `settings.json` (user-specific paths), `__pycache__/` (Python cache)
- **Workflow**: Standard git workflow - add, commit, push to save progress



