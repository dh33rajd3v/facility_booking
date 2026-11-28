"""Availability calendar (final release). Any signed-in user can see it."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.time import today_ist
from app.db.models import User
from app.db.session import get_db
from app.schemas.facility import Group
from app.schemas.schedule import ScheduleOut
from app.services import roles_service
from app.services.schedule_service import MAX_DAYS, ScheduleService

router = APIRouter(prefix="/schedule", tags=["schedule"])


@router.get("", response_model=ScheduleOut)
def get_schedule(
    start: date | None = Query(default=None, description="First day (default: today)"),
    days: int = Query(default=7, ge=1, le=MAX_DAYS),
    group: Group | None = Query(default=None),
    facility_id: int | None = Query(default=None, gt=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduleOut:
    """Every active facility and slot for ``days`` days: OPEN, BOOKED, REQUESTED or UNAVAILABLE.

    Staff also see who booked each slot; everyone else sees only the status and their own requests.
    """
    roles = roles_service.active_roles(db, user.email)
    return ScheduleService(db).build(user, roles, start or today_ist(), days, group, facility_id)
