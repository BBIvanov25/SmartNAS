import os
import json
import urllib.parse
import urllib.request
from storage.base import StorageBackend


class DemoHTTPBackend(StorageBackend):
    def __init__(self, base_url: str = "http://127.0.0.1:8001"):
        self.base_url = base_url.rstrip("/")

    def _file_url(self, remote_path: str) -> str:
        encoded = urllib.parse.quote(remote_path.lstrip("/"), safe="/")
        return f"{self.base_url}/files/{encoded}"

    def upload_bytes(self, remote_path: str, data: bytes):
        req = urllib.request.Request(self._file_url(remote_path), data=data, method="PUT")
        urllib.request.urlopen(req, timeout=15)

    def download_bytes(self, remote_path: str) -> bytes:
        return urllib.request.urlopen(self._file_url(remote_path), timeout=15).read()

    def list_manifests(self) -> list:
        raw = urllib.request.urlopen(f"{self.base_url}/list", timeout=5).read()
        files = json.loads(raw.decode("utf-8")).get("files", [])
        return [os.path.basename(f) for f in files if f.endswith(".manifest.json")]

    def file_size(self, remote_path: str) -> int:
        try:
            return len(self.download_bytes(remote_path))
        except Exception:
            return -1