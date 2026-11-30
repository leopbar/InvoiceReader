import os
import json
import queue
import asyncio
import logging
import traceback
import threading
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional, List, Any

from backend.file_processor import process_file, UnsupportedFileError
from backend.extraction import run_extraction, ExtractionResult, InvoiceWithMetadata
from backend.extraction.llm_clients import LLMConfigError, test_api_key
from backend.supabase_service import save_invoice
from backend.database import supabase, supabase_admin
from backend.document_store import store_document, get_document_view, delete_documents
from backend.settings_service import (
    AVAILABLE_MODELS,
    EFFORT_LEVELS,
    get_llm_settings,
    update_llm_settings,
)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("invoice_reader")

environment = os.environ.get("ENVIRONMENT", "production")

if environment == "production":
    app = FastAPI(title="Invoice Reader API", docs_url=None, redoc_url=None)
else:
    app = FastAPI(title="Invoice Reader API")

# CORS: broaden origins for local development
_cors_origins_raw = os.environ.get("CORS_ORIGINS", "*")
if _cors_origins_raw == "*":
    CORS_ORIGINS = ["*"]
else:
    CORS_ORIGINS = [origin.strip() for origin in _cors_origins_raw.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True if CORS_ORIGINS != ["*"] else False, # Credentials cannot be used with "*"
    allow_methods=["*"],
    allow_headers=["*"],
)

# Debug middleware to log all requests
@app.middleware("http")
async def log_requests(request, call_next):
    logger.info(f"Incoming request: {request.method} {request.url.path}")
    try:
        response = await call_next(request)
        logger.info(f"Response status: {response.status_code}")
        return response
    except Exception as e:
        logger.error(f"Request failed: {str(e)}")
        raise e

# Max upload size: 10 MB
MAX_UPLOAD_SIZE = 10 * 1024 * 1024
# SSE: heartbeat interval while waiting for the model, and overall limit per document
STREAM_HEARTBEAT_SECONDS = 15
STREAM_TOTAL_TIMEOUT = 20 * 60

