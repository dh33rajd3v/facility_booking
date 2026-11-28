"""Availability calendar (final release): what is open, booked or requested, by facility, slot and day.

How a cell's status is decided (one facility, one slot, one day):
1. BOOKED      - a confirmed booking overlaps the slot's time (it holds the slot).
                 A confirmed full day also makes that day's half-day and 3-hour slots BOOKED.
2. UNAVAILABLE - the date is in the past.
3. REQUESTED   - someone has submitted a request for an overlapping time that no section has
                 decided yet. It doesn't block anyone: the first confirmation wins.
4. OPEN        - nothing above.
``mine`` marks cells where the signed-in user has a booking or request.

Privacy: staff see who booked each cell (reference, event, requester); everyone else sees
only the status, plus the details of their own requests.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.time import today_ist
from app.db.models import BookingRequest, RequestLine, Reservation, SlotWindow, User
from app.repositories.facilities import FacilityRepository
from app.schemas.schedule import CellBookingOut, ScheduleCellOut, ScheduleFacilityOut, ScheduleOut, ScheduleSlotOut
from app.services.availability_service import slot_range
from app.services.request_service import MAX_DAYS_AHEAD

MAX_DAYS = 14
STAFF_ROLES = {"FACILITY", "ACADEMIC", "SPORTS", "ESTATE", "ADMIN"}
OPEN_REQUEST_STATUSES = ("SUBMITTED", "RETURNED", "WITH_SECTION")


def _overlaps(a: Range[datetime], b: Range[datetime]) -> bool:
    return a.lower < b.upper and b.lower < a.upper


def _hhmm(value) -> str | None:
    return value.strftime("%H:%M") if value else None


def _slot_order(slot: SlotWindow) -> tuple:
    # Whole-day slots first, then by start time.
    return (slot.start_time is not None, slot.start_time or datetime.min.time(), slot.slot_key)


class ScheduleService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.facilities = FacilityRepository(db)

    def build(
        self,
        viewer: User,
        roles: list[str],
        start: date,
        days: int,
        group: str | None = None,
        facility_id: int | None = None,
    ) -> ScheduleOut:
        today = today_ist()
        last = today + timedelta(days=MAX_DAYS_AHEAD)
        if not 1 <= days <= MAX_DAYS:
            raise AppError("INVALID_RANGE", f"Show between 1 and {MAX_DAYS} days.", 422, {"field": "days"})
        if start > last:
            raise AppError("DATE_TOO_FAR", f"The calendar goes up to {MAX_DAYS_AHEAD} days ahead.", 422)
        if start < today - timedelta(days=MAX_DAYS_AHEAD):
            raise AppError("DATE_TOO_OLD", "That date is too far in the past.", 422)
        is_staff = bool(STAFF_ROLES & set(roles))
        day_list = [start + timedelta(days=i) for i in range(days)]
        end = day_list[-1] + timedelta(days=1)

        facilities = [
            f
            for f in self.facilities.list_facilities(active=True)
            if (group is None or f.facility_group == group) and (facility_id is None or f.id == facility_id)
        ]
        if facility_id is not None and not facilities:
            raise AppError("INVALID_FACILITY", "Facility not found.", 404)
        ids = [f.id for f in facilities]
        slots_by_facility: dict[int, list[SlotWindow]] = defaultdict(list)
        for slot in self.facilities.active_slot_windows_for(ids) if ids else []:
            slots_by_facility[slot.facility_id].append(slot)

        booked = self._confirmed(ids, start, end)
        requested = self._undecided(ids, start, end)

        out = []
        for facility in facilities:
            slots = sorted(slots_by_facility[facility.id], key=_slot_order)
            fac_booked, fac_requested = booked[facility.id], requested[facility.id]
            out.append(
                ScheduleFacilityOut(
                    id=facility.id,
                    code=facility.code,
                    name=facility.name,
                    group=facility.facility_group,
                    section=facility.section,
                    slots=[
                        ScheduleSlotOut(
                            slot_key=slot.slot_key,
                            label=slot.label,
                            slot_type=slot.slot_type,
                            start=_hhmm(slot.start_time),
                            end=_hhmm(slot.end_time),
                            cells=[
                                self._cell(day, slot, fac_booked, fac_requested, viewer, is_staff, today, last)
                                for day in day_list
                            ],
                        )
                        for slot in slots
                    ],
                )
            )
        return ScheduleOut(
            start=start, days=day_list, today=today, last_bookable_date=last, is_staff=is_staff, facilities=out
        )

    # ----- data -----

    def _confirmed(self, ids: list[int], start: date, end: date) -> dict[int, list[tuple[Range, RequestLine]]]:
        """Confirmed bookings (reservations) overlapping the window, by facility."""
        result: dict[int, list[tuple[Range, RequestLine]]] = defaultdict(list)
        if not ids:
            return result
        window = Range(datetime.combine(start, datetime.min.time()), datetime.combine(end, datetime.min.time()))
        stmt = (
            select(Reservation, RequestLine)
            .join(RequestLine, RequestLine.id == Reservation.request_line_id)
            .where(Reservation.facility_id.in_(ids), Reservation.during.overlaps(window))
        )
        for reservation, line in self.db.execute(stmt):
            result[reservation.facility_id].append((reservation.during, line))
        return result

    def _undecided(self, ids: list[int], start: date, end: date) -> dict[int, list[tuple[Range, RequestLine]]]:
        """Submitted lines no section has decided yet, by facility."""
        result: dict[int, list[tuple[Range, RequestLine]]] = defaultdict(list)
        if not ids:
            return result
        stmt = (
            select(RequestLine)
            .join(BookingRequest, BookingRequest.id == RequestLine.request_id)
            .where(
                RequestLine.facility_id.in_(ids),
                RequestLine.booking_date >= start,
                RequestLine.booking_date < end,
                RequestLine.decision == "PENDING",
                BookingRequest.status.in_(OPEN_REQUEST_STATUSES),
            )
        )
        for line in self.db.scalars(stmt):
            result[line.facility_id].append((slot_range(line.booking_date, line.slot), line))
        return result

    # ----- one cell -----

    def _cell(
        self,
        day: date,
        slot: SlotWindow,
        booked: list[tuple[Range, RequestLine]],
        requested: list[tuple[Range, RequestLine]],
        viewer: User,
        is_staff: bool,
        today: date,
        last: date,
    ) -> ScheduleCellOut:
        wanted = slot_range(day, slot)
        hits_booked = [line for during, line in booked if _overlaps(wanted, during)]
        hits_requested = [line for during, line in requested if _overlaps(wanted, during)]
        if hits_booked:
            status = "BOOKED"
        elif day < today:
            status = "UNAVAILABLE"
        elif hits_requested:
            status = "REQUESTED"
        else:
            status = "OPEN"
        lines = hits_booked + hits_requested
        mine = any(line.request.user_id == viewer.id for line in lines)
        visible = lines if is_staff else [line for line in lines if line.request.user_id == viewer.id]
        return ScheduleCellOut(
            date=day,
            status=status,
            mine=mine,
            requested_count=len(hits_requested),
            bookable=status in ("OPEN", "REQUESTED") and today <= day <= last,
            bookings=[
                CellBookingOut(
                    request_id=line.request_id,
                    ref_no=line.request.ref_no,
                    purpose=line.request.purpose,
                    applicant_name=line.request.applicant_name,
                    request_status=line.request.status,
                    decision=line.decision,
                )
                for line in visible
            ],
        )

