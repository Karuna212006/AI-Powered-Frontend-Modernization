import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings


@dataclass(frozen=True)
class StoredArtifact:
    object_key: str
    sha256: str
    byte_size: int
    content_type: str


class ArtifactStorageService:
    """Stores diffs, logs, reports, and screenshots outside PostgreSQL using content keys."""

    def __init__(self, artifact_root: str | Path | None = None) -> None:
        root = artifact_root or get_settings().artifact_root
        self._root = Path(root).resolve()

    def put_bytes(
        self,
        *,
        organization_id: uuid.UUID,
        project_id: uuid.UUID,
        change_request_id: uuid.UUID,
        filename: str,
        data: bytes,
        content_type: str = "text/plain; charset=utf-8",
    ) -> StoredArtifact:
        safe_name = Path(filename).name
        object_key = f"{organization_id}/{project_id}/{change_request_id}/{uuid.uuid4().hex[:8]}_{safe_name}"
        target = (self._root / object_key).resolve()
        if not target.is_relative_to(self._root):
            raise ValueError("Invalid artifact path")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        return StoredArtifact(
            object_key=object_key,
            sha256=digest,
            byte_size=len(data),
            content_type=content_type,
        )

    def get_bytes(self, object_key: str) -> bytes:
        target = (self._root / object_key).resolve()
        if not target.is_relative_to(self._root) or not target.is_file():
            raise FileNotFoundError(f"Artifact not found: {object_key}")
        return target.read_bytes()
