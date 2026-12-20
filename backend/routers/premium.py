"""Unified AxiomArc Phase 3 Premium Product Experience router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.dependencies import UserContext, get_current_user, get_db_session
from backend.schemas.premium import (
    AchievementItem,
    ConversationListItem,
    ConversationUpdateRequest,
    FocusSessionResponse,
    FocusStartRequest,
    FormulaItem,
    NotebookEntryCreateRequest,
    NotebookEntryResponse,
    NotebookEntryUpdateRequest,
    NotificationListResponse,
    NotificationPreferencesSchema,
    PdfExportRequest,
    ShareCreateRequest,
    ShareResponse,
)
from backend.services.achievement_service import evaluate_and_sync_achievements
from backend.services.arcshare_service import (
    create_share_link,
    fetch_shared_by_token,
    render_export_pdf,
    revoke_share_link,
)
from backend.services.chat_studio_service import (
    delete_user_conversation,
    list_user_conversations,
    update_user_conversation,
)
from backend.services.focus_service import (
    get_active_or_latest_focus,
    start_focus_session,
    update_focus_status,
)
from backend.services.formula_vault_service import (
    get_user_favorite_ids,
    list_public_formulas,
    toggle_formula_favorite,
)
from backend.services.notebook_service import create_note, delete_note, list_notes, update_note
from backend.services.notification_service import (
    get_preferences,
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
    update_preferences,
)

router = APIRouter(tags=["premium-phase3"])


def _actor_pk(user: UserContext) -> int:
    try:
        return int(user.user_id)
    except ValueError as exc:
        raise AppError(
            code="INVALID_USER",
            message="Authenticated user ID is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc


# ---------------------------------------------------------------------------
# Chat Studio (Conversation Management)
# ---------------------------------------------------------------------------


@router.get("/chat/conversations", response_model=list[ConversationListItem])
def list_conversations(
    search: str | None = Query(default=None),
    folder: str | None = Query(default=None),
    includeArchived: bool = Query(default=False),
    limit: int = Query(default=40, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[ConversationListItem]:
    return list_user_conversations(
        db,
        owner_id=_actor_pk(user),
        search=search,
        folder=folder,
        include_archived=includeArchived,
        limit=limit,
        offset=offset,
    )


@router.patch("/chat/conversations/{conversation_id}", response_model=ConversationListItem)
def patch_conversation(
    conversation_id: str,
    payload: ConversationUpdateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ConversationListItem:
    return update_user_conversation(
        db,
        owner_id=_actor_pk(user),
        conversation_public_id=conversation_id,
        payload=payload,
    )


@router.delete("/chat/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: str,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> Response:
    delete_user_conversation(db, owner_id=_actor_pk(user), conversation_public_id=conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# ArcNotes (Smart Notebook)
# ---------------------------------------------------------------------------


@router.get("/notes", response_model=list[NotebookEntryResponse])
def get_notes(
    search: str | None = Query(default=None),
    topicId: str | None = Query(default=None),
    includeArchived: bool = Query(default=False),
    bookmarkedOnly: bool = Query(default=False),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[NotebookEntryResponse]:
    return list_notes(
        db,
        user_id=_actor_pk(user),
        search=search,
        topic_id=topicId,
        include_archived=includeArchived,
        bookmarked_only=bookmarkedOnly,
    )


@router.post("/notes", response_model=NotebookEntryResponse, status_code=status.HTTP_201_CREATED)
def post_note(
    payload: NotebookEntryCreateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> NotebookEntryResponse:
    return create_note(db, user_id=_actor_pk(user), payload=payload)


@router.patch("/notes/{note_id}", response_model=NotebookEntryResponse)
def patch_note(
    note_id: str,
    payload: NotebookEntryUpdateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> NotebookEntryResponse:
    return update_note(db, user_id=_actor_pk(user), note_public_id=note_id, payload=payload)


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_note(
    note_id: str,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> Response:
    delete_note(db, user_id=_actor_pk(user), note_public_id=note_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# AI Formula Vault (Public curated endpoint is offline-safe via PWA!)
# ---------------------------------------------------------------------------


@router.get("/formulas/public", response_model=list[FormulaItem])
def get_public_formulas(
    subject: str | None = Query(default=None),
    topicId: str | None = Query(default=None),
    search: str | None = Query(default=None),
) -> list[FormulaItem]:
    return list_public_formulas(subject=subject, topic_id=topicId, search=search)


@router.get("/formulas", response_model=list[FormulaItem])
def get_formulas_with_favorites(
    subject: str | None = Query(default=None),
    topicId: str | None = Query(default=None),
    search: str | None = Query(default=None),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[FormulaItem]:
    favs = get_user_favorite_ids(db, user_id=_actor_pk(user))
    return list_public_formulas(subject=subject, topic_id=topicId, search=search, favorite_ids=favs)


@router.post("/formulas/{formula_id}/favorite")
def toggle_favorite_formula(
    formula_id: str = Path(..., min_length=1, max_length=64),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, object]:
    is_fav = toggle_formula_favorite(db, user_id=_actor_pk(user), formula_id=formula_id)
    return {"formulaId": formula_id, "isFavorite": is_fav}


# ---------------------------------------------------------------------------
# Focus Studio
# ---------------------------------------------------------------------------


@router.get("/focus", response_model=FocusSessionResponse | None)
def get_focus(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> FocusSessionResponse | None:
    return get_active_or_latest_focus(db, user_id=_actor_pk(user))


@router.post("/focus/start", response_model=FocusSessionResponse, status_code=status.HTTP_201_CREATED)
def start_focus(
    payload: FocusStartRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> FocusSessionResponse:
    return start_focus_session(db, user_id=_actor_pk(user), payload=payload)


@router.post("/focus/{session_id}/{action}", response_model=FocusSessionResponse)
def transition_focus(
    session_id: str,
    action: str = Path(..., pattern=r"^(pause|resume|complete|stop)$"),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> FocusSessionResponse:
    mapping = {"pause": "paused", "resume": "running", "complete": "completed", "stop": "stopped"}
    return update_focus_status(db, user_id=_actor_pk(user), session_public_id=session_id, target_status=mapping[action])


# ---------------------------------------------------------------------------
# ArcConnect (Notifications)
# ---------------------------------------------------------------------------


@router.get("/notifications", response_model=NotificationListResponse)
def get_notifications(
    unreadOnly: bool = Query(default=False),
    limit: int = Query(default=40, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> NotificationListResponse:
    return list_notifications(db, user_id=_actor_pk(user), unread_only=unreadOnly, limit=limit, offset=offset)


@router.post("/notifications/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def read_notification(
    notification_id: str,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> Response:
    mark_notification_read(db, user_id=_actor_pk(user), notification_public_id=notification_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/notifications/read-all")
def read_all_notifications(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, int]:
    count = mark_all_notifications_read(db, user_id=_actor_pk(user))
    return {"markedRead": count}


@router.get("/notifications/preferences", response_model=NotificationPreferencesSchema)
def get_notif_prefs(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> NotificationPreferencesSchema:
    return get_preferences(db, user_id=_actor_pk(user))


@router.put("/notifications/preferences", response_model=NotificationPreferencesSchema)
def put_notif_prefs(
    payload: NotificationPreferencesSchema,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> NotificationPreferencesSchema:
    return update_preferences(db, user_id=_actor_pk(user), payload=payload)


# ---------------------------------------------------------------------------
# ArcAchievements
# ---------------------------------------------------------------------------


@router.get("/achievements", response_model=list[AchievementItem])
def get_achievements(
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[AchievementItem]:
    return evaluate_and_sync_achievements(db, user_id=_actor_pk(user))


# ---------------------------------------------------------------------------
# ArcShare (PDF Export & Revocable Share Links)
# ---------------------------------------------------------------------------


@router.post("/share/export-pdf")
def export_pdf(
    payload: PdfExportRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> Response:
    pdf_bytes = render_export_pdf(db, user_id=_actor_pk(user), payload=payload)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="axiomarc-export.pdf"'},
    )


@router.post("/share/links", response_model=ShareResponse, status_code=status.HTTP_201_CREATED)
def post_share_link(
    payload: ShareCreateRequest,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ShareResponse:
    return create_share_link(db, owner_id=_actor_pk(user), payload=payload)


@router.post("/share/links/{share_id}/revoke", response_model=ShareResponse)
def post_revoke_share(
    share_id: str,
    user: UserContext = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ShareResponse:
    return revoke_share_link(db, owner_id=_actor_pk(user), share_public_id=share_id)


@router.get("/share/public/{token}")
def get_shared_item(
    token: str = Path(..., min_length=16, max_length=128),
    db: Session = Depends(get_db_session),
) -> dict[str, object]:
    return fetch_shared_by_token(db, token=token)
