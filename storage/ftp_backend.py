import os
import io
import ftplib
import threading
from storage.base import StorageBackend


class FTPStorageBackend(StorageBackend):
    def __init__(self, host: str, port: int, user: str, password: str, base_dir: str = "/"):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.base_dir = base_dir.rstrip("/") or "/"
        self.lock = threading.Lock()

    def _connect(self) -> ftplib.FTP:
        ftp = ftplib.FTP()
        ftp.connect(self.host, self.port, timeout=10)
        ftp.login(self.user, self.password)
        if self.base_dir != "/":
            ftp.cwd(self.base_dir)
        return ftp

    def _ensure_dir(self, ftp: ftplib.FTP, folder: str):
        for part in folder.split("/"):
            if not part:
                continue
            try:
                ftp.cwd(part)
            except ftplib.error_perm:
                ftp.mkd(part)
                ftp.cwd(part)

    def upload_bytes(self, remote_path: str, data: bytes):
        with self.lock:
            ftp = self._connect()
            try:
                parts = remote_path.strip("/").split("/")
                self._ensure_dir(ftp, "/".join(parts[:-1]))
                ftp.storbinary(f"STOR {parts[-1]}", io.BytesIO(data))
            finally:
                ftp.quit()

    def download_bytes(self, remote_path: str) -> bytes:
        with self.lock:
            ftp = self._connect()
            try:
                buf = io.BytesIO()
                ftp.retrbinary(f"RETR {remote_path.lstrip('/')}", buf.write)
                return buf.getvalue()
            finally:
                ftp.quit()

    def list_manifests(self) -> list:
        with self.lock:
            ftp = self._connect()
            try:
                return [os.path.basename(i) for i in ftp.nlst() if i.endswith(".manifest.json")]
            finally:
                ftp.quit()

    def file_size(self, remote_path: str) -> int:
        with self.lock:
            ftp = self._connect()
            try:
                ftp.voidcmd("TYPE I")
                sz = ftp.size(remote_path.lstrip("/"))
                return sz if sz is not None else -1
            except Exception:
                return -1
            finally:
                ftp.quit()