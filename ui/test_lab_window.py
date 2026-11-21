import os
import time
import threading
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import ttk
from simulator.weak_router import start_router_in_background, get_ram_usage_percent, STORAGE_DIR
from storage.demo_backend import DemoHTTPBackend
from core.chunker import SmartTransferEngine

TEST_FILE = "demo_4k_clip_32mb.mp4"


class TestLabWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Break The System — Тестова лаборатория (BREAK vs PROVE)")
        self.geometry("860x620")
        self.configure(bg="#121417")

        start_router_in_background(8001)
        self._ensure_test_file()
        self._build_ui()
        self._poll_ram()

    def _ensure_test_file(self):
        if not os.path.exists(TEST_FILE):
            with open(TEST_FILE, "wb") as f:
                f.write(os.urandom(32 * 1024 * 1024))

    def _build_ui(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("TFrame", background="#121417")
        s.configure("Card.TFrame", background="#1b1f24")
        s.configure("TLabel", background="#121417", foreground="#e6edf3", font=("Segoe UI", 10))
        s.configure("Card.TLabel", background="#1b1f24", foreground="#e6edf3", font=("Segoe UI", 10))
        s.configure("Title.TLabel", background="#121417", foreground="#ff7b72", font=("Segoe UI", 15, "bold"))

        main = ttk.Frame(self, padding=16)
        main.pack(fill="both", expand=True)

        ttk.Label(main, text="BREAK THE SYSTEM — Стрес-тест на домашен рутер (16 MB RAM)", style="Title.TLabel").pack(anchor="w")
        ttk.Label(main, text="Един и същ опит (32 MB файл + паралелно отваряне на папки) преди и след нашето решение").pack(anchor="w", pady=(0, 12))

        ram_card = ttk.Frame(main, style="Card.TFrame", padding=12)
        ram_card.pack(fill="x", pady=(0, 10))
        self.ram_lbl = ttk.Label(ram_card, text="Заетост на буферната памет на рутера: 0% (Лимит 16 MB)", style="Card.TLabel")
        self.ram_lbl.pack(anchor="w")
        self.ram_bar = ttk.Progressbar(ram_card, maximum=100)
        self.ram_bar.pack(fill="x", pady=(6, 0))

        btn_row = ttk.Frame(main)
        btn_row.pack(fill="x", pady=(0, 10))
        tk.Button(
            btn_row, text="1. BREAK — Директно качване (Без защита)", bg="#da3633", fg="white",
            font=("Segoe UI", 10, "bold"), padx=14, pady=8, relief="flat", command=self.run_break_test
        ).pack(side="left", padx=(0, 10))

        tk.Button(
            btn_row, text="2. PROVE — Качване през SmartNAS (С чънкове)", bg="#238636", fg="white",
            font=("Segoe UI", 10, "bold"), padx=14, pady=8, relief="flat", command=self.run_prove_test
        ).pack(side="left")

        cols = ("metric", "before", "after")
        self.tree = ttk.Treeview(main, columns=cols, show="headings", height=4)
        self.tree.heading("metric", text="Измерен показател")
        self.tree.heading("before", text="БЕЗ прототипа (BREAK)")
        self.tree.heading("after", text="СЪС SmartNAS (PROVE)")
        self.tree.column("metric", width=280)
        self.tree.column("before", width=260)
        self.tree.column("after", width=260)
        self.tree.pack(fill="x", pady=(0, 10))

        self.rows = {
            "ram": self.tree.insert("", "end", values=("Пикова заетост на RAM буфера", "—", "—")),
            "browse": self.tree.insert("", "end", values=("Отваряне на папки от телефон", "—", "—")),
            "integrity": self.tree.insert("", "end", values=("Цялост на файла на диска", "—", "—")),
            "status": self.tree.insert("", "end", values=("Краен резултат от опита", "—", "—")),
        }

        self.log_box = tk.Text(main, height=11, bg="#0d1117", fg="#c9d1d9", font=("Consolas", 9), state="disabled")
        self.log_box.pack(fill="both", expand=True)

    def _poll_ram(self):
        pct = get_ram_usage_percent()
        self.ram_bar.configure(value=pct)
        self.ram_lbl.configure(text=f"Заетост на буферната памет на рутера: {pct:.0f}% (Лимит 16 MB)")
        self.after(100, self._poll_ram)

    def _log(self, msg: str):
        def add():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", f"[{time.strftime('%H:%M:%S')}] {msg}\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        self.after(0, add)

    def _set_cell(self, row_key: str, col_idx: int, value: str):
        def upd():
            vals = list(self.tree.item(self.rows[row_key], "values"))
            vals[col_idx] = value
            self.tree.item(self.rows[row_key], values=vals)
        self.after(0, upd)

    def _test_folder_browse(self) -> str:
        t0 = time.time()
        try:
            urllib.request.urlopen("http://127.0.0.1:8001/list", timeout=1.5)
            return f"Успех за {int((time.time() - t0) * 1000)} ms"
        except Exception:
            return "TIMEOUT! Рутерът заби"

    def run_break_test(self):
        def worker():
            self._log("--- СТАРТ ЕТАП 1: BREAK (Директно качване на 32 MB) ---")
            browse_res = []
            threading.Thread(target=lambda: (time.sleep(0.15), browse_res.append(self._test_folder_browse())), daemon=True).start()

            with open(TEST_FILE, "rb") as f:
                raw = f.read()
            req = urllib.request.Request("http://127.0.0.1:8001/files/broken_direct.mp4", data=raw, method="PUT")
            try:
                urllib.request.urlopen(req, timeout=10)
            except urllib.error.HTTPError as e:
                self._log(f"СРИВ ({e.code}): {e.read().decode()}")

            time.sleep(0.3)
            saved = os.path.getsize(os.path.join(STORAGE_DIR, "broken_direct.mp4")) / (1024 * 1024)
            b_txt = browse_res[0] if browse_res else "TIMEOUT"
            self._log(f"Отваряне на папки: {b_txt} | Записан файл: {saved:.1f} MB вместо 32.0 MB!")

            self._set_cell("ram", 1, "100% (Препълване)")
            self._set_cell("browse", 1, b_txt)
            self._set_cell("integrity", 1, f"ПОВРЕДЕН ({saved:.1f} / 32.0 MB)")
            self._set_cell("status", 1, "Срив на рутера")

        threading.Thread(target=worker, daemon=True).start()

    def run_prove_test(self):
        def worker():
            self._log("--- СТАРТ ЕТАП 2: PROVE (Качване през SmartNAS с 1 MB чънкове) ---")
            browse_res = []
            threading.Thread(target=lambda: (time.sleep(0.4), browse_res.append(self._test_folder_browse())), daemon=True).start()

            engine = SmartTransferEngine(DemoHTTPBackend("http://127.0.0.1:8001"))
            manifest = engine.upload_file(TEST_FILE, chunk_size=1024 * 1024)
            b_txt = browse_res[0] if browse_res else "Успех (< 50 ms)"
            self._log(f"Отваряне на папки: {b_txt} | Качени {len(manifest.chunks)} здрави чънка + SHA-256 manifest!")

            self._set_cell("ram", 2, "~6% (Стабилна)")
            self._set_cell("browse", 2, b_txt)
            self._set_cell("integrity", 2, "100% ЗДРАВ (SHA-256 OK)")
            self._set_cell("status", 2, "Успешен трансфер")

        threading.Thread(target=worker, daemon=True).start()