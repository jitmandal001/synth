# Level 3: curators review extractions. Needs review:extraction (curator, admin).
from fastapi import APIRouter, Depends

from core.dependencies import get_document_service, require_permission
from schemas import ExtractionResponse, ReviewRequest
from services import DocumentService

router = APIRouter(prefix="/extractions", tags=["review"])


@router.patch(
    "/{extraction_id}/review",
    response_model=ExtractionResponse,
    dependencies=[Depends(require_permission("review:extraction"))],
)
async def review_extraction(
    extraction_id: int,
    body: ReviewRequest,
    service: DocumentService = Depends(get_document_service),
):
    """Approve or reject an extraction; optionally correct its summary or entities."""
    return await service.review_extraction(
        extraction_id,
        status=body.status,
        summary=body.summary,
        key_entities=body.key_entities,
    )
