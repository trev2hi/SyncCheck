## SyncCheck

SyncCheck is a lightweight desktop utility for Windows/macOS/Linux that helps you compare a source directory to a destination directory and copy only the files from source that do not exist anywhere in the destination tree.

### Features
- Choose source and destination directories
- Recursively scan both trees
- Fast comparison by metadata (filename + size, optional modified time)
- Optional exact comparison by content hash (SHA-256)
- Shows files that exist in source but not anywhere in destination
- Filter list by substring
- Select some or all and copy to destination, preserving the source relative path
- Progress indicators and a cancellable scan

### Requirements
- Python 3.9+
- Standard library only (Tkinter for GUI is included with most Python installations)

### Run
From the project root:

```bash
python main.py
```

On Windows, you can also use:

```bash
py -3 main.py
```

### Notes
- Default comparison mode uses filename + size (and optionally modified time). This is much faster for large datasets but may treat two different files with the same name and size as duplicates. Enable "Content Hash" mode for exact comparisons.
- Copying preserves the relative path from the source root into the destination root.
- Last-used source/destination folders are saved to `settings.json` in the project root.

### Memory
Design decisions and high-level notes are kept in the `memory/` folder to maintain continuity and context across iterations.

### Version Control
This project is version controlled with Git and hosted on GitHub:
- **Repository**: https://github.com/trev2hi/SyncCheck.git
- **Default branch**: `main`

#### Common Git Commands
```bash
# Check status
git status

# Stage changes
git add .

# Commit changes
git commit -m "Description of changes"

# Push to GitHub
git push

# Pull latest changes
git pull
```

#### Important Notes for AI Agents
- The repository uses GitHub for version control
- Always commit meaningful changes with descriptive commit messages
- The `settings.json` file is excluded from version control (contains user-specific paths)
- Python cache files (`__pycache__/`) are also excluded via `.gitignore`



