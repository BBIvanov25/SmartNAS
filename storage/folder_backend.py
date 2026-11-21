import os
from storage.base import StorageBackend


class FolderStorageBackend(StorageBackend):
    def __init__(self, root_folder: str):
        self.root_folder = root_folder
        os.makedirs(self.root_folder, exist_ok=True)

    def _full(self, remote_path: str) -> str:
        return os.path.join(self.root_folder, *remote_path.strip("/").split("/"))

    def upload_bytes(self, remote_path: str, data: bytes):
        full = self._full(remote_path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(data)

    def download_bytes(self, remote_path: str) -> bytes:
        with open(self._full(remote_path), "rb") as f:
            return f.read()

    def list_manifests(self) -> list:
        return [f for f in os.listdir(self.root_folder) if f.endswith(".manifest.json")]

    def file_size(self, remote_path: str) -> int:
        full = self._full(remote_path)
        return os.path.getsize(full) if os.path.exists(full) else -1