"""Govt./PSU proof documents attached to requests (final release): upload, submit, access, return."""

import pytest
from sqlalchemy import select

from app.db.models import Facility, RequestDocument
from tests.helpers import ACCEPT, draft_with, submitted

PDF = b"%PDF-1.4\n% test proof document\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
OFFICER = "officer@gov.in"
LINE = ("M5", 10, "FULL_DAY")


@pytest.fixture
def facility_ids(seeded_db) -> dict[str, int]:
    return dict(seeded_db.execute(select(Facility.code, Facility.id)).all())


@pytest.fixture
async def people(sign_in):
    return {
        "officer": await sign_in(OFFICER, category="GOVT", name="R. Officer"),
        "facility": await sign_in("facilities@iitrpr.ac.in", name="Facilities Desk", roles=("FACILITY",)),
        "academic": await sign_in("academic@iitrpr.ac.in", name="Academic Desk", roles=("ACADEMIC",)),
        "admin": await sign_in("admin@iitrpr.ac.in", name="Admin", roles=("ADMIN",)),
    }


async def upload(client, request_id: int, data: bytes = PDF, name: str = "PSU letter.pdf", kind="application/pdf"):
    return await client.post(f"/api/v1/requests/{request_id}/document", files={"file": (name, data, kind)})


async def govt_request(client, facility_ids) -> dict:
    """A submitted Govt./PSU request with a proof document."""
    draft = await draft_with(client, facility_ids, LINE)
    assert (await upload(client, draft["id"])).status_code == 201
    response = await client.post(f"/api/v1/requests/{draft['id']}/submit", json=ACCEPT)
    assert response.status_code == 200, response.text
    return response.json()


async def test_govt_request_cannot_be_submitted_without_a_document(people, facility_ids):
    me = people["officer"]
    draft = await draft_with(me, facility_ids, LINE)
    assert draft["needs_document"] is True and draft["document"] is None
    response = await me.post(f"/api/v1/requests/{draft['id']}/submit", json=ACCEPT)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "DOCUMENT_REQUIRED"
    assert response.json()["error"]["details"] == {"field": "document"}


async def test_upload_then_submit(people, facility_ids, settings, outbox):
    me = people["officer"]
    draft = await draft_with(me, facility_ids, LINE)
    response = await upload(me, draft["id"])
    assert response.status_code == 201, response.text
    doc = response.json()["document"]
    assert doc["original_filename"] == "PSU letter.pdf"
    assert doc["content_type"] == "application/pdf" and doc["size_bytes"] == len(PDF)

    files = list(settings.upload_path.iterdir())
    assert len(files) == 1 and files[0].suffix == ".pdf" and files[0].read_bytes() == PDF
    assert "PSU letter" not in files[0].name  # stored under a random name

    body = (await me.post(f"/api/v1/requests/{draft['id']}/submit", json=ACCEPT)).json()
    assert body["status"] == "SUBMITTED" and body["rate_category_snapshot"] == "GOVT"
    assert body["lines"][0]["rate"]["amount"] == 10000  # the Govt./PSU rate
    # Facilities is told to check the proof.
    assert "check the attached proof document" in outbox.to("facilities@iitrpr.ac.in")[-1].text


async def test_private_requests_need_no_document(sign_in, facility_ids):
    me = await sign_in("events@company.com", category="PRIVATE")
    draft = await draft_with(me, facility_ids, LINE)
    assert draft["needs_document"] is False
    response = await upload(me, draft["id"])
    assert response.status_code == 409 and response.json()["error"]["code"] == "DOCUMENT_NOT_NEEDED"
    assert (await submitted(me, facility_ids, LINE))["status"] == "SUBMITTED"


@pytest.mark.parametrize(
    ("data", "name", "code"),
    [
        (b"MZ\x90\x00 pretend this is a pdf", "proof.pdf", "UNSUPPORTED_FILE"),  # judged by content, not name
        (b"just text", "proof.txt", "UNSUPPORTED_FILE"),
        (b"", "empty.pdf", "EMPTY_FILE"),
        (b"%PDF-" + b"0" * (5 * 1024 * 1024), "big.pdf", "FILE_TOO_LARGE"),
    ],
    # Short names: the default id would contain the 5 MB payload, which breaks pytest on Windows.
    ids=["exe-named-pdf", "text-file", "empty", "too-large"],
)
async def test_bad_files_are_refused(people, facility_ids, settings, data, name, code):
    me = people["officer"]
    draft = await draft_with(me, facility_ids, LINE)
    response = await upload(me, draft["id"], data, name)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert not settings.upload_path.exists() or not any(settings.upload_path.iterdir())


