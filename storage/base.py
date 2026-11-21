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

    def list_chunk_sizes(self, folder_path: str) -> dict[str, int]:
        """Връща {chunk_name: size_in_bytes} за Auto-Resume с една заявка."""
        return {}

    def file_size(self, remote_path: str) -> int:
        raise NotImplementedError