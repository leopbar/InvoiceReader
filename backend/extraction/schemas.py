from decimal import Decimal
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator, model_validator
from datetime import date


# ─────────────────────────────────────────────────────────────────────────────
# Domain model (validated, stored in the database)
# ─────────────────────────────────────────────────────────────────────────────

class Supplier(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    tax_id: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None


class Address(BaseModel):
    company_name: Optional[str] = None
    address_line: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    country: Optional[str] = None


class InvoiceInfo(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    currency: Optional[str] = "USD"
    payment_terms: Optional[str] = None
    purchase_order: Optional[str] = None

    @field_validator("invoice_date", "due_date", mode="before")
    @classmethod
    def parse_date(cls, v):
        if v in ["", "null", "None", None]:
            return None
        return v

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, v):
        if isinstance(v, str):
            v = v.strip().upper()
            return v or None
        return v


class InvoiceItem(BaseModel):
    description: Optional[str] = None
    item_code: Optional[str] = None
    quantity: Optional[Decimal] = None
    unit: Optional[str] = None
    unit_price: Optional[Decimal] = None
    total_price: Optional[Decimal] = None
    tax_rate: Optional[Decimal] = None

    @model_validator(mode="after")
    def validate_item(self) -> "InvoiceItem":
        if not self.description and not self.item_code:
            raise ValueError("Invoice item must have either a description or an item code.")
        return self


class Totals(BaseModel):
    subtotal: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    discount: Optional[Decimal] = None
    shipping: Optional[Decimal] = None
    total_amount: Optional[Decimal] = None
    amount_due: Optional[Decimal] = None


class BoundingBox(BaseModel):
    """Normalized box on a page: 0..1 from the top-left corner."""
    x0: float
    y0: float
    x1: float
    y1: float


class FieldLocation(BaseModel):
    """Where a field's value was read from in the original document.

    `field` is a dotted path into the invoice, e.g. "invoice_info.invoice_number"
    or "line_items.2.total_price".
    """
    field: str
    page: int = 1
    box: Optional[BoundingBox] = None
    source_text: Optional[str] = None


class Invoice(BaseModel):
    supplier: Supplier = Field(default_factory=Supplier)
    invoice_info: InvoiceInfo = Field(default_factory=InvoiceInfo)
    bill_to: Address = Field(default_factory=Address)
    ship_to: Address = Field(default_factory=Address)
    line_items: List[InvoiceItem] = Field(default_factory=list)
    totals: Totals = Field(default_factory=Totals)
    notes: Optional[str] = None

    @field_validator("supplier", "invoice_info", "bill_to", "ship_to", "totals", mode="before")
    @classmethod
    def ensure_object(cls, v):
        if v is None:
            return {}
        return v

    @field_validator("line_items", mode="before")
    @classmethod
    def ensure_list(cls, v):
        return v or []

    @model_validator(mode="after")
    def validate_invoice(self) -> "Invoice":
        if not self.supplier.name and not self.invoice_info.invoice_number and not self.totals.total_amount:
            raise ValueError("Invoice extraction failed: No supplier name, invoice number, or total amount found.")
        return self


class InvoiceWithMetadata(Invoice):
    metadata: Dict[str, Any] = Field(default_factory=dict)
    field_locations: List[FieldLocation] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    validation_errors: Optional[List[Dict[str, Any]]] = None
    attempts: int = 0
    model_used: Optional[str] = None
    token_stats: Optional[Dict[str, int]] = None
    saved: bool = False
    save_error: Optional[str] = None
    invoice_id: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────────
# LLM output model (sent to Claude as the structured-output schema)
#
# Deliberately FLAT and mostly non-nullable: structured outputs compile the schema
# into a grammar, and a nested schema with ~40 nullable fields is rejected with
# "compiled grammar is too large". So:
#   * text fields are plain strings, "" meaning "not printed on the document",
#   * money/quantities are nullable floats (Decimal's schema carries a regex),
#   * boxes are a list of 4 ints ([] when unknown),
#   * no validators that raise — the graph decides whether to repair.
# `invoice_dict()` / `field_locations()` map this back to the nested domain shape.
# ─────────────────────────────────────────────────────────────────────────────

# flat output key -> dotted path in the domain Invoice
FLAT_FIELD_PATHS = {
    "supplier_name": "supplier.name",
    "supplier_address": "supplier.address",
    "supplier_tax_id": "supplier.tax_id",
    "supplier_phone": "supplier.phone",
    "supplier_email": "supplier.email",
    "invoice_number": "invoice_info.invoice_number",
    "invoice_date": "invoice_info.invoice_date",
    "due_date": "invoice_info.due_date",
    "currency": "invoice_info.currency",
    "payment_terms": "invoice_info.payment_terms",
    "purchase_order": "invoice_info.purchase_order",
    "bill_to_company": "bill_to.company_name",
    "bill_to_address_line": "bill_to.address_line",
    "bill_to_city": "bill_to.city",
    "bill_to_state": "bill_to.state",
    "bill_to_zip": "bill_to.zip_code",
    "bill_to_country": "bill_to.country",
    "ship_to_company": "ship_to.company_name",
    "ship_to_address_line": "ship_to.address_line",
    "ship_to_city": "ship_to.city",
    "ship_to_state": "ship_to.state",
    "ship_to_zip": "ship_to.zip_code",
    "ship_to_country": "ship_to.country",
    "subtotal": "totals.subtotal",
    "tax_amount": "totals.tax_amount",
    "discount": "totals.discount",
    "shipping": "totals.shipping",
    "total_amount": "totals.total_amount",
    "amount_due": "totals.amount_due",
    "notes": "notes",
}
ITEM_FIELDS = ["description", "item_code", "quantity", "unit", "unit_price", "total_price", "tax_rate"]


def _s(v: Optional[str]) -> Optional[str]:
    v = (v or "").strip()
    return v if v and v.lower() not in ("null", "none", "n/a") else None


def domain_path(flat_field: str) -> Optional[str]:
    """Map a location's field name (flat key or "line_items.N.key") to the domain path."""
    f = (flat_field or "").strip()
    if f in FLAT_FIELD_PATHS:
        return FLAT_FIELD_PATHS[f]
    if f in FLAT_FIELD_PATHS.values():
        return f
    parts = f.split(".")
    if len(parts) == 3 and parts[0] == "line_items" and parts[1].isdigit() and parts[2] in ITEM_FIELDS:
        return f
    return None


class LLMLineItem(BaseModel):
    description: str
    item_code: str
    quantity: Optional[float]
    unit: str
    unit_price: Optional[float]
    total_price: Optional[float]
    tax_rate: Optional[float]


class LLMFieldLocation(BaseModel):
    field: str
    page: int
    source_text: str
    box: List[int]


class LLMExtraction(BaseModel):
    is_invoice: bool
    supplier_name: str
    supplier_address: str
    supplier_tax_id: str
    supplier_phone: str
    supplier_email: str
    invoice_number: str
    invoice_date: str
    due_date: str
    currency: str
    payment_terms: str
    purchase_order: str
    bill_to_company: str
    bill_to_address_line: str
    bill_to_city: str
    bill_to_state: str
    bill_to_zip: str
    bill_to_country: str
    ship_to_company: str
    ship_to_address_line: str
    ship_to_city: str
    ship_to_state: str
    ship_to_zip: str
    ship_to_country: str
    line_items: List[LLMLineItem]
    subtotal: Optional[float]
    tax_amount: Optional[float]
    discount: Optional[float]
    shipping: Optional[float]
    total_amount: Optional[float]
    amount_due: Optional[float]
    notes: str
    locations: List[LLMFieldLocation]

    def invoice_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {"supplier": {}, "invoice_info": {}, "bill_to": {}, "ship_to": {}, "totals": {}}
        for flat, path in FLAT_FIELD_PATHS.items():
            value = getattr(self, flat)
            if isinstance(value, str):
                value = _s(value)
            if "." in path:
                group, key = path.split(".")
                data[group][key] = value
            else:
                data[path] = value
        data["line_items"] = [
            {k: (_s(v) if isinstance(v, str) else v) for k, v in item.model_dump().items()}
            for item in self.line_items
        ]
        return data

    def field_locations(self) -> List[Dict[str, Any]]:
        out = []
        for loc in self.locations:
            path = domain_path(loc.field)
            if not path:
                continue
            box = None
            if len(loc.box) == 4:
                x0, x1 = sorted((loc.box[0], loc.box[2]))
                y0, y1 = sorted((loc.box[1], loc.box[3]))
                if x1 > x0 and y1 > y0:
                    clamp = lambda v: max(0.0, min(1.0, v / 1000.0))
                    box = {"x0": clamp(x0), "y0": clamp(y0), "x1": clamp(x1), "y1": clamp(y1)}
            out.append({
                "field": path,
                "page": max(1, loc.page),
                "box": box,
                "source_text": _s(loc.source_text),
            })
        return out
