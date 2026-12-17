"""Tutor photo extraction router."""

from fastapi import APIRouter, Depends, File, UploadFile, status

from backend.core.errors import AppError
from backend.dependencies import UserContext, get_current_user, get_tutor_service
from backend.schemas.tutor import TutorExtractResponse
from backend.services.tutor_service import TutorService

router = APIRouter(prefix="/tutor", tags=["tutor"])

_ALLOWED_IMAGE_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
    "image/heic",
    "image/heif",
}
_MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB


@router.post("/extract", response_model=TutorExtractResponse)
async def extract_problem(
    file: UploadFile = File(...),
    _user: UserContext = Depends(get_current_user),
    service: TutorService = Depends(get_tutor_service),
) -> TutorExtractResponse:
    """Accept one uploaded image and return extracted text and uncertain spans."""
    content_type = (file.content_type or "").lower()
    if content_type not in _ALLOWED_IMAGE_TYPES:
        raise AppError(
            code="UNSUPPORTED_MEDIA_TYPE",
            message="Uploaded file must be a supported image (JPEG, PNG, WEBP, HEIC).",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )

    image_bytes = await file.read(_MAX_IMAGE_BYTES + 1)
    if not image_bytes:
        raise AppError(
            code="EMPTY_UPLOAD",
            message="Uploaded image file is empty.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if len(image_bytes) > _MAX_IMAGE_BYTES:
        raise AppError(
            code="FILE_TOO_LARGE",
            message="Uploaded image exceeds the 10 MB limit.",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )

    return await service.extract_from_image(
        filename=file.filename,
        content_type=file.content_type,
        image_bytes=image_bytes,
    )
