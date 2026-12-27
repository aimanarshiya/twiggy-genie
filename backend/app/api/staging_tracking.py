from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError, ForbiddenError, ServiceUnavailableError
from app.database.connection import get_db
from app.schemas.order import OrderOut, SimulatedOrderTransitionRequest
from app.services.order_lifecycle_service import transition_order_status
from app.services.order_service import serialize_order

router = APIRouter(prefix="/staging/tracking", tags=["staging tracking simulator"])


def require_staging_simulator(
    x_tracking_simulator_key: str | None = Header(default=None, alias="X-Tracking-Simulator-Key"),
    settings: Settings = Depends(get_settings),
) -> None:
    # This environment check is intentionally independent from the feature flag.
    # Production is always denied even when ALLOW_SIMULATED_TRACKING is true.
    if not settings.simulated_tracking_enabled:
        raise ForbiddenError(
            "Staging tracking simulator is not enabled in this environment.",
            code="TRACKING_SIMULATOR_DISABLED",
        )
    configured_key = settings.tracking_simulator_api_key
    if configured_key is None or not configured_key.get_secret_value().strip():
        raise ServiceUnavailableError(
            "Staging tracking simulator authentication is not configured.",
            code="TRACKING_SIMULATOR_NOT_CONFIGURED",
        )
    if not x_tracking_simulator_key or not hmac.compare_digest(
        x_tracking_simulator_key,
        configured_key.get_secret_value(),
    ):
        raise AuthenticationError("A valid tracking simulator key is required.", code="INVALID_SIMULATOR_CREDENTIALS")


@router.post(
    "/orders/{order_id}/advance",
    response_model=OrderOut,
    summary="Advance an existing order by one validated lifecycle step (staging only)",
)
def advance_staging_order(
    order_id: str,
    payload: SimulatedOrderTransitionRequest,
    _authorized: None = Depends(require_staging_simulator),
    db: Session = Depends(get_db),
) -> OrderOut:
    order = transition_order_status(
        db,
        order_id=order_id,
        expected_status=payload.expected_status,
        target_status=payload.target_status,
        source="staging_simulator",
        reason="Staging tracking simulator",
    )
    return serialize_order(db, order)
