from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import tkinter.font as tkfont
from pathlib import Path
from typing import List, Optional

from file_utils import FileRecord, copy_file_preserve_relative
from scanner import ScanProgress, Scanner, ScanResults
from settings import load_last_paths, save_last_paths
from win_folder_picker import is_windows, pick_folder


class SyncCheckApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("SyncCheck")
        self.geometry("1000x640")

        self.source_var = tk.StringVar()
        self.dest_var = tk.StringVar()
        last_source, last_dest = load_last_paths()
        if last_source:
            self.source_var.set(last_source)
        if last_dest:
            self.dest_var.set(last_dest)

        self.filter_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Idle")
        self.results_count_var = tk.StringVar(value="")

        self.scanner = Scanner()
        self.source_only_records: List[FileRecord] = []
        self.all_files_rows: List[tuple] = []  # (key, side, path, size) for All Files tab filtering
        self.last_results: Optional[ScanResults] = None

        self._build_ui()
        self._install_sorting_state()

    # UI
    def _build_ui(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill=tk.X, padx=8, pady=8)

        # Source
        ttk.Label(top, text="Source:").grid(row=0, column=0, sticky=tk.W, padx=(0, 6))
        self.source_entry = ttk.Entry(top, textvariable=self.source_var, width=80)
        self.source_entry.grid(row=0, column=1, sticky=tk.W)
        ttk.Button(top, text="Browse", command=self._pick_source).grid(row=0, column=2, padx=(6, 0))

        # Destination
        ttk.Label(top, text="Destination:").grid(row=1, column=0, sticky=tk.W, padx=(0, 6), pady=(6, 0))
        self.dest_entry = ttk.Entry(top, textvariable=self.dest_var, width=80)
        self.dest_entry.grid(row=1, column=1, sticky=tk.W, pady=(6, 0))
        ttk.Button(top, text="Browse", command=self._pick_dest).grid(row=1, column=2, padx=(6, 0), pady=(6, 0))

        # Actions
        action_frame = ttk.Frame(self)
        action_frame.pack(fill=tk.X, padx=8)
        self.scan_btn = ttk.Button(action_frame, text="Scan", command=self._start_scan)
        self.scan_btn.pack(side=tk.LEFT)
        self.cancel_btn = ttk.Button(action_frame, text="Cancel", command=self._cancel_scan, state=tk.DISABLED)
        self.cancel_btn.pack(side=tk.LEFT, padx=(6, 0))

        # Mode
        mode_frame = ttk.Frame(self)
        mode_frame.pack(fill=tk.X, padx=8, pady=(6, 0))
        ttk.Label(mode_frame, text="Compare Mode:").pack(side=tk.LEFT)
        self.mode_var = tk.StringVar(value="metadata")
        ttk.Radiobutton(mode_frame, text="Metadata (name+size)", value="metadata", variable=self.mode_var).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Radiobutton(mode_frame, text="Content Hash (SHA-256)", value="hash", variable=self.mode_var).pack(side=tk.LEFT, padx=(6, 0))
        self.include_mtime_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(mode_frame, text="Include Modified Time", variable=self.include_mtime_var).pack(side=tk.LEFT, padx=(12, 0))

        # Filter
        filter_frame = ttk.Frame(self)
        filter_frame.pack(fill=tk.X, padx=8, pady=(8, 0))
        ttk.Label(filter_frame, text="Filter:").pack(side=tk.LEFT)
        filter_entry = ttk.Entry(filter_frame, textvariable=self.filter_var)
        filter_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))
        filter_entry.bind("<KeyRelease>", lambda _e: self._refresh_list())
        # Results count label
        self.results_count_label = ttk.Label(filter_frame, textvariable=self.results_count_var)
        self.results_count_label.pack(side=tk.RIGHT, padx=(12, 0))

        # Notebook with tabs
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.notebook.bind("<<NotebookTabChanged>>", lambda _e: self._on_tab_changed())

        # Tab 1: Source-only results
        tab_source = ttk.Frame(self.notebook)
        self.notebook.add(tab_source, text="Source-only")
        src_container = ttk.Frame(tab_source)
        src_container.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(
            src_container,
            columns=("relpath", "size", "hash", "error"),
            show="headings",
            selectmode="extended",
        )
        self.tree.heading("relpath", text="Path")
        self.tree.heading("size", text="Size (bytes)")
        self.tree.heading("hash", text="SHA-256")
        self.tree.heading("error", text="Error")
        self.tree.column("relpath", width=650)
        self.tree.column("size", width=120, anchor=tk.E)
        self.tree.column("hash", width=300)
        self.tree.column("error", width=200)
        vsb_src = ttk.Scrollbar(src_container, orient="vertical", command=self.tree.yview)
        hsb_src = ttk.Scrollbar(src_container, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb_src.set, xscrollcommand=hsb_src.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb_src.grid(row=0, column=1, sticky="ns")
        hsb_src.grid(row=1, column=0, sticky="ew")
        src_container.rowconfigure(0, weight=1)
        src_container.columnconfigure(0, weight=1)
        self._setup_tree_sorting(self.tree)

        # Tab 2: All scanned files
        tab_all = ttk.Frame(self.notebook)
        self.notebook.add(tab_all, text="All Files")
        all_container = ttk.Frame(tab_all)
        all_container.pack(fill=tk.BOTH, expand=True)
        self.tree_all = ttk.Treeview(all_container, columns=("key", "side", "path", "size"), show="headings", selectmode="browse")
        for cid, text in (("key", "Key"), ("side", "Side"), ("path", "Path"), ("size", "Size")):
            self.tree_all.heading(cid, text=text)
        self.tree_all.column("key", width=260)
        self.tree_all.column("side", width=80)
        self.tree_all.column("path", width=700)
        self.tree_all.column("size", width=120, anchor=tk.E)
        vsb_all = ttk.Scrollbar(all_container, orient="vertical", command=self.tree_all.yview)
        hsb_all = ttk.Scrollbar(all_container, orient="horizontal", command=self.tree_all.xview)
        self.tree_all.configure(yscrollcommand=vsb_all.set, xscrollcommand=hsb_all.set)
        self.tree_all.grid(row=0, column=0, sticky="nsew")
        vsb_all.grid(row=0, column=1, sticky="ns")
        hsb_all.grid(row=1, column=0, sticky="ew")
        all_container.rowconfigure(0, weight=1)
        all_container.columnconfigure(0, weight=1)
        self._setup_tree_sorting(self.tree_all)

        # Tab 3: Matches (fast, Treeview + details pane)
        tab_match = ttk.Frame(self.notebook)
        self.notebook.add(tab_match, text="Matches")
        match_container = ttk.Frame(tab_match)
        match_container.pack(fill=tk.BOTH, expand=True)
        # Top: fast Treeview overview
        tv_frame = ttk.Frame(match_container)
        tv_frame.pack(fill=tk.BOTH, expand=True)
        self.tree_matches = ttk.Treeview(
            tv_frame,
            columns=("key", "src_count", "dst_count", "src_first", "dst_first"),
            show="headings",
            selectmode="browse",
        )
        for cid, text in (
            ("key", "Key"),
            ("src_count", "Source Count"),
            ("dst_count", "Destination Count"),
            ("src_first", "First Source Path"),
            ("dst_first", "First Destination Path"),
        ):
            self.tree_matches.heading(cid, text=text)
        self.tree_matches.column("key", width=260)
        self.tree_matches.column("src_count", width=110, anchor=tk.E)
        self.tree_matches.column("dst_count", width=140, anchor=tk.E)
        self.tree_matches.column("src_first", width=400)
        self.tree_matches.column("dst_first", width=400)
        vsb_match = ttk.Scrollbar(tv_frame, orient="vertical", command=self.tree_matches.yview)
        hsb_match = ttk.Scrollbar(tv_frame, orient="horizontal", command=self.tree_matches.xview)
        self.tree_matches.configure(yscrollcommand=vsb_match.set, xscrollcommand=hsb_match.set)
        self.tree_matches.grid(row=0, column=0, sticky="nsew")
        vsb_match.grid(row=0, column=1, sticky="ns")
        hsb_match.grid(row=1, column=0, sticky="ew")
        tv_frame.rowconfigure(0, weight=1)
        tv_frame.columnconfigure(0, weight=1)
        self._setup_tree_sorting(self.tree_matches)
        self.tree_matches.bind("<<TreeviewSelect>>", self._on_match_select)
        self._match_item_to_key = {}

        # Bottom: details pane with full path lists for selected key
        details = ttk.Frame(match_container)
        details.pack(fill=tk.BOTH, expand=False, pady=(6, 0))
        # Source list
        src_box_frame = ttk.LabelFrame(details, text="Source Paths")
        src_box_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
        self.src_list = tk.Listbox(src_box_frame, exportselection=False)
        src_vsb = ttk.Scrollbar(src_box_frame, orient="vertical", command=self.src_list.yview)
        src_hsb = ttk.Scrollbar(src_box_frame, orient="horizontal", command=self.src_list.xview)
        self.src_list.configure(yscrollcommand=src_vsb.set, xscrollcommand=src_hsb.set)
        self.src_list.grid(row=0, column=0, sticky="nsew")
        src_vsb.grid(row=0, column=1, sticky="ns")
        src_hsb.grid(row=1, column=0, sticky="ew")
        src_box_frame.rowconfigure(0, weight=1)
        src_box_frame.columnconfigure(0, weight=1)
        # Destination list
        dst_box_frame = ttk.LabelFrame(details, text="Destination Paths")
        dst_box_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.dst_list = tk.Listbox(dst_box_frame, exportselection=False)
        dst_vsb = ttk.Scrollbar(dst_box_frame, orient="vertical", command=self.dst_list.yview)
        dst_hsb = ttk.Scrollbar(dst_box_frame, orient="horizontal", command=self.dst_list.xview)
        self.dst_list.configure(yscrollcommand=dst_vsb.set, xscrollcommand=dst_hsb.set)
        self.dst_list.grid(row=0, column=0, sticky="nsew")
        dst_vsb.grid(row=0, column=1, sticky="ns")
        dst_hsb.grid(row=1, column=0, sticky="ew")
        dst_box_frame.rowconfigure(0, weight=1)
        dst_box_frame.columnconfigure(0, weight=1)

        # Bottom actions
        bottom = ttk.Frame(self)
        bottom.pack(fill=tk.X, padx=8, pady=(0, 8))
        ttk.Button(bottom, text="Select All", command=self._select_all).pack(side=tk.LEFT)
        ttk.Button(bottom, text="Select None", command=self._select_none).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(bottom, text="Copy Selected", command=self._copy_selected).pack(side=tk.RIGHT)

        # Status with progress bar
        status = ttk.Frame(self)
        status.pack(fill=tk.X, padx=8, pady=(0, 8))
        ttk.Label(status, textvariable=self.status_var).pack(side=tk.LEFT)
        self.progress_bar = ttk.Progressbar(status, length=200, mode="indeterminate")
        self.progress_bar.pack(side=tk.RIGHT, padx=(12, 0))

    # Actions
    def _pick_folder(self, title: str, initial_dir: Optional[str] = None) -> Optional[str]:
        """Pick a folder using the modern Windows dialog (if available) or Tk fallback."""
        if is_windows():
            # Try to get the window handle for proper parenting
            try:
                hwnd = self.winfo_id()
            except Exception:
                hwnd = None
            
            fs_path, display_name, error_msg = pick_folder(title, hwnd, initial_dir)
            
            if error_msg:
                # MTP-only path selected - show message
                messagebox.showwarning("Device Not Supported", error_msg)
                return None
            
            if fs_path:
                return fs_path
            
            if fs_path is None and display_name is None:
                # User cancelled
                return None
        
        # Fallback to Tk dialog (non-Windows or Windows dialog failed)
        if initial_dir:
            return filedialog.askdirectory(title=title, initialdir=initial_dir) or None
        return filedialog.askdirectory(title=title) or None

    def _pick_source(self) -> None:
        # Get current directory from the field, if valid
        current_path = self.source_var.get().strip()
        initial_dir = None
        if current_path:
            try:
                path_obj = Path(current_path).expanduser()
                if path_obj.exists() and path_obj.is_dir():
                    initial_dir = str(path_obj.resolve())
            except Exception:
                pass  # Invalid path, will default to This PC
        
        path = self._pick_folder("Select Source Directory", initial_dir)
        if path:
            self.source_var.set(path)
            save_last_paths(self.source_var.get(), self.dest_var.get())

    def _pick_dest(self) -> None:
        # Get current directory from the field, if valid
        current_path = self.dest_var.get().strip()
        initial_dir = None
        if current_path:
            try:
                path_obj = Path(current_path).expanduser()
                if path_obj.exists() and path_obj.is_dir():
                    initial_dir = str(path_obj.resolve())
            except Exception:
                pass  # Invalid path, will default to This PC
        
        path = self._pick_folder("Select Destination Directory", initial_dir)
        if path:
            self.dest_var.set(path)
            save_last_paths(self.source_var.get(), self.dest_var.get())

    def _start_scan(self) -> None:
        source = Path(self.source_var.get()).expanduser()
        dest = Path(self.dest_var.get()).expanduser()
        if not source.exists() or not source.is_dir():
            messagebox.showerror("Error", "Source directory is invalid.")
            return
        if not dest.exists() or not dest.is_dir():
            messagebox.showerror("Error", "Destination directory is invalid.")
            return

        self.tree.delete(*self.tree.get_children())
        self.source_only_records.clear()
        self.scan_btn.configure(state=tk.DISABLED)
        self.cancel_btn.configure(state=tk.NORMAL)
        self.status_var.set("Scanning...")
        
        # Start progress bar in indeterminate mode
        self.progress_bar.configure(mode="indeterminate")
        self.progress_bar.start(10)

        def on_progress(p: ScanProgress) -> None:
            def _apply() -> None:
                # Update status text based on phase
                if p.phase == "counting":
                    self.status_var.set(f"Counting files... {p.message}")
                elif p.phase == "dest":
                    if p.total and p.total > 0:
                        self.status_var.set(f"Destination: {p.scanned}/{p.total} files indexed")
                        # Switch to determinate mode
                        self.progress_bar.stop()
                        self.progress_bar.configure(mode="determinate", maximum=100)
                        self.progress_bar["value"] = (p.scanned / p.total) * 100
                    else:
                        self.status_var.set(f"Destination: {p.message}")
                elif p.phase == "source":
                    if p.total and p.total > 0:
                        self.status_var.set(
                            f"Source: {p.scanned}/{p.total} | Matched: {p.matched_in_dest} | Not in dest: {p.not_in_dest}"
                        )
                        self.progress_bar.configure(mode="determinate", maximum=100)
                        self.progress_bar["value"] = (p.scanned / p.total) * 100
                    else:
                        self.status_var.set(
                            f"Source: scanned={p.scanned} matched={p.matched_in_dest} not-in-dest={p.not_in_dest}"
                        )
            self.after(0, _apply)

        def on_source_only(rec: FileRecord) -> None:
            def _apply() -> None:
                self.source_only_records.append(rec)
                self._add_tree_row(rec)
            self.after(0, _apply)

        def on_complete(msg: str, results: ScanResults) -> None:
            def _apply() -> None:
                self.last_results = results
                self.scan_btn.configure(state=tk.NORMAL)
                self.cancel_btn.configure(state=tk.DISABLED)
                self.status_var.set(msg)
                # Stop and reset progress bar
                self.progress_bar.stop()
                self.progress_bar.configure(mode="determinate", maximum=100)
                self.progress_bar["value"] = 100 if msg == "Done" else 0
                self._populate_all_tab()
                self._populate_matches_tab()
                # Update results count for current tab (handles source-only tab)
                self._update_results_count()
            self.after(0, _apply)

        mode = self.mode_var.get()
        include_mtime = bool(self.include_mtime_var.get())
        self.scanner.start_scan(source, dest, on_progress, on_source_only, on_complete, mode=mode, include_mtime=include_mtime)

    def _cancel_scan(self) -> None:
        if self.scanner.is_running():
            self.scanner.cancel()

    def _add_tree_row(self, rec: FileRecord) -> None:
        # Show full absolute path in the first column
        values = (str(rec.absolute_path), rec.size_bytes, rec.sha256 or "", rec.error or "")
        self.tree.insert("", tk.END, values=values)

    def _on_tab_changed(self) -> None:
        """Handle tab change - refresh the filter for the new tab."""
        self._refresh_list()

    def _update_results_count(self) -> None:
        """Update the results count label based on the active tab."""
        try:
            active_tab = self.notebook.index(self.notebook.select())
        except Exception:
            active_tab = 0
        
        if active_tab == 0:
            # Source-only tab
            count = len(self.tree.get_children())
            self.results_count_var.set(f"{count} result{'s' if count != 1 else ''}")
        elif active_tab == 1:
            # All Files tab
            count = len(self.tree_all.get_children())
            self.results_count_var.set(f"{count} result{'s' if count != 1 else ''}")
        elif active_tab == 2:
            # Matches tab
            count = len(self.tree_matches.get_children())
            self.results_count_var.set(f"{count} match{'es' if count != 1 else ''}")
        else:
            self.results_count_var.set("")

    def _refresh_list(self) -> None:
        """Refresh the visible list based on filter term and active tab."""
        term = self.filter_var.get().lower().strip()
        
        # Get active tab index
        try:
            active_tab = self.notebook.index(self.notebook.select())
        except Exception:
            active_tab = 0
        
        if active_tab == 0:
            # Source-only tab
            self.tree.delete(*self.tree.get_children())
            for rec in self.source_only_records:
                if not term or term in str(rec.absolute_path).lower():
                    self._add_tree_row(rec)
        elif active_tab == 1:
            # All Files tab
            self.tree_all.delete(*self.tree_all.get_children())
            for row in self.all_files_rows:
                # row = (key, side, path, size)
                path_str = row[2].lower()
                if not term or term in path_str:
                    self.tree_all.insert("", tk.END, values=row)
        
        # Update results count
        self._update_results_count()

    def _select_all(self) -> None:
        self.tree.selection_set(self.tree.get_children())

    def _select_none(self) -> None:
        self.tree.selection_remove(self.tree.get_children())

    def _copy_selected(self) -> None:
        if not self.source_only_records:
            messagebox.showinfo("Copy", "Nothing to copy.")
            return
        dest_root = Path(self.dest_var.get()).expanduser()
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("Copy", "No items selected.")
            return

        # Build mapping from tree row to record by relative path
        selected_paths = set(self.tree.item(item_id, "values")[0] for item_id in selection)
        records = [rec for rec in self.source_only_records if str(rec.absolute_path) in selected_paths]

        copied = 0
        skipped = 0
        errors = 0
        for rec in records:
            try:
                ok = copy_file_preserve_relative(Path(self.source_var.get()), dest_root, rec, overwrite=False)
                if ok:
                    copied += 1
                else:
                    skipped += 1
            except Exception as ex:
                errors += 1
        messagebox.showinfo("Copy", f"Copied: {copied}\nSkipped: {skipped}\nErrors: {errors}")

    # Sorting helpers
    def _install_sorting_state(self) -> None:
        self._tree_sort_orders = {}
        self._matches_sort_state = {"column": "key", "descending": False}

    def _setup_tree_sorting(self, tree: ttk.Treeview) -> None:
        def sort_by(col_id: str) -> None:
            items = list(tree.get_children(""))
            # Detect column index
            columns = tree["columns"]
            try:
                col_index = columns.index(col_id)
            except ValueError:
                return
            # Extract values
            def convert(val: str) -> tuple:
                # Try int for numeric sort, else lowercase string
                try:
                    return (0, int(val))
                except Exception:
                    return (1, val.lower())

            data = []
            for item in items:
                vals = tree.item(item, "values")
                key_val = vals[col_index] if col_index < len(vals) else ""
                data.append((convert(str(key_val)), item))

            # Toggle order per tree and column
            order_key = (str(tree), col_id)
            descending = self._tree_sort_orders.get(order_key, False)
            data.sort(reverse=not descending)
            self._tree_sort_orders[order_key] = not descending

            # Reorder items
            for idx, (_k, item) in enumerate(data):
                tree.move(item, "", idx)

        # Bind headings
        for col in tree["columns"]:
            tree.heading(col, command=lambda c=col: sort_by(c))

    def _build_matches_header(self) -> None:
        # No-op after redesign (Treeview handles headings)
        pass

    def _populate_all_tab(self) -> None:
        for item in self.tree_all.get_children():
            self.tree_all.delete(item)
        self.all_files_rows.clear()
        if not self.last_results:
            self._update_results_count()
            return
        results = self.last_results
        for key, recs in results.source_index.items():
            for rec in recs:
                row = (str(key), "Source", str(rec.absolute_path), rec.size_bytes)
                self.all_files_rows.append(row)
                self.tree_all.insert("", tk.END, values=row)
        for key, recs in results.destination_index.items():
            for rec in recs:
                row = (str(key), "Dest", str(rec.absolute_path), rec.size_bytes)
                self.all_files_rows.append(row)
                self.tree_all.insert("", tk.END, values=row)
        self._update_results_count()

    def _populate_matches_tab(self) -> None:
        # Clear and repopulate matches overview
        for item in self.tree_matches.get_children():
            self.tree_matches.delete(item)
        self._match_item_to_key.clear()
        if not self.last_results:
            self._update_results_count()
            return
        results = self.last_results
        source_keys = set(results.source_index.keys())
        dest_keys = set(results.destination_index.keys())
        all_keys = sorted(source_keys & dest_keys, key=lambda k: str(k))
        # Build rows with counts and first paths in chunks to keep UI responsive
        def insert_chunk(start: int = 0, chunk: int = 1000) -> None:
            end = min(start + chunk, len(all_keys))
            for i in range(start, end):
                key = all_keys[i]
                src_recs = results.source_index.get(key, [])
                dst_recs = results.destination_index.get(key, [])
                src_count = len(src_recs)
                dst_count = len(dst_recs)
                src_first = str(src_recs[0].absolute_path) if src_recs else ""
                dst_first = str(dst_recs[0].absolute_path) if dst_recs else ""
                item_id = self.tree_matches.insert("", tk.END, values=(str(key), src_count, dst_count, src_first, dst_first))
                self._match_item_to_key[item_id] = key
            if end < len(all_keys):
                self.after(1, lambda: insert_chunk(end, chunk))
            else:
                # All chunks done, update results count
                self._update_results_count()

        insert_chunk(0, 1000)

    def _on_match_select(self, _event=None) -> None:
        # Populate the details lists for the selected key
        sel = self.tree_matches.selection()
        if not sel or not self.last_results:
            return
        item_id = sel[0]
        key_obj = self._match_item_to_key.get(item_id)
        if key_obj is None:
            return
        results = self.last_results
        self.src_list.delete(0, tk.END)
        self.dst_list.delete(0, tk.END)
        for rec in results.source_index.get(key_obj, []):
            self.src_list.insert(tk.END, str(rec.absolute_path))
        for rec in results.destination_index.get(key_obj, []):
            self.dst_list.insert(tk.END, str(rec.absolute_path))


if __name__ == "__main__":
    app = SyncCheckApp()
    app.mainloop()



