from fastapi import APIRouter

from ..schemas import PartnershipForm, SubmissionReceipt
from ..storage import save_submission

router = APIRouter(prefix="/api", tags=["submissions"])


@router.post("/partnerships", response_model=SubmissionReceipt, status_code=201)
def create_partnership(form: PartnershipForm):
    record = save_submission("partnerships", form.model_dump())
    return {"id": record["id"], "message": "Thanks for your interest! Our dealership team will contact you soon."}
