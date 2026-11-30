from core.exceptions import DocumentNotFoundError, ExtractionNotFoundError
from models import ReviewStatus
from repositories import DocumentRepository
from schemas import DocumentResponse, ExtractionResponse


class DocumentService:
    """Reading stored documents and their extractions, and reviewing extractions."""

    def __init__(self, repository: DocumentRepository):
        self.repository = repository

    async def list_documents(self, category: str | None = None) -> list[DocumentResponse]:
        documents = await self.repository.list_documents(category)
        # Level 2: from_attributes in DocumentResponse replaces format_document().
        return [DocumentResponse.model_validate(document) for document in documents]

    async def get_document(self, document_id: int) -> DocumentResponse:
        document = await self.repository.get_document(document_id)
        if document is None:
            # Business rule: a missing id is an error. The web layer maps it to 404.
            raise DocumentNotFoundError("Document not found")
        return DocumentResponse.model_validate(document)

    async def review_extraction(
        self,
        extraction_id: int,
        *,
        status: str,
        summary: str | None = None,
        key_entities: list[str] | None = None,
    ) -> ExtractionResponse:
        """Level 3: a curator approves/rejects an extraction and may correct it."""
        extraction = await self.repository.get_extraction(extraction_id)
        if extraction is None:
            raise ExtractionNotFoundError("Extraction not found")
        updated = await self.repository.review_extraction(
            extraction,
            status=ReviewStatus(status),          # "approved" → ReviewStatus.APPROVED
            summary=summary,
            key_entities=key_entities,
        )
        return ExtractionResponse.model_validate(updated)
