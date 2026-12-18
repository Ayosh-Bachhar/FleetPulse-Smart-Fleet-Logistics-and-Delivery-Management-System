from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.access_control import (
    get_current_user,
    require_csrf,
    require_roles,
)
from app.models.user import Role, User

from app.schemas.notifications_schemas import (
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationResponse,
    UnreadCountResponse,
)

from app.services.notifications_service import (
    NotificationNotFoundError,
    get_unread_count,
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)


# SRS F18 controller: NotificationRouter.
# Every logged-in user sees only their own
# notifications.
router = APIRouter(
    prefix="/notifications",
    tags=["Notifications"],
    dependencies=[
        Depends(require_roles(
            Role.ADMIN,
            Role.DISPATCHER,
            Role.DRIVER,
            Role.CUSTOMER,
        )),
    ],
)


@router.get(
    "",
    response_model=NotificationListResponse,
)
async def list_notifications_endpoint(
    unread_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(
        default=20,
        ge=1,
        le=100,
    ),
    current_user: User = Depends(get_current_user),
):
    return await list_notifications(
        current_user,
        unread_only=unread_only,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/unread-count",
    response_model=UnreadCountResponse,
)
async def unread_count_endpoint(
    current_user: User = Depends(get_current_user),
):
    return await get_unread_count(current_user)


@router.patch(
    "/read-all",
    response_model=MarkAllReadResponse,
    dependencies=[Depends(require_csrf)],
)
async def mark_all_read_endpoint(
    current_user: User = Depends(get_current_user),
):
    return await mark_all_notifications_read(
        current_user
    )


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationResponse,
    dependencies=[Depends(require_csrf)],
)
async def mark_read_endpoint(
    notification_id: str,
    current_user: User = Depends(get_current_user),
):
    try:
        return await mark_notification_read(
            notification_id,
            current_user,
        )

    except NotificationNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc