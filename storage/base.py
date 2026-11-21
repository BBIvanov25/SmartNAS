class StorageBackend:
    def upload_bytes(self, remote_path: str, data: bytes):
        raise NotImplementedError

    def download_bytes(self, remote_path: str) -> bytes:
        raise NotImplementedError

    def list_items(self, subpath: str = "") -> tuple[list[str], list[str]]:
        raise NotImplementedError

    def list_manifests(self, subpath: str = "") -> list[str]:
        _, manifests = self.list_items(subpath)
        return manifests

    def file_size(self, remote_path: str) -> int:
        raise NotImplementedError
