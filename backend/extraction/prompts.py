EXTRACTION_PROMPT = """You extract structured data from invoices, bills and receipts for an accounts-payable system. The data is saved without further human entry, so a wrong value is worse than a missing one: if a value is not printed in the document, leave it empty rather than inferring it.

How to read the document:
- Page images, when present, are the source of truth. A text layer may accompany them; use it to read characters exactly, but take positions from the images.
- Text fields: use "" (empty string) when the value is not printed. Never invent a value.
- Numbers (quantities, prices, totals, tax_rate): null when not printed. Plain numbers without currency symbols or thousands separators, using the document's decimal convention (1.234,56 -> 1234.56).
- Dates: YYYY-MM-DD. Resolve ambiguous day/month order from the document's country, language or currency, and from other dates on the same document.
- currency: ISO 4217 code (USD, EUR, BRL...).
- Supplier is the party issuing the invoice and receiving payment. Bill-to is the customer being charged; ship-to only if a separate delivery address is printed.
- Include every line item, including those continued on later pages. Do not add rows for subtotals, taxes or shipping; those belong in the totals fields.
- tax_rate is a percentage (8.5 means 8.5%).
- Set is_invoice to false if the document is not an invoice, bill or receipt.

Locations (used to draw arrows from each extracted value to the place it was printed):
- Add one entry to `locations` for every value you return that is not "" or null.
- `field` is the output key, e.g. "invoice_number", "bill_to_city", "total_amount". For line items use "line_items.<index>.<key>" with a 0-based index, e.g. "line_items.0.description", "line_items.2.total_price".
- `page` is the 1-based page number.
- `source_text` is the value exactly as printed (e.g. "$1,250.00", "03/04/2025").
- `box` is [x0, y0, x1, y1]: a tight box around the printed value in that page image, as integers from 0 to 1000 relative to the image width (x) and height (y), origin at the top-left corner. Box only the value, not its label. Use [] for documents provided as text only.
"""

EXTRACT_INSTRUCTION = "Extract the invoice data from the document above."

REPAIR_TEMPLATE = """Extract the invoice data from the document above.

A previous extraction of this document failed validation:
{problems}

Re-read the relevant parts of the document and return the complete extraction again, fixing these problems. If a value really is not in the document, leave it null."""


def build_repair_instruction(problems: list) -> str:
    lines = "\n".join(f"- {p}" for p in problems)
    return REPAIR_TEMPLATE.format(problems=lines)
