import os
import json
import time
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

STORAGE_DIR = "./router_usb_disk"
MAX_RAM_BUFFER = 16 * 1024 * 1024  # 16 MB лимит на рутера
USB_WRITE_SPEED = 8 * 1024 * 1024  # 8 MB/s скорост на USB диска

os.makedirs(STORAGE_DIR, exist_ok=True)
ram_lock = threading.Lock()
current_ram_used = 0


def get_ram_usage_percent() -> float:
    return min(100.0, (current_ram_used / MAX_RAM_BUFFER) * 100.0)


class WeakRouterHandler(BaseHTTPRequestHandler):
    def _safe_path(self, url_path: str):
        rel = url_path[len("/files/"):].lstrip("/")
        full = os.path.abspath(os.path.join(STORAGE_DIR, rel))
        return full if full.startswith(os.path.abspath(STORAGE_DIR)) else None

    def do_GET(self):
        if self.path == "/list":
            if current_ram_used > MAX_RAM_BUFFER * 0.65:
                time.sleep(3.5)
            files = []
            for root, _, filenames in os.walk(STORAGE_DIR):
                for f in filenames:
                    files.append(os.path.relpath(os.path.join(root, f), STORAGE_DIR))
            body = json.dumps({"files": files}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path.startswith("/files/"):
            fp = self._safe_path(self.path)
            if not fp or not os.path.exists(fp):
                self.send_error(404)
                return
            with open(fp, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    def do_PUT(self):
        global current_ram_used
        if not self.path.startswith("/files/"):
            self.send_error(400)
            return

        length = int(self.headers.get("Content-Length", 0))
        fp = self._safe_path(self.path)
        os.makedirs(os.path.dirname(fp), exist_ok=True)

        with ram_lock:
            current_ram_used += length
            overloaded = current_ram_used > MAX_RAM_BUFFER

        try:
            if overloaded:
                corrupted = self.rfile.read(MAX_RAM_BUFFER // 4)
                with open(fp, "wb") as f:
                    f.write(corrupted)
                time.sleep(0.6)
                self.send_response(507)
                self.end_headers()
                self.wfile.write(b"507 Router Buffer Overflow - File Corrupted")
                return

            data = self.rfile.read(length)
            time.sleep(len(data) / USB_WRITE_SPEED)
            with open(fp, "wb") as f:
                f.write(data)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
        finally:
            with ram_lock:
                current_ram_used = max(0, current_ram_used - length)

    def log_message(self, format, *args):
        pass


def start_router_in_background(port: int = 8001):
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), WeakRouterHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server
    except OSError:
        return None


if __name__ == "__main__":
    print("Слабият рутер работи самостоятелно на http://127.0.0.1:8001")
    ThreadingHTTPServer(("127.0.0.1", 8001), WeakRouterHandler).serve_forever()