# Authentication Dependency
def verify_token(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized: Missing or invalid Bearer token")
    token = authorization.split(" ")[1]
    
    try:
        user_res = supabase.auth.get_user(token)
        if not user_res or not user_res.user:
            raise HTTPException(status_code=401, detail="Unauthorized: Invalid token")
        return user_res.user
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Unauthorized: {str(e)}")

# Require Admin check
def verify_admin(user = Depends(verify_token)):
    if not supabase_admin:
        logger.error("supabase_admin client is not configured. Check SUPABASE_SERVICE_ROLE_KEY in .env")
        raise HTTPException(status_code=500, detail="Internal admin client configuration missing")
        
    try:
        role_res = supabase_admin.table("user_roles").select("role").eq("user_id", user.id).execute()
        
        if not role_res.data or role_res.data[0]["role"] != "admin":
            raise HTTPException(status_code=403, detail="Forbidden: Admin access required")
            
        return user
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error verifying admin role: {traceback.format_exc()}")
        raise HTTPException(status_code=403, detail="Forbidden: Admin access verification failed")

@app.get("/")
def read_root():
    return {"message": "Welcome to the Invoice Reader API"}

@app.get("/api/health")
def health_check():
    return {"status": "ok"}

class UserProfile(BaseModel):
    id: str
    email: str
    role: str

@app.get("/api/me", response_model=UserProfile)
def get_me(user = Depends(verify_token)):
    try:
        role_res = supabase_admin.table("user_roles").select("role").eq("user_id", user.id).execute()
        role = role_res.data[0]["role"] if role_res.data else "user"
        return {"id": user.id, "email": user.email, "role": role}
    except Exception as e:
        logger.error(f"Error fetching user role: {str(e)}")
        return {"id": user.id, "email": user.email, "role": "user"}

def _read_and_process(file_bytes: bytes, filename: str):
    if len(file_bytes) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=413, detail=f"File too large. Maximum size is {MAX_UPLOAD_SIZE // (1024*1024)} MB.")
    if len(file_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        processed = process_file(file_bytes, filename or "upload")
    except UnsupportedFileError as e:
        raise HTTPException(status_code=400, detail=f"Could not read file: {e}")
    if not processed["text"] and not processed["pages"]:
        raise HTTPException(status_code=400, detail="Could not extract text or image from file.")
    return processed


def _store_original(file_bytes: bytes, filename: str, processed, content_type: Optional[str]) -> Optional[str]:
    """Store the document for the review screen. Extraction still works if storage fails."""
    try:
        return store_document(file_bytes, filename, processed, content_type)
    except Exception:
        logger.error(f"Could not store original document: {traceback.format_exc()}")
        return None


def _attach_metadata(result: dict, filename: str, processed, document_id: Optional[str]) -> dict:
    if result.get("data"):
        result["data"]["metadata"] = {
            "original_filename": filename,
            "file_type": processed["file_type"],
            "document_id": document_id,
            "model_used": result.get("model_used"),
        }
    return result


@app.post("/api/upload", response_model=ExtractionResult)
async def upload_invoice(file: UploadFile = File(...), user = Depends(verify_token)):
    file_bytes = await file.read()
    filename = file.filename or "upload"
    processed = _read_and_process(file_bytes, filename)
    try:
        result = await asyncio.to_thread(
            run_extraction, text=processed["text"], pages=processed["pages"], file_type=processed["file_type"]
        )
    except Exception as e:
        logger.error(f"Error extracting invoice: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))

    if not (result.get("success") and result.get("data")):
        raise HTTPException(
            status_code=422,
            detail={
                "message": result.get("error") or "Extraction failed",
                "validation_errors": result.get("validation_errors"),
                "attempts": result.get("attempts"),
                "model_used": result.get("model_used"),
            },
        )
    document_id = await asyncio.to_thread(_store_original, file_bytes, filename, processed, file.content_type)
    return _attach_metadata(result, filename, processed, document_id)


@app.post("/api/upload/stream")
async def upload_invoice_stream(file: UploadFile = File(...), user = Depends(verify_token)):
    """
    SSE streaming endpoint. Accepts a multipart file and streams back progress
    events in real time as the LangGraph extraction pipeline runs.
    Each event is a JSON object sent as: data: {...}\\n\\n
    The final event has type='result' with the full extracted data.
    """
    file_bytes = await file.read()
    filename = file.filename or "upload"
    content_type = file.content_type
    processed = _read_and_process(file_bytes, filename)

    progress_q: queue.Queue = queue.Queue()
    SENTINEL = object()

    def on_progress(step: str, detail: str = ""):
        progress_q.put({"type": "progress", "step": step, "detail": detail})

    def run_in_thread():
        try:
            result = run_extraction(
                text=processed["text"],
                pages=processed["pages"],
                file_type=processed["file_type"],
                progress_callback=on_progress,
            )
            document_id = _store_original(file_bytes, filename, processed, content_type) if result.get("success") else None
            progress_q.put({"type": "result", "data": _attach_metadata(result, filename, processed, document_id)})
        except Exception as e:
            logger.error(f"Streaming extraction failed: {traceback.format_exc()}")
            progress_q.put({"type": "error", "message": str(e)})
        finally:
            progress_q.put(SENTINEL)

    threading.Thread(target=run_in_thread, daemon=True).start()

    async def event_generator():
        loop = asyncio.get_running_loop()
        deadline = loop.time() + STREAM_TOTAL_TIMEOUT
        while True:
            try:
                item = await loop.run_in_executor(None, lambda: progress_q.get(timeout=STREAM_HEARTBEAT_SECONDS))
            except queue.Empty:
                if loop.time() > deadline:
                    yield f"data: {json.dumps({'type': 'error', 'message': 'Extraction timed out'})}\n\n"
                    break
                # SSE comment line: keeps proxies (nginx proxy_read_timeout) from closing a quiet
                # stream while the model is working. The frontend ignores non-"data:" lines.
                yield ": keepalive\n\n"
                continue
            if item is SENTINEL:
                break
            yield f"data: {json.dumps(item)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

class SaveInvoiceRequest(BaseModel):
    data: InvoiceWithMetadata

class SavedInvoiceResponse(BaseModel):
    status: str
    invoice_id: str

@app.post("/api/save", response_model=SavedInvoiceResponse)
def save_extracted_invoice(request: SaveInvoiceRequest, user = Depends(verify_token)):
    try:
        data = request.data.model_dump(mode="json")
        invoice_id = save_invoice(data)
        return {"status": "success", "invoice_id": invoice_id}
    except Exception as e:
        logger.error(f"Error saving invoice: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/invoices")
def list_invoices(user = Depends(verify_token)):
    try:
        res = supabase.table("invoices").select("*, suppliers(*), invoice_addresses(*)").execute()
        return {"invoices": res.data}
    except Exception as e:
        logger.error(f"Error listing invoices: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))

class DeleteInvoicesRequest(BaseModel):
    invoice_ids: list[str]

@app.post("/api/invoices/delete")
def delete_invoices(request: DeleteInvoicesRequest, user = Depends(verify_token)):
    try:
        if not request.invoice_ids:
            return {"status": "success", "deleted": 0}

        docs = supabase.table("invoices").select("document_id").in_("id", request.invoice_ids).execute()
        supabase.table("invoices").delete().in_("id", request.invoice_ids).execute()
        delete_documents([d.get("document_id") for d in (docs.data or [])])
        return {"status": "success", "deleted": len(request.invoice_ids)}
    except Exception as e:
        logger.error(f"Error deleting invoices: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/invoices/{id}")
def get_invoice(id: str, user = Depends(verify_token)):
    try:
        inv_res = supabase.table("invoices").select("*, suppliers(*)").eq("id", id).execute()
        if not inv_res.data:
            raise HTTPException(status_code=404, detail="Invoice not found")

        invoice = inv_res.data[0]

        items_res = supabase.table("invoice_items").select("*").eq("invoice_id", id).order("position").execute()
        invoice["items"] = items_res.data

        addr_res = supabase.table("invoice_addresses").select("*").eq("invoice_id", id).execute()
        invoice["addresses"] = addr_res.data

        return invoice
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting invoice: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/invoices/{id}/document")
def get_invoice_document(id: str, user = Depends(verify_token)):
    inv_res = supabase.table("invoices").select("document_id").eq("id", id).execute()
    if not inv_res.data:
        raise HTTPException(status_code=404, detail="Invoice not found")
    document_id = inv_res.data[0].get("document_id")
    view = get_document_view(document_id) if document_id else None
    if not view:
        raise HTTPException(status_code=404, detail="The original document is not available for this invoice.")
    return view

# ================= ADMIN: LLM SETTINGS ================= #

class LLMSettingsUpdate(BaseModel):
    model: str
    effort: str
    fallback_model: Optional[str] = None
    api_key: Optional[str] = None       # only sent when the admin types a new key
    clear_api_key: bool = False

class LLMKeyTest(BaseModel):
    api_key: Optional[str] = None       # test this key; otherwise test the stored one
    model: Optional[str] = None

@app.get("/api/admin/llm-settings")
def read_llm_settings(admin_user = Depends(verify_admin)):
    settings = get_llm_settings(force_refresh=True)
    return {
        "settings": settings.public_dict(),
        "models": AVAILABLE_MODELS,
        "effort_levels": EFFORT_LEVELS,
    }

@app.put("/api/admin/llm-settings")
def write_llm_settings(body: LLMSettingsUpdate, admin_user = Depends(verify_admin)):
    try:
        settings = update_llm_settings(
            model=body.model,
            effort=body.effort,
            fallback_model=body.fallback_model,
            api_key=body.api_key,
            clear_api_key=body.clear_api_key,
            updated_by=admin_user.email,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error saving LLM settings: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))
    return {"settings": settings.public_dict()}

@app.post("/api/admin/llm-settings/test")
def test_llm_settings(body: LLMKeyTest, admin_user = Depends(verify_admin)):
    settings = get_llm_settings(force_refresh=True)
    key = (body.api_key or "").strip() or settings.api_key
    if not key:
        raise HTTPException(status_code=400, detail="No API key to test.")
    model = body.model if body.model in {m["id"] for m in AVAILABLE_MODELS} else settings.model
    try:
        name = test_api_key(key, model)
    except LLMConfigError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "model": model, "display_name": name}

# ================= USER MANAGEMENT ENDPOINTS ================= #

class UserCreate(BaseModel):
    email: str
    password: str
    role: str

@app.get("/api/users", response_model=List[UserProfile])
def get_all_users(admin_user = Depends(verify_admin)):
    if not supabase_admin:
        raise HTTPException(status_code=500, detail="Admin client not configured")
    try:
        res = supabase_admin.table("user_roles").select("*").execute()
        return res.data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/users", response_model=UserProfile)
def create_new_user(user_data: UserCreate, admin_user = Depends(verify_admin)):
    if not supabase_admin:
        raise HTTPException(status_code=500, detail="Admin client not configured")
    try:
        new_user = supabase_admin.auth.admin.create_user({
            "email": user_data.email,
            "password": user_data.password,
            "email_confirm": True
        })
        new_uid = new_user.user.id
        
        supabase_admin.table("user_roles").insert({
            "user_id": new_uid,
            "email": user_data.email,
            "role": user_data.role
        }).execute()
        
        return {"status": "success", "user_id": new_uid}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.delete("/api/users/{target_id}")
def delete_system_user(target_id: str, admin_user = Depends(verify_admin)):
    if target_id == admin_user.id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    if not supabase_admin:
        raise HTTPException(status_code=500, detail="Admin client not configured")
        
    try:
        supabase_admin.auth.admin.delete_user(target_id)
        # Manual cleanup just in case ON DELETE CASCADE is not set
        supabase_admin.table("user_roles").delete().eq("user_id", target_id).execute()
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

if __name__ == "__main__":
    import os
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "127.0.0.1")
    uvicorn.run("backend.main:app", host=host, port=port, reload=False)
