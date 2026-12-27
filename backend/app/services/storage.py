"""Content-addressed local storage for immutable raw documents (SHA-256 keyed)."""

import mimetypes
from pathlib import Path

from app.collectors.base import compute_content_hash


def _guess_extension(content_type: str | None) -> str:
    if not content_type:
        return ".bin"
    clean_ct = content_type.split(";", 1)[0].strip().lower()
    mapping = {
        "application/pdf": ".pdf",
        "application/json": ".json",
        "text/html": ".html",
        "text/plain": ".txt",
        "application/xml": ".xml",
        "text/xml": ".xml",
    }
    if clean_ct in mapping:
        return mapping[clean_ct]
    return mimetypes.guess_extension(clean_ct) or ".bin"


class ContentAddressedStorage:
    """Stores raw bytes immutably on disk keyed by SHA-256 digest."""

    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir)

    def path_for_hash(self, content_hash: str, content_type: str | None = None) -> Path:
        ext = _guess_extension(content_type)
        prefix = content_hash[:2]
        return self.base_dir / prefix / f"{content_hash}{ext}"

    def save_bytes(
        self, data: bytes, *, content_type: str | None = None, content_hash: str | None = None
    ) -> tuple[str, str, int]:
        """Persist bytes once per SHA-256 hash. Returns (hash, storage_uri, byte_size)."""
        digest = content_hash or compute_content_hash(data)
        target = self.path_for_hash(digest, content_type)
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return digest, str(target.resolve()), len(data)

