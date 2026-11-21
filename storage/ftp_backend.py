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
        self.base_dir = "/" + base_dir.strip("/") if base_dir.strip("/") else "/"
        self.lock = threading.Lock()
        self._ftp: ftplib.FTP | None = None

    def _new_connection(self) -> ftplib.FTP:
        ftp = ftplib.FTP()
        ftp.encoding = "utf-8"
        ftp.connect(self.host, self.port, timeout=10)
        ftp.login(self.user, self.password)
        ftp.set_pasv(True)
        return ftp

    def _get_ftp(self) -> ftplib.FTP:
        if self._ftp is not None:
            try:
                self._ftp.voidcmd("NOOP")
                return self._ftp
            except Exception:
                try:
                    self._ftp.quit()
                except Exception:
                    pass
                self._ftp = None
        self._ftp = self._new_connection()
        return self._ftp

    def _reset_conn(self):
        if self._ftp is not None:
            try:
                self._ftp.close()
            except Exception:
                pass
            self._ftp = None

    def _full_dir(self, subpath: str = "") -> str:
        clean_sub = subpath.strip("/")
        if self.base_dir == "/":
            return f"/{clean_sub}" if clean_sub else "/"
        return f"{self.base_dir}/{clean_sub}" if clean_sub else self.base_dir

    def _navigate(self, ftp: ftplib.FTP, folder_path: str, create: bool = False):
        ftp.cwd("/")
        for part in folder_path.strip("/").split("/"):
            if not part:
                continue
            try:
                ftp.cwd(part)
            except ftplib.error_perm:
                if create:
                    ftp.mkd(part)
                    ftp.cwd(part)
                else:
                    raise

    def list_items(self, subpath: str = "") -> tuple[list[str], list[str]]:
        with self.lock:
            target = self._full_dir(subpath)
            for attempt in range(2):
                try:
                    ftp = self._get_ftp()
                    self._navigate(ftp, target, create=False)
                    lines: list[str] = []
                    try:
                        ftp.retrlines("LIST", lines.append)
                    except ftplib.error_perm as e:
                        if "550" in str(e):
                            return [], []
                        raise

                    folders: list[str] = []
                    manifests: list[str] = []

                    for line in lines:
                        name = ""
                        is_dir = False
                        if "<DIR>" in line:
                            is_dir = True
                            name = line.split("<DIR>", 1)[1].strip()
                        else:
                            parts = line.split(None, 8)
                            if len(parts) >= 9:
                                name = parts[8].strip()
                                is_dir = line.startswith("d") or line.startswith("l")

                        if not name or name in (".", "..") or name.endswith(".chunks"):
                            continue
                        if is_dir:
                            folders.append(name)
                        elif name.endswith(".manifest.json"):
                            manifests.append(name)

                    return sorted(folders, key=str.lower), sorted(manifests, key=str.lower)
                except Exception:
                    self._reset_conn()
                    if attempt == 1:
                        raise
            return [], []

    def upload_bytes(self, remote_path: str, data: bytes):
        with self.lock:
            full_path = f"{self._full_dir()}/{remote_path.lstrip('/')}".replace("//", "/")
            parts = full_path.strip("/").split("/")
            folder = "/".join(parts[:-1])
            filename = parts[-1]

            for attempt in range(2):
                try:
                    ftp = self._get_ftp()
                    self._navigate(ftp, folder, create=True)
                    ftp.storbinary(f"STOR {filename}", io.BytesIO(data))
                    return
                except Exception:
                    self._reset_conn()
                    if attempt == 1:
                        raise

    def download_bytes(self, remote_path: str) -> bytes:
        with self.lock:
            full_path = f"{self._full_dir()}/{remote_path.lstrip('/')}".replace("//", "/")
            parts = full_path.strip("/").split("/")
            folder = "/".join(parts[:-1])
            filename = parts[-1]

            for attempt in range(2):
                try:
                    ftp = self._get_ftp()
                    self._navigate(ftp, folder, create=False)
                    buf = io.BytesIO()
                    ftp.retrbinary(f"RETR {filename}", buf.write)
                    return buf.getvalue()
                except Exception:
                    self._reset_conn()
                    if attempt == 1:
                        raise
            return b""

    def file_size(self, remote_path: str) -> int:
        with self.lock:
            full_path = f"{self._full_dir()}/{remote_path.lstrip('/')}".replace("//", "/")
            parts = full_path.strip("/").split("/")
            folder = "/".join(parts[:-1])
            filename = parts[-1]
            try:
                ftp = self._get_ftp()
                self._navigate(ftp, folder, create=False)
                ftp.voidcmd("TYPE I")
                sz = ftp.size(filename)
                return sz if sz is not None else -1
            except Exception:
                return -1