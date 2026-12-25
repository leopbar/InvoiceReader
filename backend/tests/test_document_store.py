"""Stored files and their signed links (backend/document_store.py)."""
from urllib.parse import parse_qs, urlsplit

import pytest

from backend import document_store

PDF = b"%PDF-1.7 original"
PAGE = b"\x89PNG page"
PROCESSED = {
    "kind": "pages", "file_type": "pdf", "text": "",
    "pages": [{"media_type": "image/png", "data": PAGE, "width": 100, "height": 200}],
}


def open_link(link: str, **changes):
    """What the API does with a link, optionally with some of its parts changed."""
    url = urlsplit(link)
    _, _, document_id, filename = url.path.split("/")
    query = parse_qs(url.query)
    parts = {"document_id": document_id, "filename": filename,
             "expires": int(query["expires"][0]), "signature": query["signature"][0], **changes}
    return document_store.find_signed_file(**parts)


@pytest.fixture
def document_id(documents):
    return document_store.store_document(PDF, "nota São.pdf", PROCESSED)


@pytest.fixture
def view(document_id):
    return document_store.get_document_view(document_id)


def test_links_open_the_stored_files(view):
    assert (view["filename"], view["kind"]) == ("nota São.pdf", "pages")
    assert (view["pages"][0]["width"], view["pages"][0]["height"]) == (100, 200)
    path, media_type = open_link(view["original_url"])
    assert (path.read_bytes(), media_type) == (PDF, "application/pdf")
    path, media_type = open_link(view["pages"][0]["url"])
    assert (path.read_bytes(), media_type) == (PAGE, "image/png")


def test_link_expires(view, monkeypatch):
    later = document_store.time.time() + document_store.LINK_TTL_SECONDS + 1
    monkeypatch.setattr(document_store.time, "time", lambda: later)
    assert open_link(view["original_url"]) is None


@pytest.mark.parametrize("changes", [
    {"signature": "0" * 64},
    {"signature": "não-ascii"},
    {"expires": 9999999999},
    {"filename": "page-1.png"},                                  # signed for the original only
    {"filename": "manifest.json"},
    {"filename": "../original.pdf"},
    {"document_id": ".."},
    {"document_id": "0b6d2f0e-6a0b-4e53-9d5c-0f3f1f6f7a11"},
])
def test_changed_link_is_refused(view, changes):
    assert open_link(view["original_url"], **changes) is None


def test_link_signed_with_another_secret_is_refused(view, monkeypatch):
    monkeypatch.setenv("SETTINGS_ENCRYPTION_KEY", "another-secret")
    assert open_link(view["original_url"]) is None


def test_failed_write_leaves_nothing_behind(documents):
    broken = {**PROCESSED, "pages": [{**PROCESSED["pages"][0], "data": None}]}
    with pytest.raises(TypeError):
        document_store.store_document(PDF, "nota.pdf", broken)
    assert list(documents.iterdir()) == []


def test_delete(document_id, documents):
    document_store.delete_documents([document_id, document_id, None, "../.."])
    assert list(documents.iterdir()) == []
    assert document_store.get_document_view(document_id) is None


@pytest.mark.parametrize("document_id", [None, "", "..", "0b6d2f0e-6a0b-4e53-9d5c-0f3f1f6f7a11"])
def test_unknown_document(documents, document_id):
    assert document_store.get_document_view(document_id) is None
