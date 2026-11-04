import re
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from ..config import ALLOWED_UPLOAD_EXTENSIONS, MAX_UPLOAD_BYTES, UPLOADS_DIR
from ..schemas import PartnershipForm, QuotationForm, SubmissionReceipt
from ..storage import save_submission

router = APIRouter(prefix="/api", tags=["submissions"])


def _store_attachment(upload: UploadFile) -> dict:
    original = Path(upload.filename or "attachment").name
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_UPLOAD_EXTENSIONS))
        raise HTTPException(status_code=422, detail=f"Attachment must be one of: {allowed}")

    content = upload.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Attachment must be 10 MB or smaller")

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", original)
    stored_name = f"{uuid.uuid4().hex}_{safe_name}"
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    (UPLOADS_DIR / stored_name).write_bytes(content)
    return {"original_name": original, "stored_name": stored_name, "size": len(content)}


@router.post("/quotations", response_model=SubmissionReceipt, status_code=201)
def create_quotation(
    form: Annotated[QuotationForm, Form()],
    attachment: Annotated[UploadFile | None, File()] = None,
):
    payload = form.model_dump()
    if attachment and attachment.filename:
        payload["attachment"] = _store_attachment(attachment)
    record = save_submission("quotations", payload)
    return {"id": record["id"], "message": "Thank you! Our team will send your quotation within 1–2 business days."}


@router.post("/partnerships", response_model=SubmissionReceipt, status_code=201)
def create_partnership(form: PartnershipForm):
    record = save_submission("partnerships", form.model_dump())
    return {"id": record["id"], "message": "Thanks for your interest! Our dealership team will contact you soon."}
