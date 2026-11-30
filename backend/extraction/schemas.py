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
# Kept separate from the domain model on purpose:
#   * numbers are plain floats (Decimal's JSON schema carries a regex pattern),
#   * no validators that raise — a "bad" answer must still parse so the graph can
#     decide whether to repair it,
#   * it carries the evidence (page + box + verbatim text) for each value.
# ─────────────────────────────────────────────────────────────────────────────

class LLMBox(BaseModel):
    """Box in 0-1000 integer coordinates relative to the page image (top-left origin)."""
    x0: int
    y0: int
    x1: int
    y1: int


class LLMFieldLocation(BaseModel):
    field: str = Field(description='Dotted path of the field, e.g. "invoice_info.invoice_number" or "line_items.0.total_price".')
    page: int = Field(description="1-based page number where the value appears.")
    source_text: Optional[str] = Field(description="The value exactly as printed in the document.")
    box: Optional[LLMBox] = Field(description="Tight box around the printed value, 0-1000 scale. Null for text-only documents.")


class LLMSupplier(BaseModel):
    name: Optional[str]
    address: Optional[str]
    tax_id: Optional[str]
    phone: Optional[str]
    email: Optional[str]


class LLMAddress(BaseModel):
    company_name: Optional[str]
    address_line: Optional[str]
    city: Optional[str]
    state: Optional[str]
    zip_code: Optional[str]
    country: Optional[str]


class LLMInvoiceInfo(BaseModel):
    invoice_number: Optional[str]
    invoice_date: Optional[str] = Field(description="YYYY-MM-DD or null")
    due_date: Optional[str] = Field(description="YYYY-MM-DD or null")
    currency: Optional[str] = Field(description="ISO 4217 code, e.g. USD, EUR, BRL")
    payment_terms: Optional[str]
    purchase_order: Optional[str]


class LLMInvoiceItem(BaseModel):
    description: Optional[str]
    item_code: Optional[str]
    quantity: Optional[float]
    unit: Optional[str]
    unit_price: Optional[float]
    total_price: Optional[float]
    tax_rate: Optional[float] = Field(description="Percentage, e.g. 8.5 for 8.5%")


class LLMTotals(BaseModel):
    subtotal: Optional[float]
    tax_amount: Optional[float]
    discount: Optional[float]
    shipping: Optional[float]
    total_amount: Optional[float]
    amount_due: Optional[float]


class LLMExtraction(BaseModel):
    is_invoice: bool = Field(description="False if the document is not an invoice, bill or receipt.")
    supplier: LLMSupplier
    invoice_info: LLMInvoiceInfo
    bill_to: LLMAddress
    ship_to: LLMAddress
    line_items: List[LLMInvoiceItem]
    totals: LLMTotals
    notes: Optional[str]
    locations: List[LLMFieldLocation]

    def invoice_dict(self) -> Dict[str, Any]:
        data = self.model_dump(mode="json", exclude={"locations", "is_invoice"})
        return data

    def field_locations(self) -> List[Dict[str, Any]]:
        out = []
        for loc in self.locations:
            box = None
            if loc.box is not None:
                b = loc.box
                x0, x1 = sorted((b.x0, b.x1))
                y0, y1 = sorted((b.y0, b.y1))
                clamp = lambda v: max(0.0, min(1.0, v / 1000.0))
                box = {"x0": clamp(x0), "y0": clamp(y0), "x1": clamp(x1), "y1": clamp(y1)}
            out.append({
                "field": loc.field,
                "page": max(1, loc.page),
                "box": box,
                "source_text": loc.source_text,
            })
        return out