async def test_uploading_again_replaces_the_document(people, facility_ids, settings, seeded_db):
    me = people["officer"]
    draft = await draft_with(me, facility_ids, LINE)
    await upload(me, draft["id"])
    response = await upload(me, draft["id"], PNG, "id card.png", "image/png")
    assert response.status_code == 201
    assert response.json()["document"]["original_filename"] == "id card.png"
    files = list(settings.upload_path.iterdir())
    assert len(files) == 1 and files[0].read_bytes() == PNG  # the old file is gone
    assert len(seeded_db.scalars(select(RequestDocument)).all()) == 1


async def test_document_is_fixed_once_submitted(people, facility_ids):
    me = people["officer"]
    request = await govt_request(me, facility_ids)
    response = await upload(me, request["id"], PNG, "other.png", "image/png")
    assert response.status_code == 409 and response.json()["error"]["code"] == "REQUEST_NOT_EDITABLE"


async def test_facilities_returns_and_requester_uploads_a_better_one(people, facility_ids, outbox):
    me, facility = people["officer"], people["facility"]
    request = await govt_request(me, facility_ids)
    response = await facility.post(
        f"/api/v1/requests/{request['id']}/return", json={"reason": "The letter is unsigned. Upload a signed copy."}
    )
    assert response.status_code == 200
    assert "unsigned" in outbox.to(OFFICER)[-1].text

    assert (await upload(me, request["id"], PNG, "signed.png", "image/png")).status_code == 201
    again = await me.post(f"/api/v1/requests/{request['id']}/submit", json=ACCEPT)
    assert again.status_code == 200 and again.json()["ref_no"] == request["ref_no"]
    assert (await facility.get(f"/api/v1/workflow/requests/{request['id']}/document")).content == PNG


async def test_only_the_requester_and_facilities_can_open_it(people, facility_ids, sign_in):
    me = people["officer"]
    request = await govt_request(me, facility_ids)
    rid = request["id"]

    own = await me.get(f"/api/v1/requests/{rid}/document")
    assert own.status_code == 200 and own.content == PDF
    assert own.headers["content-type"] == "application/pdf"
    assert own.headers["x-content-type-options"] == "nosniff"
    assert own.headers["cache-control"] == "no-store"

    staff = await people["facility"].get(f"/api/v1/workflow/requests/{rid}/document")
    assert staff.status_code == 200 and staff.content == PDF
    view = (await people["facility"].get(f"/api/v1/workflow/requests/{rid}")).json()
    assert view["request"]["document"]["original_filename"] == "PSU letter.pdf"

    # Other desks and the admin can't open it, and don't see its details.
    await people["facility"].post(f"/api/v1/requests/{rid}/forward", json={})
    for desk in (people["academic"], people["admin"]):
        assert (await desk.get(f"/api/v1/workflow/requests/{rid}/document")).status_code == 403
        view = (await desk.get(f"/api/v1/workflow/requests/{rid}")).json()
        assert view["request"]["needs_document"] is True and view["request"]["document"] is None

    other = await sign_in("someone@gmail.com", category="GOVT")
    assert (await other.get(f"/api/v1/requests/{rid}/document")).status_code == 404


async def test_facilities_never_sees_drafts(people, facility_ids):
    draft = await draft_with(people["officer"], facility_ids, LINE)
    await upload(people["officer"], draft["id"])
    response = await people["facility"].get(f"/api/v1/workflow/requests/{draft['id']}/document")
    assert response.status_code == 404


async def test_deleting_a_draft_deletes_its_document(people, facility_ids, settings):
    me = people["officer"]
    draft = await draft_with(me, facility_ids, LINE)
    await upload(me, draft["id"])
    assert len(list(settings.upload_path.iterdir())) == 1
    assert (await me.delete(f"/api/v1/requests/{draft['id']}")).status_code == 204
    assert list(settings.upload_path.iterdir()) == []


async def test_upload_needs_csrf_header(people, facility_ids):
    me = people["officer"]
    draft = await draft_with(me, facility_ids, LINE)
    response = await me.post(
        f"/api/v1/requests/{draft['id']}/document",
        files={"file": ("p.pdf", PDF, "application/pdf")},
        headers={"X-CSRF-Token": "wrong"},
    )
    assert response.status_code == 403
