"""Saved invoices: the relational rows plus the JSON snapshot used by the review screen."""
from typing import List, Optional
from uuid import UUID

from psycopg import Connection, sql
from psycopg.types.json import Jsonb

from backend.database import connection
from backend.document_store import is_valid_document_id

SUPPLIER_FIELDS = ["name", "address", "email", "phone", "tax_id"]
ITEM_FIELDS = ["description", "item_code", "quantity", "unit", "unit_price", "total_price", "tax_rate"]
ADDRESS_FIELDS = ["company_name", "address_line", "city", "state", "zip_code", "country"]


def _insert(conn: Connection, table: str, record: dict) -> UUID:
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(column) for column in record),
        sql.SQL(", ").join(sql.Placeholder() for _ in record),
    )
    return conn.execute(query, list(record.values())).fetchone()["id"]


def _supplier_id(conn: Connection, supplier: dict) -> Optional[UUID]:
    if not supplier.get("name"):
        return None
    row = conn.execute(
        "SELECT id FROM suppliers WHERE name = %s ORDER BY created_at LIMIT 1", (supplier["name"],)
    ).fetchone()
    return row["id"] if row else _insert(conn, "suppliers", {f: supplier.get(f) for f in SUPPLIER_FIELDS})


def save_invoice(data: dict) -> str:
    """Store one extraction. Every row is written in the same transaction, so nothing is saved by halves."""
    info = data.get("invoice_info") or {}
    totals = data.get("totals") or {}
    metadata = data.get("metadata") or {}
    document_id = metadata.get("document_id")

    with connection() as conn:
        invoice_id = _insert(conn, "invoices", {
            "supplier_id": _supplier_id(conn, data.get("supplier") or {}),
            "invoice_number": info.get("invoice_number"),
            "invoice_date": info.get("invoice_date"),
            "due_date": info.get("due_date"),
            "currency": info.get("currency") or "USD",
            "payment_terms": info.get("payment_terms"),
            "purchase_order": info.get("purchase_order"),
            "subtotal": totals.get("subtotal"),
            "tax_amount": totals.get("tax_amount"),
            "discount": totals.get("discount"),
            "shipping": totals.get("shipping"),
            "total_amount": totals.get("total_amount"),
            "amount_due": totals.get("amount_due"),
            "notes": data.get("notes"),
            "original_filename": metadata.get("original_filename"),
            "file_type": metadata.get("file_type"),
            "model_used": metadata.get("model_used"),
            "document_id": document_id if is_valid_document_id(document_id) else None,
            "field_locations": Jsonb(data.get("field_locations") or []),
            "warnings": Jsonb(data.get("warnings") or []),
            "extracted_data": Jsonb({k: v for k, v in data.items() if k != "metadata"}),
        })
        for position, item in enumerate(data.get("line_items") or []):
            _insert(conn, "invoice_items",
                    {"invoice_id": invoice_id, "position": position, **{f: item.get(f) for f in ITEM_FIELDS}})
        for address_type in ("bill_to", "ship_to"):
            address = data.get(address_type) or {}
            if any(address.values()):
                _insert(conn, "invoice_addresses",
                        {"invoice_id": invoice_id, "address_type": address_type,
                         **{f: address.get(f) for f in ADDRESS_FIELDS}})
    return str(invoice_id)


def list_invoices() -> List[dict]:
    """Rows for the history table. The large JSON columns are left out; get_invoice returns them."""
    with connection() as conn:
        return conn.execute(
            """
            SELECT i.id, i.supplier_id, i.invoice_number, i.invoice_date, i.due_date, i.currency,
                   i.subtotal, i.tax_amount, i.discount, i.shipping, i.total_amount, i.amount_due,
                   i.payment_terms, i.purchase_order, i.notes, i.original_filename, i.file_type,
                   i.status, i.model_used, i.document_id, i.created_at,
                   to_jsonb(s) AS suppliers,
                   COALESCE((SELECT jsonb_agg(to_jsonb(a)) FROM invoice_addresses a WHERE a.invoice_id = i.id),
                            '[]') AS invoice_addresses
            FROM invoices i
            LEFT JOIN suppliers s ON s.id = i.supplier_id
            ORDER BY i.created_at, i.id
            """
        ).fetchall()


def get_invoice(invoice_id: UUID) -> Optional[dict]:
    with connection() as conn:
        invoice = conn.execute(
            "SELECT i.*, to_jsonb(s) AS suppliers FROM invoices i "
            "LEFT JOIN suppliers s ON s.id = i.supplier_id WHERE i.id = %s",
            (invoice_id,),
        ).fetchone()
        if not invoice:
            return None
        invoice["items"] = conn.execute(
            "SELECT * FROM invoice_items WHERE invoice_id = %s ORDER BY position", (invoice_id,)
        ).fetchall()
        invoice["addresses"] = conn.execute(
            "SELECT * FROM invoice_addresses WHERE invoice_id = %s", (invoice_id,)
        ).fetchall()
    return invoice


def delete_invoices(invoice_ids: List[UUID]) -> List[Optional[str]]:
    """Delete the invoices and return the document_id of each deleted one."""
    with connection() as conn:
        rows = conn.execute(
            "DELETE FROM invoices WHERE id = ANY(%s) RETURNING document_id", (invoice_ids,)
        ).fetchall()
    return [r["document_id"] for r in rows]
