"""Saving and reading invoices (backend/invoice_store.py)."""
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import psycopg
import pytest

from backend import invoice_store
from backend.database import connection

DOCUMENT_ID = "0b6d2f0e-6a0b-4e53-9d5c-0f3f1f6f7a11"


@pytest.fixture
def invoice(db, valid_invoice_data):
    return {
        **valid_invoice_data,
        "field_locations": [{"field": "total_amount", "page": 1}],
        "warnings": ["check the tax"],
        "metadata": {"original_filename": "nota.pdf", "file_type": "pdf", "document_id": DOCUMENT_ID,
                     "model_used": "claude-opus-5-5"},
    }


def count(table: str) -> int:
    with connection() as conn:
        return conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def test_what_is_saved_can_be_read_back(invoice):
    saved = invoice_store.get_invoice(UUID(invoice_store.save_invoice(invoice)))
    assert saved["suppliers"]["name"] == "Acme Corp"
    assert (saved["invoice_date"], saved["total_amount"]) == (date(2024, 3, 15), Decimal("540.00"))
    assert (saved["document_id"], saved["model_used"]) == (DOCUMENT_ID, "claude-opus-5-5")
    assert saved["field_locations"] == invoice["field_locations"]
    assert saved["warnings"] == ["check the tax"]
    assert saved["extracted_data"] == {k: v for k, v in invoice.items() if k != "metadata"}
    assert [(i["description"], i["quantity"]) for i in saved["items"]] == [("Widget A", 10), ("Widget B", 5)]
    assert {a["address_type"]: a["company_name"] for a in saved["addresses"]} == {
        "bill_to": "Client LLC", "ship_to": "Client Warehouse"}


def test_list_has_supplier_and_addresses_but_not_the_large_columns(invoice):
    invoice_store.save_invoice(invoice)
    (row,) = invoice_store.list_invoices()
    assert row["suppliers"]["tax_id"] == "12-3456789"
    assert len(row["invoice_addresses"]) == 2
    assert not {"extracted_data", "field_locations", "raw_extracted_text"} & row.keys()


def test_invoice_without_supplier_addresses_or_metadata(db, empty_invoice_data):
    invoice_store.save_invoice(empty_invoice_data)
    (row,) = invoice_store.list_invoices()
    assert (row["suppliers"], row["invoice_addresses"], row["document_id"]) == (None, [], None)


def test_a_known_supplier_is_reused(invoice):
    invoice_store.save_invoice(invoice)
    invoice_store.save_invoice(invoice)
    assert (count("invoices"), count("suppliers")) == (2, 1)


def test_nothing_is_saved_when_one_row_fails(invoice):
    invoice["line_items"][1]["quantity"] = "not a number"
    with pytest.raises(psycopg.DataError):
        invoice_store.save_invoice(invoice)
    assert [count(t) for t in ("suppliers", "invoices", "invoice_items")] == [0, 0, 0]


def test_document_id_from_the_client_is_checked(invoice):
    invoice["metadata"]["document_id"] = "../../etc"
    invoice_store.save_invoice(invoice)
    assert invoice_store.list_invoices()[0]["document_id"] is None


def test_delete_returns_the_documents_to_remove(invoice):
    first = UUID(invoice_store.save_invoice(invoice))
    kept = invoice_store.save_invoice(invoice)
    assert invoice_store.delete_invoices([first, uuid4()]) == [DOCUMENT_ID]
    assert [str(r["id"]) for r in invoice_store.list_invoices()] == [kept]
    assert (count("invoice_items"), count("invoice_addresses")) == (2, 2)


def test_unknown_invoice(db):
    assert invoice_store.get_invoice(uuid4()) is None
