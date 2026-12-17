"""Tutor photo extraction router."""

from io import BytesIO

from fastapi import APIRouter, Depends, File, UploadFile, status
from PIL import Image, UnidentifiedImageError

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
_MAX_IMAGE_PIXELS = 25_000_000
_MAX_IMAGE_DIM = 10_000


def _validate_image_content(image_bytes: bytes, content_type: str) -> None:
    if content_type in ("image/heic", "image/heif"):
        return
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            w, h = img.size
            if w <= 0 or h <= 0 or w > _MAX_IMAGE_DIM or h > _MAX_IMAGE_DIM or (w * h) > _MAX_IMAGE_PIXELS:
                raise AppError(
                    code="FILE_TOO_LARGE",
                    message="Uploaded image dimensions exceed the safe processing limit.",
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                )
            img.verify()
    except Image.DecompressionBombError as exc:
        raise AppError(
            code="FILE_TOO_LARGE",
            message="Uploaded image dimensions exceed the safe processing limit.",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        ) from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise AppError(
            code="INVALID_IMAGE",
            message="Uploaded file is not a valid readable image.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc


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
    await file.close()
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
    _validate_image_content(image_bytes, content_type)

    return await service.extract_from_image(
        filename=file.filename,
        content_type=file.content_type,
        image_bytes=image_bytes,
    )
