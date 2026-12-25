"""
Keeps the original upload and its rendered page images on disk so the review screen can
show the document next to the extracted data.

Layout under DOCUMENTS_DIR (a Docker volume in production):
    {document_id}/original.{ext}
    {document_id}/page-{n}.png|jpg
    {document_id}/manifest.json   -> {kind, file_type, filename, pages:[{path,width,height}], text}

The browser loads the files through links that are signed and expire after an hour.
"""
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import List, Optional, Tuple

from backend.file_processor import ProcessedFile
from backend.settings_service import app_secret

logger = logging.getLogger("invoice_reader.document_store")

LINK_TTL_SECONDS = 3600
_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_FILE_RE = re.compile(r"(?:original|page-\d+)\.([a-z0-9]+)")

# Files are served from the app's own address, so the type comes from this list and never
# from the upload: a browser must not run anything a user sent.
_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "txt": "text/plain; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def documents_dir() -> Path:
    default = Path(__file__).resolve().parent.parent / "data" / "documents"
    return Path(os.environ.get("DOCUMENTS_DIR") or default)


def is_valid_document_id(document_id: Optional[str]) -> bool:
    return bool(document_id and _UUID_RE.fullmatch(document_id))


def store_document(file_bytes: bytes, filename: str, processed: ProcessedFile) -> str:
    document_id = str(uuid.uuid4())
    root = documents_dir()
    # Built in a side folder and renamed at the end, so a document is either complete or absent.
    partial = root / f".{document_id}.partial"
    partial.mkdir(parents=True)
    try:
        (partial / f"original.{processed['file_type']}").write_bytes(file_bytes)

        pages_meta = []
        for i, page in enumerate(processed["pages"], start=1):
            name = f"page-{i}.{'png' if page['media_type'] == 'image/png' else 'jpg'}"
            (partial / name).write_bytes(page["data"])
            pages_meta.append({"path": f"{document_id}/{name}", "width": page["width"], "height": page["height"]})

        manifest = {
            "kind": processed["kind"],
            "file_type": processed["file_type"],
            "filename": filename,
            "pages": pages_meta,
            "text": processed["text"] if processed["kind"] == "text" else None,
        }
        (partial / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        partial.rename(root / document_id)
    except Exception:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return document_id


# ─── Signed links ─────────────────────────────────────────────────────────────

def _signature(name: str, expires: int) -> str:
    key = hashlib.sha256(f"document-links:{app_secret()}".encode("utf-8")).digest()
    return hmac.new(key, f"{name}:{expires}".encode("utf-8"), hashlib.sha256).hexdigest()


def _signed_link(name: str) -> str:
    """Link relative to the API root; the frontend puts its API address in front."""
    expires = int(time.time()) + LINK_TTL_SECONDS
    return f"/documents/{name}?expires={expires}&signature={_signature(name, expires)}"


def find_signed_file(document_id: str, filename: str, expires: int, signature: str) -> Optional[Tuple[Path, str]]:
    """(path, media type) of a stored file, or None if the link is wrong, expired or points nowhere."""
    file_match = _FILE_RE.fullmatch(filename)
    if not file_match or not is_valid_document_id(document_id) or expires < time.time():
        return None
    expected = _signature(f"{document_id}/{filename}", expires)
    if not hmac.compare_digest(expected.encode("utf-8"), signature.encode("utf-8")):
        return None
    path = documents_dir() / document_id / filename
    media_type = _MEDIA_TYPES.get(file_match.group(1))
    return (path, media_type) if media_type and path.is_file() else None


def get_document_view(document_id: Optional[str]) -> Optional[dict]:
    """Manifest plus signed links to the page images and the original file."""
    if not is_valid_document_id(document_id):
        return None
    try:
        manifest = json.loads((documents_dir() / document_id / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        logger.warning(f"Document {document_id} is not available: {e}")
        return None

    return {
        "document_id": document_id,
        "kind": manifest.get("kind"),
        "file_type": manifest.get("file_type"),
        "filename": manifest.get("filename"),
        "pages": [
            {"url": _signed_link(p["path"]), "width": p["width"], "height": p["height"]}
            for p in manifest.get("pages", [])
        ],
        "text": manifest.get("text"),
        "original_url": _signed_link(f"{document_id}/original.{manifest.get('file_type')}"),
    }


def delete_documents(document_ids: List[Optional[str]]) -> None:
    for document_id in document_ids:
        if not is_valid_document_id(document_id):
            continue
        try:
            shutil.rmtree(documents_dir() / document_id)
        except FileNotFoundError:
            pass
        except OSError as e:
            logger.warning(f"Could not delete stored document {document_id}: {e}")
