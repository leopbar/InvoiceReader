"""
Keeps the original upload and its rendered page images in Supabase Storage so the
review screen can show the document next to the extracted data.

Layout in the private bucket:
    {document_id}/original.{ext}
    {document_id}/page-{n}.png|jpg
    {document_id}/manifest.json   -> {kind, file_type, filename, pages:[{path,width,height}], text}
"""
import json
import logging
import re
import uuid
from typing import Optional

from backend.database import supabase_admin
from backend.file_processor import ProcessedFile

logger = logging.getLogger("invoice_reader.document_store")

BUCKET = "invoice-documents"
SIGNED_URL_TTL = 3600
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_bucket_checked = False


def is_valid_document_id(document_id: Optional[str]) -> bool:
    return bool(document_id and _UUID_RE.match(document_id))


def _storage():
    global _bucket_checked
    if not supabase_admin:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is required to store documents.")
    if not _bucket_checked:
        try:
            names = {b.name for b in supabase_admin.storage.list_buckets()}
            if BUCKET not in names:
                supabase_admin.storage.create_bucket(BUCKET, options={"public": False})
        except Exception as e:
            logger.warning(f"Could not verify/create storage bucket {BUCKET}: {e}")
        _bucket_checked = True
    return supabase_admin.storage.from_(BUCKET)


def store_document(file_bytes: bytes, filename: str, processed: ProcessedFile, content_type: Optional[str] = None) -> str:
    document_id = str(uuid.uuid4())
    bucket = _storage()
    ext = processed["file_type"] or "bin"

    bucket.upload(
        f"{document_id}/original.{ext}", file_bytes,
        {"content-type": content_type or "application/octet-stream"},
    )

    pages_meta = []
    for i, page in enumerate(processed["pages"], start=1):
        suffix = "png" if page["media_type"] == "image/png" else "jpg"
        path = f"{document_id}/page-{i}.{suffix}"
        bucket.upload(path, page["data"], {"content-type": page["media_type"]})
        pages_meta.append({"path": path, "width": page["width"], "height": page["height"]})

    manifest = {
        "kind": processed["kind"],
        "file_type": processed["file_type"],
        "filename": filename,
        "pages": pages_meta,
        "text": processed["text"] if processed["kind"] == "text" else None,
    }
    bucket.upload(
        f"{document_id}/manifest.json", json.dumps(manifest).encode("utf-8"),
        {"content-type": "application/json"},
    )
    return document_id


def get_document_view(document_id: str) -> Optional[dict]:
    """Manifest plus short-lived signed URLs for the page images and the original file."""
    if not is_valid_document_id(document_id):
        return None
    bucket = _storage()
    try:
        manifest = json.loads(bucket.download(f"{document_id}/manifest.json"))
    except Exception as e:
        logger.warning(f"Document {document_id} not found in storage: {e}")
        return None

    def sign(path: str) -> Optional[str]:
        try:
            res = bucket.create_signed_url(path, SIGNED_URL_TTL)
            return res.get("signedURL") or res.get("signedUrl") or res.get("signed_url")
        except Exception as e:
            logger.warning(f"Could not sign {path}: {e}")
            return None

    pages = [{"url": sign(p["path"]), "width": p["width"], "height": p["height"]} for p in manifest.get("pages", [])]
    return {
        "document_id": document_id,
        "kind": manifest.get("kind"),
        "file_type": manifest.get("file_type"),
        "filename": manifest.get("filename"),
        "pages": pages,
        "text": manifest.get("text"),
        "original_url": sign(f"{document_id}/original.{manifest.get('file_type') or 'bin'}"),
    }


def delete_documents(document_ids: list) -> None:
    ids = [d for d in document_ids if is_valid_document_id(d)]
    if not ids:
        return
    bucket = _storage()
    for document_id in ids:
        try:
            files = bucket.list(document_id)
            paths = [f"{document_id}/{f['name']}" for f in files]
            if paths:
                bucket.remove(paths)
        except Exception as e:
            logger.warning(f"Could not delete stored document {document_id}: {e}")
