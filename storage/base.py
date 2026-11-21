class StorageBackend:
    def upload_bytes(self, remote_path: str, data: bytes):
        raise NotImplementedError

    def download_bytes(self, remote_path: str) -> bytes:
        raise NotImplementedError

    def list_manifests(self) -> list:
        raise NotImplementedError

    def file_size(self, remote_path: str) -> int:
        raise NotImplementedError