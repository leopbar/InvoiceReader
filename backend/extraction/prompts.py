EXTRACTION_PROMPT = """You extract structured data from invoices, bills and receipts for an accounts-payable system. The data is saved without further human entry, so a wrong value is worse than a missing one: if a field is not printed in the document, return null rather than inferring it.

How to read the document:
- Page images, when present, are the source of truth. A text layer may accompany them; use it to read characters exactly, but take positions from the images.
- Dates: return YYYY-MM-DD. Resolve ambiguous day/month order from the document's country, language or currency, and from other dates on the same document.
- Money: plain numbers, no currency symbols or thousands separators, using the document's decimal convention (1.234,56 -> 1234.56). Currency as an ISO 4217 code.
- Supplier is the party issuing the invoice and receiving payment. Bill-to is the customer being charged; ship-to only if a separate delivery address is printed.
- Include every line item, including those continued on later pages. Do not add rows for subtotals, taxes or shipping; those belong in totals.
- tax_rate is a percentage (8.5 means 8.5%).
- Set is_invoice to false if the document is not an invoice, bill or receipt.

Locations (used to draw arrows from each extracted value to the place it was printed):
- Add one entry to `locations` for every non-null value you return, including each line-item field (e.g. "line_items.0.description", "line_items.0.total_price") and each totals field.
- `field` is the dotted path of the value; `page` is the 1-based page number.
- `source_text` is the value exactly as printed (e.g. "$1,250.00", "03/04/2025").
- `box` is a tight box around the printed value in the page image, as integers from 0 to 1000 relative to the image width (x) and height (y), origin at the top-left corner. Box only the value, not its label. Use null for documents provided as text only.
"""

EXTRACT_INSTRUCTION = "Extract the invoice data from the document above."

REPAIR_TEMPLATE = """Extract the invoice data from the document above.

A previous extraction of this document failed validation:
{problems}

Re-read the relevant parts of the document and return the complete extraction again, fixing these problems. If a value really is not in the document, leave it null."""


def build_repair_instruction(problems: list) -> str:
    lines = "\n".join(f"- {p}" for p in problems)
    return REPAIR_TEMPLATE.format(problems=lines)
