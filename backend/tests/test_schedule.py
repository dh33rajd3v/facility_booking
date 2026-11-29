"""Availability calendar (final release): cell statuses, privacy and validation."""

import pytest
from sqlalchemy import select

from app.db.models import Facility
from tests.helpers import day, decide, forwarded, submitted


@pytest.fixture
def facility_ids(seeded_db) -> dict[str, int]:
    return dict(seeded_db.execute(select(Facility.code, Facility.id)).all())


@pytest.fixture
async def people(sign_in):
    return {
        "requester": await sign_in("events@company.com", name="Asha Rao"),
        "other": await sign_in("someone@gmail.com", name="Other Person"),
        "facility": await sign_in("facilities@iitrpr.ac.in", name="Facilities", roles=("FACILITY",)),
        "academic": await sign_in("academic@iitrpr.ac.in", name="Academic", roles=("ACADEMIC",)),
    }


async def schedule(client, start: str, days: int = 1, **params):
    response = await client.get("/api/v1/schedule", params={"start": start, "days": days, **params})
    assert response.status_code == 200, response.text
    return response.json()


def cell(body: dict, code: str, slot_key: str, index: int = 0) -> dict:
    facility = next(f for f in body["facilities"] if f["code"] == code)
    slot = next(s for s in facility["slots"] if s["slot_key"] == slot_key)
    return slot["cells"][index]


async def test_everything_is_open_by_default(people):
    body = await schedule(people["requester"], day(3), days=7)
    assert len(body["days"]) == 7 and body["is_staff"] is False
    statuses = {c["status"] for f in body["facilities"] for s in f["slots"] for c in s["cells"]}
    assert statuses == {"OPEN"}
    assert cell(body, "M5", "FULL_DAY")["bookable"] is True


async def test_requested_then_booked(people, facility_ids):
    request = await forwarded(people["requester"], people["facility"], facility_ids, ("M5", 5, "FULL_DAY"))

    # Undecided: REQUESTED. The requester sees it as theirs; others see only the status.
    mine = cell(await schedule(people["requester"], day(5)), "M5", "FULL_DAY")
    assert (mine["status"], mine["mine"], mine["requested_count"]) == ("REQUESTED", True, 1)
    assert mine["bookings"][0]["ref_no"] == request["ref_no"]
    theirs = cell(await schedule(people["other"], day(5)), "M5", "FULL_DAY")
    assert (theirs["status"], theirs["mine"], theirs["bookings"]) == ("REQUESTED", False, [])
    assert theirs["bookable"] is True  # a pending request doesn't block others

    await decide(people["academic"], request["id"], request["lines"][0]["id"], "CONFIRMED")
    booked = cell(await schedule(people["other"], day(5)), "M5", "FULL_DAY")
    assert (booked["status"], booked["bookable"], booked["bookings"]) == ("BOOKED", False, [])

    # Staff see who booked it.
    staff_view = cell(await schedule(people["facility"], day(5)), "M5", "FULL_DAY")
    assert staff_view["bookings"][0]["applicant_name"] == "R. Mehta"
    assert staff_view["bookings"][0]["decision"] == "CONFIRMED"


async def test_full_day_booking_blocks_the_halves(people, facility_ids):
    request = await forwarded(people["requester"], people["facility"], facility_ids, ("AUDI_COMPLETE", 6, "FULL_DAY"))
    await decide(people["academic"], request["id"], request["lines"][0]["id"], "CONFIRMED")
    body = await schedule(people["other"], day(6), group="AUDITORIUM")
    assert {cell(body, "AUDI_COMPLETE", key)["status"] for key in ("FULL_DAY", "FIRST_HALF", "SECOND_HALF")} == {
        "BOOKED"
    }


async def test_rejected_and_draft_lines_leave_the_slot_open(people, facility_ids):
    request = await forwarded(people["requester"], people["facility"], facility_ids, ("M5", 7, "FULL_DAY"))
    await decide(people["academic"], request["id"], request["lines"][0]["id"], "REJECTED", "Exams")
    assert cell(await schedule(people["other"], day(7)), "M5", "FULL_DAY")["status"] == "OPEN"
    await submitted(people["other"], facility_ids, ("M6", 7, "FULL_DAY"))  # submitted -> requested
    body = await schedule(people["requester"], day(7))
    assert cell(body, "M6", "FULL_DAY")["status"] == "REQUESTED"


async def test_past_days_are_unavailable(people):
    c = cell(await schedule(people["requester"], day(-2)), "M5", "FULL_DAY")
    assert (c["status"], c["bookable"]) == ("UNAVAILABLE", False)


async def test_filters(people, facility_ids):
    body = await schedule(people["requester"], day(1), group="SPORTS")
    assert body["facilities"] and {f["group"] for f in body["facilities"]} == {"SPORTS"}
    one = await schedule(people["requester"], day(1), facility_id=facility_ids["M5"])
    assert [f["code"] for f in one["facilities"]] == ["M5"]


@pytest.mark.parametrize("params", [{"days": 0}, {"days": 15}, {"group": "POOL"}, {"start": "not-a-date"}])
async def test_invalid_queries(people, params):
    response = await people["requester"].get("/api/v1/schedule", params={"start": day(1), **params})
    assert response.status_code == 422


async def test_too_far_ahead_and_sign_in_required(people, client):
    response = await people["requester"].get("/api/v1/schedule", params={"start": day(400)})
    assert response.status_code == 422
    assert (await client.get("/api/v1/schedule")).status_code == 401
