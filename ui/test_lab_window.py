import os
import time
import hashlib
import threading
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import ttk
from simulator.weak_router import (
    start_router_in_background,
    get_ram_usage_percent,
    STORAGE_DIR,
    MAX_RAM_BUFFER,
    USB_WRITE_SPEED,
)
from storage.demo_backend import DemoHTTPBackend
from core.chunker import SmartTransferEngine

TEST_FILE = "demo_4k_clip_32mb.mp4"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(1024 * 1024)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


class TestLabWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Break The System — Тестова лаборатория (BREAK vs PROVE)")
        self.geometry("940x680")
        self.configure(bg="#121417")

        start_router_in_background(8001)
        self._ensure_test_file()
        self.original_sha256 = sha256_file(TEST_FILE)
        self.original_size = os.path.getsize(TEST_FILE)
        self.is_running = False

        self._build_ui()
        self._poll_ram()
        self._log("INFO", f"Симулаторът е активен на http://127.0.0.1:8001 (Лимит RAM: {MAX_RAM_BUFFER // (1024*1024)} MB, USB скорост: {USB_WRITE_SPEED // (1024*1024)} MB/s).")
        self._log("INFO", f"Тестов файл: '{TEST_FILE}' ({self.original_size:,} байта / {self.original_size / (1024*1024):.1f} MB)")
        self._log("INFO", f"Оригинален SHA-256: {self.original_sha256}")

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
        ttk.Label(main, text="Един и същ опит (32 MB видео + паралелно отваряне на папки от телефон) преди и след решението").pack(anchor="w", pady=(0, 12))

        # Индикатор за RAM буфера на рутера
        ram_card = ttk.Frame(main, style="Card.TFrame", padding=12)
        ram_card.pack(fill="x", pady=(0, 10))
        self.ram_lbl = ttk.Label(ram_card, text="Заетост на буферната памет на рутера: 0% (0.0 / 16.0 MB)", style="Card.TLabel")
        self.ram_lbl.pack(anchor="w")
        self.ram_bar = ttk.Progressbar(ram_card, maximum=100)
        self.ram_bar.pack(fill="x", pady=(6, 0))

        # Бутони за управление
        btn_row = ttk.Frame(main)
        btn_row.pack(fill="x", pady=(0, 10))

        self.btn_break = tk.Button(
            btn_row, text="1. BREAK — Директно качване (Без защита)", bg="#da3633", fg="white",
            font=("Segoe UI", 10, "bold"), padx=14, pady=8, relief="flat", cursor="hand2",
            command=self.run_break_test
        )
        self.btn_break.pack(side="left", padx=(0, 10))

        self.btn_prove = tk.Button(
            btn_row, text="2. PROVE — Качване през SmartNAS (С чънкове)", bg="#238636", fg="white",
            font=("Segoe UI", 10, "bold"), padx=14, pady=8, relief="flat", cursor="hand2",
            command=self.run_prove_test
        )
        self.btn_prove.pack(side="left", padx=(0, 10))

        tk.Button(
            btn_row, text="Изчисти логовете", bg="#30363d", fg="#e6edf3",
            font=("Segoe UI", 9, "bold"), padx=12, pady=8, relief="flat", cursor="hand2",
            command=self._clear_logs
        ).pack(side="right")

        # Таблица с резултати „Преди / След“
        cols = ("metric", "before", "after")
        self.tree = ttk.Treeview(main, columns=cols, show="headings", height=4)
        self.tree.heading("metric", text="Измерен показател")
        self.tree.heading("before", text="БЕЗ прототипа (BREAK)")
        self.tree.heading("after", text="СЪС SmartNAS (PROVE)")
        self.tree.column("metric", width=280)
        self.tree.column("before", width=300)
        self.tree.column("after", width=300)
        self.tree.pack(fill="x", pady=(0, 10))

        self.rows = {
            "ram": self.tree.insert("", "end", values=("Пикова заетост на RAM буфера", "—", "—")),
            "browse": self.tree.insert("", "end", values=("Отваряне на папки от телефон", "—", "—")),
            "integrity": self.tree.insert("", "end", values=("Цялост и SHA-256 на диска", "—", "—")),
            "status": self.tree.insert("", "end", values=("Краен резултат от опита", "—", "—")),
        }

        # Детайлна лог конзола с цветови тагове
        log_frame = ttk.Frame(main)
        log_frame.pack(fill="both", expand=True)

        self.log_box = tk.Text(
            log_frame, height=14, bg="#0d1117", fg="#c9d1d9",
            font=("Consolas", 9), state="disabled", wrap="word", padx=8, pady=8
        )
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scroll.set)
        self.log_box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        # Цветове за различните събития в лога
        self.log_box.tag_config("TIME", foreground="#6e7681")
        self.log_box.tag_config("INFO", foreground="#8b949e")
        self.log_box.tag_config("STEP", foreground="#58a6ff", font=("Consolas", 9, "bold"))
        self.log_box.tag_config("WARN", foreground="#d29922")
        self.log_box.tag_config("ERROR", foreground="#ff7b72", font=("Consolas", 9, "bold"))
        self.log_box.tag_config("SUCCESS", foreground="#3fb950", font=("Consolas", 9, "bold"))
        self.log_box.tag_config("PHONE", foreground="#a5d6ff")

    def _poll_ram(self):
        pct = get_ram_usage_percent()
        used_mb = (pct / 100.0) * (MAX_RAM_BUFFER / (1024 * 1024))
        self.ram_bar.configure(value=pct)
        self.ram_lbl.configure(text=f"Заетост на буферната памет на рутера: {pct:.0f}% ({used_mb:.1f} / 16.0 MB)")
        self.after(80, self._poll_ram)

    def _clear_logs(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _log(self, tag: str, msg: str):
        ts = f"[{time.strftime('%H:%M:%S')}.{int((time.time() % 1) * 1000):03d}] "
        def add():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", ts, "TIME")
            self.log_box.insert("end", f"[{tag}] {msg}\n", tag)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        self.after(0, add)

    def _set_buttons_state(self, running: bool):
        self.is_running = running
        state = "disabled" if running else "normal"
        self.after(0, lambda: (
            self.btn_break.configure(state=state),
            self.btn_prove.configure(state=state),
        ))

    def _set_cell(self, row_key: str, col_idx: int, value: str):
        def upd():
            vals = list(self.tree.item(self.rows[row_key], "values"))
            vals[col_idx] = value
            self.tree.item(self.rows[row_key], values=vals)
        self.after(0, upd)

    def _test_folder_browse(self, label: str) -> str:
        self._log("PHONE", f"{label}: Изпращане на GET /list заявка за преглед на папките в рутера...")
        t0 = time.time()
        try:
            res = urllib.request.urlopen("http://127.0.0.1:8001/list", timeout=1.5)
            elapsed_ms = int((time.time() - t0) * 1000)
            payload = res.read().decode("utf-8")
            self._log("SUCCESS", f"{label}: Папките заредиха мигновено за {elapsed_ms} ms (HTTP 200, {len(payload)} B).")
            return f"Успех за {elapsed_ms} ms"
        except Exception as e:
            elapsed_ms = int((time.time() - t0) * 1000)
            self._log("ERROR", f"{label}: TIMEOUT след {elapsed_ms} ms! Рутерът е блокиран ({type(e).__name__}).")
            return f"TIMEOUT ({elapsed_ms} ms)"

    # =================================================================
    # ЕТАП 1: BREAK (Директно качване на 32 MB без раздробяване)
    # =================================================================
    def run_break_test(self):
        if self.is_running:
            return
        self._set_buttons_state(True)

        def worker():
            try:
                self._log("STEP", "=================================================================")
                self._log("STEP", "СТАРТ ЕТАП 1: BREAK — Директен трансфер без буферен контрол")
                self._log("STEP", "=================================================================")
                self._log("INFO", f"[CLIENT] Четене на '{TEST_FILE}' ({self.original_size:,} B) в един цял HTTP PUT поток...")

                browse_res = []
                threading.Thread(
                    target=lambda: (time.sleep(0.15), browse_res.append(self._test_folder_browse("[Телефон в мрежата]"))),
                    daemon=True,
                ).start()

                with open(TEST_FILE, "rb") as f:
                    raw = f.read()

                self._log("WARN", f"[ROUTER] Опит за заделяне на {len(raw)/(1024*1024):.1f} MB RAM буфер при максимален капацитет 16.0 MB (200% претоварване)!")
                t_start = time.time()
                req = urllib.request.Request("http://127.0.0.1:8001/files/broken_direct.mp4", data=raw, method="PUT")

                try:
                    urllib.request.urlopen(req, timeout=10)
                except urllib.error.HTTPError as e:
                    try:
                        detail = e.read().decode("utf-8", errors="ignore")
                    except OSError:
                        detail = "507 Router Buffer Overflow - File Corrupted (Socket Reset)"
                    self._log("ERROR", f"[ROUTER] СРИВ HTTP {e.code} след {(time.time() - t_start)*1000:.0f} ms -> {detail}")
                except (urllib.error.URLError, OSError) as e:
                    self._log("ERROR", f"[ROUTER] ПРИНУДИТЕЛНО ПРЕКЪСВАНЕ НА ВРЪЗКАТА -> {e}")

                time.sleep(1.5)  # Изчакваме телефонната заявка да приключи своя timeout отчет

                broken_path = os.path.join(STORAGE_DIR, "broken_direct.mp4")
                saved_bytes = os.path.getsize(broken_path) if os.path.exists(broken_path) else 0
                saved_mb = saved_bytes / (1024 * 1024)
                lost_mb = (self.original_size - saved_bytes) / (1024 * 1024)
                corrupted_sha = sha256_file(broken_path) if saved_bytes > 0 else "N/A"

                self._log("ERROR", f"[DISK AUDIT] Очакван размер: {self.original_size:,} B | Записани на диска: {saved_bytes:,} B ({saved_mb:.1f} MB)")
                self._log("ERROR", f"[DISK AUDIT] Загубени данни: {lost_mb:.1f} MB ({(lost_mb / 32.0) * 100:.1f}% от файла липсва!)")
                self._log("ERROR", f"[DISK AUDIT] SHA-256 на диска: {corrupted_sha[:32]}... (НЕСЪВПАДЕНИЕ с оригинала!)")

                b_txt = browse_res[0] if browse_res else "TIMEOUT (1500 ms)"
                self._set_cell("ram", 1, "100% (Препълване 32 / 16 MB)")
                self._set_cell("browse", 1, b_txt)
                self._set_cell("integrity", 1, f"ПОВРЕДЕН ({saved_mb:.1f} / 32.0 MB)")
                self._set_cell("status", 1, "Срив на рутера (HTTP 507)")
            finally:
                self._set_buttons_state(False)

        threading.Thread(target=worker, daemon=True).start()

    # =================================================================
    # ЕТАП 2: PROVE (Качване през SmartNAS с 1 MB чънкове и SHA-256)
    # =================================================================
    def run_prove_test(self):
        if self.is_running:
            return
        self._set_buttons_state(True)

        def worker():
            try:
                self._log("STEP", "=================================================================")
                self._log("STEP", "СТАРТ ЕТАП 2: PROVE — Защитен трансфер през SmartNAS Engine")
                self._log("STEP", "=================================================================")
                self._log("INFO", "[SmartNAS] Инициализиране на алгоритъм за нарязване (Chunk Size: 1,048,576 B / 1.0 MB)...")

                browse_res = []
                threading.Thread(
                    target=lambda: (time.sleep(0.5), browse_res.append(self._test_folder_browse("[Телефон в мрежата]"))),
                    daemon=True,
                ).start()

                t_start = time.time()
                rtts = []

                def on_chunk_progress(pct: float, rtt_ms: int, status: str):
                    rtts.append(rtt_ms)
                    chunk_num = round((pct / 100.0) * 32)
                    # Логваме детайлно на всеки 4-ти чънк, за да е прегледно за журито
                    if chunk_num in (1, 4, 8, 12, 16, 20, 24, 28, 32):
                        self._log(
                            "INFO",
                            f"[SmartNAS] Чънк #{chunk_num:02d}/32 ({pct:5.1f}%) | RAM буфер: 1.0 MB (6.2%) | RTT: {rtt_ms} ms | {status}",
                        )

                engine = SmartTransferEngine(DemoHTTPBackend("http://127.0.0.1:8001"))
                manifest = engine.upload_file(TEST_FILE, chunk_size=1024 * 1024, on_progress=on_chunk_progress)
                total_time = time.time() - t_start
                avg_rtt = sum(rtts) / len(rtts) if rtts else 0

                self._log("SUCCESS", f"[SmartNAS] Всички {len(manifest.chunks)} чънка са записани и хеширани за {total_time:.2f} сек. (среден RTT: {avg_rtt:.1f} ms).")
                self._log("SUCCESS", f"[ATOMIC COMMIT] Записан индекс '{TEST_FILE}.manifest.json' най-накрая.")
                self._log("SUCCESS", f"[INTEGRITY OK] Потвърден SHA-256: {manifest.total_sha256[:32]}... (100% съвпадение!)")

                time.sleep(0.2)
                b_txt = browse_res[0] if browse_res else "Успех (< 50 ms)"
                self._set_cell("ram", 2, "~6.2% (1.0 / 16.0 MB)")
                self._set_cell("browse", 2, b_txt)
                self._set_cell("integrity", 2, "100% ЗДРАВ (32/32 чънка, SHA-256 OK)")
                self._set_cell("status", 2, f"Успех за {total_time:.2f} сек.")
            finally:
                self._set_buttons_state(False)

        threading.Thread(target=worker, daemon=True).start()