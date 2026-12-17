"""Tutor photo extraction router."""

from io import BytesIO

from fastapi import APIRouter, Depends, Request, UploadFile, status
from PIL import Image, UnidentifiedImageError
from starlette.datastructures import UploadFile as StarletteUploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException
from starlette.requests import ClientDisconnect

from backend.core.config import Settings
from backend.core.errors import AppError
from backend.core.rate_limit import enforce_rate_limit
from backend.dependencies import (
    UserContext,
    get_app_settings,
    get_current_user,
    get_tutor_service,
)
from backend.schemas.tutor import TutorExtractResponse
from backend.services.tutor_service import TutorService

router = APIRouter(prefix="/tutor", tags=["tutor"])

_ALLOWED_IMAGE_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
}
_MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB
_MAX_IMAGE_PIXELS = 25_000_000
_MAX_IMAGE_DIM = 10_000


def _validate_image_content(image_bytes: bytes) -> None:
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            w, h = img.size
            if (
                w <= 0
                or h <= 0
                or w > _MAX_IMAGE_DIM
                or h > _MAX_IMAGE_DIM
                or (w * h) > _MAX_IMAGE_PIXELS
            ):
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
    request: Request,
    user: UserContext = Depends(get_current_user),
    settings: Settings = Depends(get_app_settings),
    service: TutorService = Depends(get_tutor_service),
) -> TutorExtractResponse:
    """Accept one uploaded image with bounded multipart parsing and return extracted steps."""
    enforce_rate_limit(
        settings=settings,
        key=f"extract:user:{user.user_id}",
        limit=settings.rate_limit_extract_per_min,
        message="Too many image extraction requests. Wait a moment or type steps manually.",
    )
    try:
        async with request.form(
            max_files=1,
            max_fields=0,
            max_part_size=_MAX_IMAGE_BYTES + 4096,
        ) as form:
            files = form.getlist("file")
            if len(files) != 1 or len(form) != 1:
                raise AppError(
                    code="INVALID_UPLOAD",
                    message="Provide exactly one image file under the 'file' form field.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            uploaded = files[0]
            if not isinstance(uploaded, (UploadFile, StarletteUploadFile)):
                raise AppError(
                    code="INVALID_UPLOAD",
                    message="Uploaded field must be an image file.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

            content_type = (uploaded.content_type or "").lower()
            if content_type not in _ALLOWED_IMAGE_TYPES:
                raise AppError(
                    code="UNSUPPORTED_MEDIA_TYPE",
                    message="Uploaded file must be a supported image (JPEG, PNG, WEBP).",
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                )

            image_bytes = await uploaded.read(_MAX_IMAGE_BYTES + 1)
            filename = uploaded.filename
            raw_ct = uploaded.content_type
    except (MultiPartException, StarletteHTTPException) as exc:
        raise AppError(
            code="INVALID_UPLOAD",
            message="Multipart upload exceeds single-file/field limits or is malformed.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    except ClientDisconnect as exc:
        raise AppError(
            code="INVALID_UPLOAD",
            message="Upload stream was disconnected before completion.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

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
    _validate_image_content(image_bytes)

    return await service.extract_from_image(
        filename=filename,
        content_type=raw_ct,
        image_bytes=image_bytes,
    )
