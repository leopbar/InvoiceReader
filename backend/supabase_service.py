from backend.database import supabase
from backend.document_store import is_valid_document_id

def save_invoice(data: dict) -> str:
    # 1. Supplier
    supplier_data = data.get("supplier", {})
    supplier_name = supplier_data.get("name")
    
    supplier_id = None
    if supplier_name:
        # Check if supplier exists
        supp_res = supabase.table("suppliers").select("id").eq("name", supplier_name).execute()
        if supp_res.data and len(supp_res.data) > 0:
            supplier_id = supp_res.data[0]["id"]
        else:
            # Insert new supplier
            new_supp = supabase.table("suppliers").insert({
                "name": supplier_name,
                "address": supplier_data.get("address"),
                "email": supplier_data.get("email"),
                "phone": supplier_data.get("phone"),
                "tax_id": supplier_data.get("tax_id")
            }).execute()
            if new_supp.data:
                supplier_id = new_supp.data[0]["id"]
            
    # 2. Invoice
    inv_info = data.get("invoice_info", {})
    totals = data.get("totals", {})
    
    invoice_record = {
        "supplier_id": supplier_id,
        "invoice_number": inv_info.get("invoice_number"),
        "invoice_date": inv_info.get("invoice_date"),
        "due_date": inv_info.get("due_date"),
        "currency": inv_info.get("currency") or "USD",
        "subtotal": totals.get("subtotal"),
        "tax_amount": totals.get("tax_amount"),
        "discount": totals.get("discount"),
        "shipping": totals.get("shipping"),
        "total_amount": totals.get("total_amount"),
        "amount_due": totals.get("amount_due"),
        "payment_terms": inv_info.get("payment_terms"),
        "purchase_order": inv_info.get("purchase_order"),
        "notes": data.get("notes"),
        "status": "processed",
        "field_locations": data.get("field_locations") or [],
        "warnings": data.get("warnings") or [],
        "extracted_data": {k: v for k, v in data.items() if k != "metadata"},
    }

    metadata = data.get("metadata") or {}
    if metadata.get("original_filename"):
        invoice_record["original_filename"] = metadata.get("original_filename")
    if metadata.get("file_type"):
        invoice_record["file_type"] = metadata.get("file_type")
    if metadata.get("model_used"):
        invoice_record["model_used"] = metadata.get("model_used")
    if is_valid_document_id(metadata.get("document_id")):
        invoice_record["document_id"] = metadata.get("document_id")
    
    inv_res = supabase.table("invoices").insert(invoice_record).execute()
    if not inv_res.data:
        raise Exception("Failed to insert invoice")
        
    invoice_id = inv_res.data[0]["id"]
    
    # 3. Line Items
    line_items = data.get("line_items", [])
    if line_items:
        items_to_insert = []
        for position, item in enumerate(line_items):
            items_to_insert.append({
                "position": position,
                "invoice_id": invoice_id,
                "description": item.get("description"),
                "quantity": item.get("quantity"),
                "unit_price": item.get("unit_price"),
                "total_price": item.get("total_price"),
                "item_code": item.get("item_code"),
                "unit": item.get("unit"),
                "tax_rate": item.get("tax_rate"),
            })
        supabase.table("invoice_items").insert(items_to_insert).execute()
        
    # 4. Addresses
    addresses = []
    bill_to = dict(data.get("bill_to") or {})
    if bill_to and any(bill_to.values()):
        bill_to["invoice_id"] = invoice_id
        bill_to["address_type"] = "bill_to"
        addresses.append(bill_to)
        
    ship_to = dict(data.get("ship_to") or {})
    if ship_to and any(ship_to.values()):
        ship_to["invoice_id"] = invoice_id
        ship_to["address_type"] = "ship_to"
        addresses.append(ship_to)
        
    if addresses:
        supabase.table("invoice_addresses").insert(addresses).execute()
        
    return invoice_id
