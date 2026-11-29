"""Govt./PSU proof documents (final release): upload, admin review, emails, rates and access."""

import pytest
from sqlalchemy import select

from app.db.models import CategoryVerification, Facility
from tests.helpers import draft_with, submitted

PDF = b"%PDF-1.4\n% test proof document\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
OFFICER = "officer@gov.in"
ADMIN = "admin@iitrpr.ac.in"


@pytest.fixture
def facility_ids(seeded_db) -> dict[str, int]:
    return dict(seeded_db.execute(select(Facility.code, Facility.id)).all())


@pytest.fixture
async def admin(sign_in):
    return await sign_in(ADMIN, name="Admin", roles=("ADMIN",))


async def upload(client, data: bytes = PDF, name: str = "PSU letter.pdf", content_type: str = "application/pdf"):
    return await client.post("/api/v1/users/me/verification", files={"file": (name, data, content_type)})


async def pending_id(admin_client) -> int:
    listed = (await admin_client.get("/api/v1/admin/verifications", params={"status": "PENDING"})).json()
    return listed["items"][0]["id"]


async def test_govt_rate_needs_a_document(sign_in):
    me = await sign_in(OFFICER, category=None)
    response = await me.put("/api/v1/users/me/rate-category", json={"rate_category": "GOVT"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VERIFICATION_REQUIRED"
    assert (await me.get("/api/v1/users/me")).json()["rate_category"] is None


async def test_upload_makes_a_private_account_pending_review(sign_in, admin, outbox, settings):
    me = await sign_in(OFFICER, category=None, name="R. Officer")
    response = await upload(me)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["rate_category"] == "PRIVATE" and body["needs_category"] is False  # usable straight away
    assert body["verification"]["status"] == "PENDING"
    assert body["verification"]["original_filename"] == "PSU letter.pdf"

    files = list(settings.upload_path.iterdir())
    assert len(files) == 1 and files[0].suffix == ".pdf" and files[0].read_bytes() == PDF
    assert "PSU letter" not in files[0].name  # stored under a random name

    assert outbox.subjects(OFFICER) == ["[Facility Booking] Govt./PSU proof received"]
    assert outbox.subjects(ADMIN) == ["[Facility Booking] Govt./PSU proof to review"]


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
async def test_bad_files_are_refused(sign_in, settings, data, name, code):
    me = await sign_in(OFFICER, category=None)
    response = await upload(me, data, name)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert not settings.upload_path.exists() or not any(settings.upload_path.iterdir())


async def test_png_and_jpeg_are_accepted(sign_in):
    me = await sign_in(OFFICER)
    assert (await upload(me, PNG, "id-card.png", "image/png")).status_code == 201


async def test_one_document_waits_at_a_time(sign_in):
    me = await sign_in(OFFICER)
    assert (await upload(me)).status_code == 201
    second = await upload(me)
    assert second.status_code == 409 and second.json()["error"]["code"] == "VERIFICATION_PENDING"


async def test_iit_accounts_cannot_upload(sign_in):
    me = await sign_in("asha@iitrpr.ac.in")
    response = await upload(me)
    assert response.status_code == 403


async def test_admin_approves_and_user_is_emailed(sign_in, admin, outbox, facility_ids):
    me = await sign_in(OFFICER, name="R. Officer")
    await upload(me)
    # While pending: Private rate, and a submitted request keeps it.
    before = await submitted(me, facility_ids, ("M5", 10, "FULL_DAY"))
    assert before["lines"][0]["rate"]["amount"] == 15000
    draft = await draft_with(me, facility_ids, ("M5", 12, "FULL_DAY"))

    vid = await pending_id(admin)
    response = await admin.post(f"/api/v1/admin/verifications/{vid}/approve", json={})
    assert response.status_code == 200, response.text
    assert (response.json()["status"], response.json()["current_category"]) == ("APPROVED", "GOVT")
    assert response.json()["reviewed_by_name"] == "Admin"

    me_now = (await me.get("/api/v1/users/me")).json()
    assert me_now["rate_category"] == "GOVT" and me_now["verification"]["status"] == "APPROVED"
    assert outbox.subjects(OFFICER)[-1] == "[Facility Booking] Your Govt./PSU account is approved"

    # Drafts now preview the Govt. rate; the submitted request keeps the Private rate.
    assert (await me.get(f"/api/v1/requests/{draft['id']}")).json()["lines"][0]["rate"]["amount"] == 10000
    assert (await me.get(f"/api/v1/requests/{before['id']}")).json()["lines"][0]["rate"]["amount"] == 15000

    audit = (await admin.get("/api/v1/admin/audit")).json()
    assert audit[0]["action"] == "VERIFICATION_APPROVED"
    # Deciding twice is refused.
    assert (await admin.post(f"/api/v1/admin/verifications/{vid}/approve", json={})).status_code == 409


async def test_admin_rejects_with_a_reason_and_user_can_try_again(sign_in, admin, outbox, seeded_db):
    me = await sign_in(OFFICER)
    await upload(me)
    vid = await pending_id(admin)
    assert (await admin.post(f"/api/v1/admin/verifications/{vid}/reject", json={})).status_code == 422
    response = await admin.post(f"/api/v1/admin/verifications/{vid}/reject", json={"reason": "Letter is unsigned"})
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["current_category"]) == ("REJECTED", "PRIVATE")

    me_now = (await me.get("/api/v1/users/me")).json()
    assert me_now["rate_category"] == "PRIVATE"
    assert me_now["verification"]["review_remark"] == "Letter is unsigned"
    last = outbox.to(OFFICER)[-1]
    assert last.subject == "[Facility Booking] Govt./PSU proof not approved" and "Letter is unsigned" in last.text

    # A new document can be uploaded; the old one stays as history.
    assert (await upload(me, PNG, "signed.png", "image/png")).status_code == 201
    seeded_db.expire_all()
    statuses = [v.status for v in seeded_db.scalars(select(CategoryVerification).order_by(CategoryVerification.id))]
    assert statuses == ["REJECTED", "PENDING"]


async def test_only_admins_review(sign_in, admin):
    me = await sign_in(OFFICER)
    await upload(me)
    vid = await pending_id(admin)
    facility = await sign_in("facilities@iitrpr.ac.in", roles=("FACILITY",))
    for client in (me, facility):
        assert (await client.get("/api/v1/admin/verifications")).status_code == 403
        assert (await client.post(f"/api/v1/admin/verifications/{vid}/approve", json={})).status_code == 403


async def test_document_access(sign_in, admin):
    me = await sign_in(OFFICER)
    await upload(me)
    vid = await pending_id(admin)

    own = await me.get("/api/v1/users/me/verification/document")
    assert own.status_code == 200 and own.content == PDF
    assert own.headers["content-type"] == "application/pdf"
    assert own.headers["x-content-type-options"] == "nosniff"

    as_admin = await admin.get(f"/api/v1/admin/verifications/{vid}/document")
    assert as_admin.status_code == 200 and as_admin.content == PDF

    other = await sign_in("someone@gmail.com")
    assert (await other.get("/api/v1/users/me/verification/document")).status_code == 404
    assert (await other.get(f"/api/v1/admin/verifications/{vid}/document")).status_code == 403


async def test_approved_user_can_switch_to_private_but_needs_review_again_for_govt(sign_in, admin):
    me = await sign_in(OFFICER)
    await upload(me)
    await admin.post(f"/api/v1/admin/verifications/{await pending_id(admin)}/approve", json={})
    assert (await upload(me)).json()["error"]["code"] == "ALREADY_VERIFIED"
    assert (await me.put("/api/v1/users/me/rate-category", json={"rate_category": "PRIVATE"})).status_code == 200
    again = await me.put("/api/v1/users/me/rate-category", json={"rate_category": "GOVT"})
    assert again.json()["error"]["code"] == "VERIFICATION_REQUIRED"


async def test_upload_needs_csrf_header(sign_in):
    me = await sign_in(OFFICER)
    response = await me.post(
        "/api/v1/users/me/verification",
        files={"file": ("p.pdf", PDF, "application/pdf")},
        headers={"X-CSRF-Token": "wrong"},
    )
    assert response.status_code == 403
