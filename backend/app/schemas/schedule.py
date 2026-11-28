"""The availability calendar (final release)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.facility import Group, Section, Unit

# OPEN: free to request. BOOKED: a section confirmed a booking (the slot is held).
# REQUESTED: submitted but not decided yet; it doesn't block anyone, but may be taken soon.
# UNAVAILABLE: a past date.
CellStatus = Literal["OPEN", "BOOKED", "REQUESTED", "UNAVAILABLE"]


class CellBookingOut(BaseModel):
    """Who is using a cell. Staff see every booking; requesters see only their own."""

    request_id: int
    ref_no: str | None
    purpose: str
    applicant_name: str
    request_status: str
    decision: str  # CONFIRMED or PENDING


class ScheduleCellOut(BaseModel):
    date: date
    status: CellStatus
    mine: bool  # the signed-in user has a booking or request here
    requested_count: int  # undecided requests overlapping this cell
    bookable: bool  # can start a new request for this cell
    bookings: list[CellBookingOut]


class ScheduleSlotOut(BaseModel):
    slot_key: str
    label: str
    slot_type: Unit
    start: str | None
    end: str | None
    cells: list[ScheduleCellOut]


class ScheduleFacilityOut(BaseModel):
    id: int
    code: str
    name: str
    group: Group
    section: Section
    slots: list[ScheduleSlotOut]


class ScheduleOut(BaseModel):
    start: date
    days: list[date]
    today: date
    last_bookable_date: date
    is_staff: bool
    facilities: list[ScheduleFacilityOut]
