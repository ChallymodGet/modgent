"""
Where uploaded CVs live. Local mode keeps them in a folder on disk; hosted
mode keeps them in a private Vercel Blob store, since function disks are
temporary. The rest of the app stores the returned reference in
Profile.cv_path and never touches files directly.
"""
import tempfile
import uuid
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import ContextManager, Iterator, Protocol

from src.api.config import settings


class CvStore(Protocol):
    def save(self, user_id: str, data: bytes) -> str:
        """Stores a PDF and returns its reference."""

    def delete(self, ref: str) -> None:
        """Removes a stored CV. Missing files are ignored."""

    def exists(self, ref: str) -> bool:
        ...

    def local_path(self, ref: str) -> ContextManager[Path]:
        """A readable path for the duration of a `with` block (for PDF parsing)."""


class LocalCvStore:
    def __init__(self, folder: str):
        self.folder = Path(folder)

    def save(self, user_id: str, data: bytes) -> str:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"cv_{uuid.uuid4().hex}.pdf"
        path.write_bytes(data)
        return str(path)

    def delete(self, ref: str) -> None:
        try:
            Path(ref).unlink(missing_ok=True)
        except OSError:
            pass

    def exists(self, ref: str) -> bool:
        return bool(ref) and Path(ref).is_file()

    @contextmanager
    def local_path(self, ref: str) -> Iterator[Path]:
        yield Path(ref)


class BlobCvStore:
    """Private Vercel Blob. Credentials come from the connected store's env vars."""

    def save(self, user_id: str, data: bytes) -> str:
        from vercel.blob.sync import put_blob

        # The user id is in the path so one user's files are easy to find and delete.
        result = put_blob(
            f"cv/{user_id}/{uuid.uuid4().hex}.pdf",
            data,
            access="private",
            content_type="application/pdf",
        )
        return result.pathname

    def delete(self, ref: str) -> None:
        from vercel.blob.sync import BlobNotFoundError, delete_blob

        if not ref:
            return
        try:
            delete_blob(ref)
        except BlobNotFoundError:
            pass

    def exists(self, ref: str) -> bool:
        # The reference is only saved after a successful upload, so trust it
        # rather than paying a network round trip on every profile read.
        return bool(ref)

    @contextmanager
    def local_path(self, ref: str) -> Iterator[Path]:
        from vercel.blob.sync import get_blob

        body = get_blob(ref, access="private").body
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cv.pdf"
            path.write_bytes(body)
            yield path


@lru_cache(maxsize=1)
def cv_store() -> CvStore:
    if settings.cv_storage == "blob":
        return BlobCvStore()
    return LocalCvStore(settings.uploads_dir)
