import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from core.manifest import FileManifest
from core.chunker import SmartTransferEngine
from core.thumbnails import create_tk_preview
from core.win_icons import get_windows_folder_icon_ppm
from storage.ftp_backend import FTPStorageBackend
from storage.folder_backend import FolderStorageBackend
from storage.demo_backend import DemoHTTPBackend
from simulator.weak_router import start_router_in_background


class SmartNASExplorer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SmartNAS Explorer — Secure file manager")
        self.geometry("1120x700")
        self.configure(bg="#191919")

        self.mode = tk.StringVar(value="FOLDER")
        self.current_subpath = ""
        self.address_var = tk.StringVar(value="smb://router_usb_disk/")
        self.search_var = tk.StringVar()
        self.filter_cat = tk.StringVar(value="all")
        self.chunk_kb = tk.IntVar(value=1024)

        self.ftp_host = tk.StringVar(value="192.168.1.1")
        self.ftp_port = tk.StringVar(value="21")
        self.ftp_user = tk.StringVar(value="admin")
        self.ftp_pass = tk.StringVar(value="")
        self.ftp_base = tk.StringVar(value="/")
        self.local_dir = tk.StringVar(value=os.path.abspath("./router_usb_disk"))

        self.folders: list[str] = []
        self.manifests: list[FileManifest] = []
        self.selected_manifest: FileManifest | None = None
        self.thumb_refs = []
        self.engine: SmartTransferEngine | None = None

        self._style()
        self._build_layout()
        self.after(200, self.refresh_files)

    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("TFrame", background="#191919")
        s.configure("Sidebar.TFrame", background="#202020")
        s.configure("Toolbar.TFrame", background="#252526")
        s.configure("TLabel", background="#191919", foreground="#f3f3f3", font=("Segoe UI", 10))
        s.configure("Side.TLabel", background="#202020", foreground="#cccccc", font=("Segoe UI", 10))
        s.configure("SideTitle.TLabel", background="#202020", foreground="#7a7a7a", font=("Segoe UI", 8, "bold"))
        s.configure("Bar.TLabel", background="#252526", foreground="#f3f3f3", font=("Segoe UI", 9))
        s.configure("TButton", font=("Segoe UI", 9, "bold"), padding=5)
        s.configure("Horizontal.TProgressbar", troughcolor="#2d2d2d", background="#0078d4", thickness=14)

    def _build_layout(self):
        top_bar = ttk.Frame(self, style="Toolbar.TFrame", padding=(10, 8))
        top_bar.pack(fill="x")

        ttk.Button(top_bar, text="⬆ Upload files", command=self.upload_dialog).pack(side="left", padx=(0, 6))
        ttk.Button(top_bar, text="⬇ Download selected", command=self.download_selected).pack(side="left", padx=(0, 6))
        ttk.Button(top_bar, text="🗑 Delete selected", command=self.delete_selected).pack(side="left", padx=(0, 6))
        ttk.Button(top_bar, text="↻ Refresh", command=self.refresh_files).pack(side="left", padx=(0, 12))

        ttk.Label(top_bar, text="Upload part size:", style="Bar.TLabel").pack(side="left")
        chunk_box = ttk.Combobox(top_bar, values=["512 KB", "1024 KB", "2048 KB"], width=9, state="readonly")
        chunk_box.current(1)
        chunk_box.bind("<<ComboboxSelected>>", lambda e: self.chunk_kb.set(int(chunk_box.get().split()[0])))
        chunk_box.pack(side="left", padx=(4, 12))

        ttk.Button(top_bar, text="⚙ Connection settings", command=self.open_connection_dialog).pack(side="right")

        addr_bar = ttk.Frame(self, style="TFrame", padding=(10, 6))
        addr_bar.pack(fill="x")
        self.btn_up = ttk.Button(addr_bar, text="⬆ Up", command=self._go_up, state="disabled", width=10)
        self.btn_up.pack(side="left", padx=(0, 8))

        ttk.Label(addr_bar, text="Location:").pack(side="left", padx=(0, 6))
        ttk.Entry(addr_bar, textvariable=self.address_var, state="readonly").pack(side="left", fill="x", expand=True, padx=(0, 10))
        ttk.Label(addr_bar, text="Search:").pack(side="left", padx=(0, 4))
        search_entry = ttk.Entry(addr_bar, textvariable=self.search_var, width=22)
        search_entry.pack(side="left")
        search_entry.bind("<KeyRelease>", lambda e: self._render_grid())

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)

        sidebar = ttk.Frame(body, style="Sidebar.TFrame", width=215, padding=10)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        ttk.Label(sidebar, text="STORAGE LOCATIONS", style="SideTitle.TLabel").pack(anchor="w", pady=(0, 6))
        for label, mode_val in [
            ("📁 Local folder", "FOLDER"),
            ("🌐 Router (FTP)", "FTP"),
            ("🖥 Demo router", "DEMO"),
        ]:
            tk.Button(
                sidebar, text=label, anchor="w", bg="#202020", fg="#e0e0e0",
                activebackground="#2d2d2d", activeforeground="#ffffff",
                relief="flat", font=("Segoe UI", 9), padx=6, pady=5,
                command=lambda m=mode_val: self._switch_source(m)
            ).pack(fill="x", pady=1)

        ttk.Label(sidebar, text="FILTER BY FILE TYPE", style="SideTitle.TLabel").pack(anchor="w", pady=(16, 6))
        for label, cat in [
            ("📂 All items", "all"),
            ("🎬 Videos", "video"),
            ("🖼 Images", "image"),
            ("🗜 Archives (.zip / .rar / .7z)", "archive"),
            ("📄 Documents and other files", "document"),
        ]:
            tk.Button(
                sidebar, text=label, anchor="w", bg="#202020", fg="#e0e0e0",
                activebackground="#2d2d2d", activeforeground="#ffffff",
                relief="flat", font=("Segoe UI", 9), padx=6, pady=4,
                command=lambda c=cat: (self.filter_cat.set(c), self._render_grid())
            ).pack(fill="x", pady=1)

        center_wrap = ttk.Frame(body)
        center_wrap.pack(side="left", fill="both", expand=True)

        self.canvas = tk.Canvas(center_wrap, bg="#191919", highlightthickness=0)
        scrollbar = ttk.Scrollbar(center_wrap, orient="vertical", command=self.canvas.yview)
        self.grid_frame = ttk.Frame(self.canvas)

        self.grid_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        scrollbar.pack(side="right", fill="y")

        self.details_pane = ttk.Frame(body, style="Sidebar.TFrame", width=260, padding=12)
        self.details_pane.pack(side="right", fill="y")
        self.details_pane.pack_propagate(False)
        ttk.Label(self.details_pane, text="ITEM DETAILS", style="SideTitle.TLabel").pack(anchor="w")
        self.details_text = tk.Label(
            self.details_pane,
            text="Double-click a folder\nto open it.\n\nSelect a file to see its\nchecksum and archive\ncontents.",
            bg="#202020", fg="#cccccc", justify="left", anchor="nw", wraplength=235, font=("Segoe UI", 9)
        )
        self.details_text.pack(fill="both", expand=True, pady=(8, 0))

        transfer_bar = ttk.Frame(self, style="Toolbar.TFrame", padding=(10, 8))
        transfer_bar.pack(fill="x", side="bottom")

        self.status_lbl = ttk.Label(transfer_bar, text="Ready", style="Bar.TLabel")
        self.status_lbl.pack(side="left")

        self.btn_cancel = ttk.Button(transfer_bar, text="✕ Cancel upload", command=self._cancel_transfer, state="disabled")
        self.btn_cancel.pack(side="right", padx=(8, 0))

        self.progress = ttk.Progressbar(transfer_bar, mode="determinate", maximum=100, length=320)
        self.progress.pack(side="right")

    def _update_address_bar(self):
        m = self.mode.get()
        sub = f"{self.current_subpath}/" if self.current_subpath else ""
        if m == "FTP":
            base = self.ftp_base.get().strip("/")
            prefix = f"{base}/" if base else ""
            self.address_var.set(f"ftp://{self.ftp_host.get()}:{self.ftp_port.get()}/{prefix}{sub}")
        elif m == "FOLDER":
            self.address_var.set(f"smb://router_usb_disk/{sub}")
        else:
            self.address_var.set(f"router://127.0.0.1:8001/USB_Disk/{sub}")
        self.btn_up.configure(state="normal" if self.current_subpath else "disabled")

    def _get_backend(self):
        m = self.mode.get()
        if m == "FTP":
            return FTPStorageBackend(
                self.ftp_host.get(), int(self.ftp_port.get()), self.user_val(), self.ftp_pass.get(), self.ftp_base.get()
            )
        if m == "FOLDER":
            return FolderStorageBackend(self.local_dir.get())
        return DemoHTTPBackend("http://127.0.0.1:8001")

    def user_val(self) -> str:
        return self.ftp_user.get().strip() or "anonymous"

    def _switch_source(self, mode_val: str):
        if mode_val == "DEMO":
            start_router_in_background(8001)
        self.mode.set(mode_val)
        self.current_subpath = ""
        self._update_address_bar()
        self.refresh_files()

    def _open_folder(self, folder_name: str):
        self.current_subpath = f"{self.current_subpath}/{folder_name}".strip("/")
        self._update_address_bar()
        self.refresh_files()

    def _go_up(self):
        if not self.current_subpath:
            return
        parts = self.current_subpath.split("/")
        self.current_subpath = "/".join(parts[:-1])
        self._update_address_bar()
        self.refresh_files()

    def open_connection_dialog(self):
        win = tk.Toplevel(self)
        win.title("Connection settings")
        win.geometry("410x310")
        win.configure(bg="#202020")

        ttk.Label(win, text="Router FTP address and port:", style="Side.TLabel").pack(anchor="w", padx=14, pady=(12, 2))
        row1 = ttk.Frame(win, style="Sidebar.TFrame")
        row1.pack(fill="x", padx=14)
        ttk.Entry(row1, textvariable=self.ftp_host, width=26).pack(side="left", padx=(0, 6))
        ttk.Entry(row1, textvariable=self.ftp_port, width=8).pack(side="left")

        ttk.Label(win, text="FTP username / password (leave blank for anonymous):", style="Side.TLabel").pack(anchor="w", padx=14, pady=(8, 2))
        row2 = ttk.Frame(win, style="Sidebar.TFrame")
        row2.pack(fill="x", padx=14)
        ttk.Entry(row2, textvariable=self.ftp_user, width=18).pack(side="left", padx=(0, 6))
        ttk.Entry(row2, textvariable=self.ftp_pass, show="*", width=18).pack(side="left")

        ttk.Label(win, text="Starting FTP folder (default: /):", style="Side.TLabel").pack(anchor="w", padx=14, pady=(8, 2))
        ttk.Entry(win, textvariable=self.ftp_base).pack(fill="x", padx=14)

        ttk.Label(win, text="Network or local folder:", style="Side.TLabel").pack(anchor="w", padx=14, pady=(8, 2))
        ttk.Entry(win, textvariable=self.local_dir).pack(fill="x", padx=14)

        def save_and_reload():
            self.current_subpath = ""
            self._update_address_bar()
            win.destroy()
            self.refresh_files()

        ttk.Button(win, text="Save and refresh", command=save_and_reload).pack(pady=14)

    def refresh_files(self):
        self.status_lbl.configure(text="Loading folders and files...")
        sub = self.current_subpath

        def worker():
            try:
                backend = self._get_backend()
                folders, names = backend.list_items(sub)
                prefix = f"{sub}/" if sub else ""
                loaded = [FileManifest.from_bytes(backend.download_bytes(f"{prefix}{n}")) for n in names]
                self.folders = folders
                self.manifests = loaded
                self.selected_manifest = None
                self.after(0, self._render_grid)
                self.after(0, lambda: self.status_lbl.configure(
                    text=f"Found {len(folders)} folders and {len(loaded)} protected files."
                ))
            except Exception as e:
                err_msg = str(e)
                self.after(0, lambda msg=err_msg: self.status_lbl.configure(text=f"Could not connect to storage: {msg}"))

        threading.Thread(target=worker, daemon=True).start()

    def _create_folder_preview(self) -> tk.PhotoImage:
        ppm = get_windows_folder_icon_ppm(width=140, height=84)
        if ppm:
            try:
                return tk.PhotoImage(data=ppm)
            except Exception:
                pass
        img = tk.PhotoImage(width=140, height=84)
        img.put("#2b2b2b", to=(0, 0, 140, 84))
        img.put("#e3b341", to=(44, 24, 96, 62))
        return img

    def _render_grid(self):
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.thumb_refs.clear()

        query = self.search_var.get().strip().lower()
        cat = self.filter_cat.get()

        visible_folders = [f for f in self.folders if query in f.lower()] if cat == "all" else []
        filtered_files = [
            m for m in self.manifests
            if (cat == "all" or m.category == cat) and (query in m.original_filename.lower())
        ]

        cols = 3
        item_idx = 0

        for folder_name in visible_folders:
            r, c = divmod(item_idx, cols)
            item_idx += 1

            card = tk.Frame(
                self.grid_frame, bg="#252526", padx=8, pady=8, cursor="hand2",
                highlightthickness=1, highlightbackground="#3a3d41"
            )
            card.grid(row=r, column=c, padx=8, pady=8, sticky="nsew")

            f_icon = self._create_folder_preview()
            self.thumb_refs.append(f_icon)

            lbl_img = tk.Label(card, image=f_icon, bg="#252526")
            lbl_img.pack()

            short_name = folder_name if len(folder_name) <= 24 else folder_name[:21] + "..."
            lbl_name = tk.Label(card, text=short_name, bg="#252526", fg="#f0c674", font=("Segoe UI", 9, "bold"))
            lbl_name.pack(pady=(6, 2))

            lbl_meta = tk.Label(card, text="Folder (double-click to open)", bg="#252526", fg="#9da5b4", font=("Segoe UI", 8))
            lbl_meta.pack()

            for widget in (card, lbl_img, lbl_name, lbl_meta):
                widget.bind("<Button-1>", lambda e, fn=folder_name: self._select_folder(fn))
                widget.bind("<Double-Button-1>", lambda e, fn=folder_name: self._open_folder(fn))

        for m in filtered_files:
            r, c = divmod(item_idx, cols)
            item_idx += 1

            card = tk.Frame(
                self.grid_frame, bg="#252526", padx=8, pady=8, cursor="hand2",
                highlightthickness=1, highlightbackground="#333333"
            )
            card.grid(row=r, column=c, padx=8, pady=8, sticky="nsew")

            ext = os.path.splitext(m.original_filename)[1].lower() or ".bin"
            preview = create_tk_preview(m.thumbnail_b64, m.category, ext)
            self.thumb_refs.append(preview)

            lbl_img = tk.Label(card, image=preview, bg="#252526")
            lbl_img.pack()

            short_name = m.original_filename if len(m.original_filename) <= 24 else m.original_filename[:21] + "..."
            lbl_name = tk.Label(card, text=short_name, bg="#252526", fg="#ffffff", font=("Segoe UI", 9, "bold"))
            lbl_name.pack(pady=(6, 2))

            size_mb = m.total_size / (1024 * 1024)
            lbl_meta = tk.Label(card, text=f"{size_mb:.1f} MB • {len(m.chunks)} parts", bg="#252526", fg="#9da5b4", font=("Segoe UI", 8))
            lbl_meta.pack()

            for widget in (card, lbl_img, lbl_name, lbl_meta):
                widget.bind("<Button-1>", lambda e, mf=m: self._select_manifest(mf))
                widget.bind("<Double-Button-1>", lambda e, mf=m: (self._select_manifest(mf), self.download_selected()))

    def _select_folder(self, folder_name: str):
        self.selected_manifest = None
        self.details_text.configure(
            text=f"Folder: {folder_name}\n\nDouble-click to open it\nand upload or download files."
        )

    def _select_manifest(self, m: FileManifest):
        self.selected_manifest = m
        size_mb = m.total_size / (1024 * 1024)
        info = (
            f"Name: {m.original_filename}\n"
            f"Type: {m.category.upper()}\n"
            f"Size: {size_mb:.2f} MB\n"
            f"Parts: {len(m.chunks)} x {m.chunk_size // 1024} KB\n"
            f"SHA-256 checksum:\n{m.total_sha256[:24]}...\n"
        )
        if m.archive_contents:
            info += "\nArchive contents:\n" + "\n".join(f" • {x}" for x in m.archive_contents[:8])
        self.details_text.configure(text=info)

    def upload_dialog(self):
        if self.mode.get() == "FTP" and not self.current_subpath and self.folders:
            messagebox.showinfo(
                "Choose a folder",
                f"You are at the router root.\nDouble-click one of these folders ({', '.join(self.folders)}) before uploading."
            )
            return

        files = filedialog.askopenfilenames(title="Choose files to upload")
        if not files:
            return
        self.btn_cancel.configure(state="normal")
        self.engine = SmartTransferEngine(self._get_backend())
        chunk_bytes = self.chunk_kb.get() * 1024
        target_dir = self.current_subpath

        def worker():
            try:
                for path in files:
                    name = os.path.basename(path)
                    self.engine.upload_file(
                        path,
                        chunk_size=chunk_bytes,
                        remote_dir=target_dir,
                        on_progress=lambda pct, rtt, st, n=name: self.after(0, lambda: (
                            self.progress.configure(value=pct),
                            self.status_lbl.configure(text=f"Uploading {n}: {pct:.0f}% | Router: {rtt} ms | {st}")
                        ))
                    )
                self.after(0, lambda: self.status_lbl.configure(text="All files uploaded successfully."))
                self.refresh_files()
            except Exception as e:
                err_msg = str(e)
                self.after(0, lambda msg=err_msg: self.status_lbl.configure(text=msg))
            finally:
                self.after(0, lambda: self.btn_cancel.configure(state="disabled"))

        threading.Thread(target=worker, daemon=True).start()

    def download_selected(self):
        if not self.selected_manifest:
            messagebox.showinfo("Select a file", "Select a file in the main window to download it.")
            return
        m = self.selected_manifest
        save_path = filedialog.asksaveasfilename(title="Save downloaded file", initialfile=m.original_filename)
        if not save_path:
            return

        self.btn_cancel.configure(state="normal")
        self.engine = SmartTransferEngine(self._get_backend())
        target_dir = self.current_subpath

        def worker():
            try:
                self.engine.download_and_reassemble(
                    m,
                    save_path,
                    remote_dir=target_dir,
                    on_progress=lambda pct, rtt, st: self.after(0, lambda: (
                        self.progress.configure(value=pct),
                        self.status_lbl.configure(text=f"{st} ({pct:.0f}%) | {rtt} ms")
                    ))
                )
                self.after(0, lambda: (
                    self.status_lbl.configure(text="File downloaded and verified successfully."),
                    messagebox.showinfo("Download complete", f"'{m.original_filename}' was restored and verified.")
                ))
            except Exception as e:
                err_msg = str(e)
                self.after(0, lambda msg=err_msg: messagebox.showerror("Transfer error", msg))
            finally:
                self.after(0, lambda: self.btn_cancel.configure(state="disabled"))

        threading.Thread(target=worker, daemon=True).start()

    def delete_selected(self):
        if not self.selected_manifest:
            messagebox.showinfo("Select a file", "Select a file in the main window to delete it.")
            return

        m = self.selected_manifest
        confirmed = messagebox.askyesno(
            "Delete file",
            f"Delete '{m.original_filename}' and all of its stored parts?",
            icon="warning",
        )
        if not confirmed:
            return

        backend = self._get_backend()
        target_dir = self.current_subpath
        prefix = f"{target_dir.strip('/')}/" if target_dir.strip("/") else ""
        chunks_prefix = f"{prefix}{m.chunks_folder}"
        manifest_path = f"{prefix}{m.original_filename}.manifest.json"
        total_steps = len(m.chunks) + 2
        self.progress.configure(value=0)

        def worker():
            completed = 0

            def report_progress(stage: str):
                percent = completed / total_steps * 100
                self.after(0, lambda pct=percent, text=stage: (
                    self.progress.configure(value=pct),
                    self.status_lbl.configure(text=f"{text} ({pct:.0f}%)"),
                ))

            try:
                for chunk in m.chunks:
                    backend.delete_path(f"{chunks_prefix}/{chunk['name']}")
                    completed += 1
                    report_progress(f"Deleting parts for '{m.original_filename}'")

                backend.delete_path(chunks_prefix)
                completed += 1
                report_progress("Removing parts folder")

                backend.delete_path(manifest_path)
                completed += 1
                report_progress("Removing file manifest")
                self.after(0, lambda: (
                    self.status_lbl.configure(text=f"Deleted '{m.original_filename}'."),
                    self.refresh_files(),
                ))
            except Exception as e:
                err_msg = str(e)
                self.after(0, lambda msg=err_msg: (
                    self.status_lbl.configure(text=f"Delete failed: {msg}"),
                    messagebox.showerror("Delete failed", msg),
                ))

        threading.Thread(target=worker, daemon=True).start()

    def _cancel_transfer(self):
        if self.engine:
            self.engine.cancel()
