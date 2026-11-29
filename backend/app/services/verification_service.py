"""Govt./PSU proof documents (final release).

Rules:
- Only external (non-IIT) accounts can ask for the Govt./PSU rate, and only by uploading a
  proof document: a PDF, JPG or PNG of at most MAX_UPLOAD_MB.
- Until an admin approves it the account is PRIVATE, so the user can book and submit at the
  Private rate straight away. Requests submitted meanwhile keep the Private rate (rates are
  frozen at submission); drafts switch to the Govt./PSU rate once approved.
- Only admins approve or reject. Rejecting needs a reason. The user is emailed either way,
  and admins are emailed when a document is waiting.
- One document can wait for review at a time. After a rejection the user uploads a new one;
  older documents stay as history.
- A document can be opened only by its owner or an admin. Anyone else gets 404.
"""

import hashlib
import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, lazyload

from app.core.errors import AppError
from app.core.time import utc_now
from app.db.models import AdminAuditEvent, CategoryVerification, User
from app.schemas.verification import AdminVerificationListOut, AdminVerificationOut, VerificationOut
from app.services import auth_service, roles_service
from app.services.document_storage import LocalDocumentStorage, clean_filename, detect_type
from app.services.notification_service import Notifier


def verification_out(row: CategoryVerification) -> VerificationOut:
    return VerificationOut(
        id=row.id,
        status=row.status,
        requested_category=row.requested_category,
        original_filename=row.original_filename,
        content_type=row.content_type,
        size_bytes=row.size_bytes,
        uploaded_at=row.uploaded_at,
        review_remark=row.review_remark,
        reviewed_at=row.reviewed_at,
    )


def latest_for(db: Session, user_id: int) -> CategoryVerification | None:
    stmt = (
        select(CategoryVerification)
        .where(CategoryVerification.user_id == user_id)
        .order_by(CategoryVerification.uploaded_at.desc(), CategoryVerification.id.desc())
        .limit(1)
    )
    return db.scalars(stmt).first()


class VerificationService:
    def __init__(
        self,
        db: Session,
        storage: LocalDocumentStorage,
        *,
        iit_domain: str,
        max_bytes: int,
        notifier: Notifier | None = None,
    ) -> None:
        self.db = db
        self.storage = storage
        self.iit_domain = iit_domain
        self.max_bytes = max_bytes
        self.notifier = notifier

    # ----- requester -----

    def upload(self, user: User, filename: str | None, data: bytes) -> CategoryVerification:
        if auth_service.is_iit_email(user.email, self.iit_domain):
            raise AppError("CATEGORY_LOCKED", "IIT Ropar accounts always use the IIT rate.", 403)
        if user.rate_category == "GOVT":
            raise AppError("ALREADY_VERIFIED", "Your account already has the Govt./PSU rate.", 409)
        if self._pending(user.id) is not None:
            raise AppError(
                "VERIFICATION_PENDING",
                "Your document is already waiting for review. Please wait for the decision.",
                409,
            )
        if not data:
            raise AppError("EMPTY_FILE", "The file is empty.", 422, {"field": "file"})
        if len(data) > self.max_bytes:
            limit_mb = self.max_bytes // (1024 * 1024)
            raise AppError("FILE_TOO_LARGE", f"The file is larger than {limit_mb} MB.", 422, {"field": "file"})
        kind = detect_type(data)
        if kind is None:
            raise AppError("UNSUPPORTED_FILE", "Upload a PDF, JPG or PNG file.", 422, {"field": "file"})
        content_type, ext = kind

        stored_name = self.storage.save(data, ext)
        row = CategoryVerification(
            user_id=user.id,
            requested_category="GOVT",
            status="PENDING",
            original_filename=clean_filename(filename),
            stored_name=stored_name,
            content_type=content_type,
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        if user.rate_category is None:
            user.rate_category = "PRIVATE"  # usable straight away, at the Private rate
        self.db.add(row)
        try:
            self.db.flush()
            if self.notifier:
                key = f"verification-{row.id}"
                self.notifier.notify_account(
                    "VERIFICATION_RECEIVED", [user.email], key=key, name=user.name, email=user.email, path="/account"
                )
                self.notifier.notify_account(
                    "VERIFICATION_REVIEW_REQUIRED",
                    roles_service.emails_with_role(self.db, "ADMIN"),
                    key=key,
                    name="Admin",
                    email=user.email,
                    path="/admin?tab=verifications",
                    note=f"From {user.name} ({user.email}): {row.original_filename}",
                )
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            self.storage.delete(stored_name)
            raise AppError("VERIFICATION_PENDING", "Your document is already waiting for review.", 409) from None
        except Exception:
            self.db.rollback()
            self.storage.delete(stored_name)  # never leave an orphan file behind
            raise
        if self.notifier:
            self.notifier.send_queued()
        return row

    def latest(self, user: User) -> CategoryVerification | None:
        return latest_for(self.db, user.id)

    # ----- admin -----

    def list_all(self, status: str | None) -> AdminVerificationListOut:
        stmt = select(CategoryVerification).order_by(
            CategoryVerification.uploaded_at.desc(), CategoryVerification.id.desc()
        )
        if status:
            stmt = stmt.where(CategoryVerification.status == status)
        items = [self._admin_out(row) for row in self.db.scalars(stmt.limit(200))]
        pending = self.db.scalar(
            select(func.count()).select_from(CategoryVerification).where(CategoryVerification.status == "PENDING")
        )
        return AdminVerificationListOut(items=items, total=len(items), pending=pending or 0)

    def approve(self, admin: User, verification_id: int, remark: str | None) -> AdminVerificationOut:
        row = self._get_pending(verification_id)
        row.status = "APPROVED"
        row.review_remark = remark or None
        row.reviewed_by = admin.id
        row.reviewed_at = utc_now()
        user = self.db.get(User, row.user_id)
        previous = user.rate_category
        user.rate_category = "GOVT"
        changes = {"user": user.email, "category": {"from": previous, "to": "GOVT"}}
        self._audit(admin, "VERIFICATION_APPROVED", row, changes)
        if self.notifier:
            self.notifier.notify_account(
                "VERIFICATION_APPROVED", [user.email], key=f"verification-{row.id}", name=user.name, email=user.email,
                path="/account", note=remark or None,
            )
        return self._finish(row)

    def reject(self, admin: User, verification_id: int, reason: str) -> AdminVerificationOut:
        row = self._get_pending(verification_id)
        row.status = "REJECTED"
        row.review_remark = reason
        row.reviewed_by = admin.id
        row.reviewed_at = utc_now()
        user = self.db.get(User, row.user_id)
        self._audit(admin, "VERIFICATION_REJECTED", row, {"user": user.email, "reason": reason})
        if self.notifier:
            self.notifier.notify_account(
                "VERIFICATION_REJECTED", [user.email], key=f"verification-{row.id}", name=user.name, email=user.email,
                path="/account", note=f"Reason: {reason}",
            )
        return self._finish(row)

    # ----- documents -----

    def document(self, verification_id: int, viewer: User, is_admin: bool) -> tuple[Path, str, str]:
        """(path on disk, content type, original file name) if ``viewer`` may see it; otherwise 404."""
        row = self.db.get(CategoryVerification, verification_id)
        if row is None or (not is_admin and row.user_id != viewer.id):
            raise AppError("NOT_FOUND", "Document not found.", 404)
        path = self.storage.path(row.stored_name)
        if not path.is_file():
            raise AppError("FILE_MISSING", "The file is no longer on the server.", 404)
        return path, row.content_type, row.original_filename

    # ----- helpers -----

    def _pending(self, user_id: int) -> CategoryVerification | None:
        stmt = select(CategoryVerification).where(
            CategoryVerification.user_id == user_id, CategoryVerification.status == "PENDING"
        )
        return self.db.scalars(stmt).first()

    def _get_pending(self, verification_id: int) -> CategoryVerification:
        row = self.db.scalars(
            # Lock only this row. The reviewer is normally loaded with an outer join, and PostgreSQL
            # can't lock the nullable side of an outer join, so skip that join here.
            select(CategoryVerification)
            .options(lazyload(CategoryVerification.reviewer), lazyload(CategoryVerification.user))
            .where(CategoryVerification.id == verification_id)
            .with_for_update(of=CategoryVerification)
        ).first()
        if row is None:
            raise AppError("NOT_FOUND", "Verification not found.", 404)
        if row.status != "PENDING":
            raise AppError(
                "INVALID_STATE", f"This document was already {row.status.lower()}.", 409, {"status": row.status}
            )
        return row

    def _audit(self, admin: User, action: str, row: CategoryVerification, details: dict) -> None:
        self.db.add(
            AdminAuditEvent(
                actor_email=admin.email,
                action=action,
                entity="verification",
                entity_id=str(row.id),
                details=json.dumps(details, default=str, ensure_ascii=False),
            )
        )

    def _finish(self, row: CategoryVerification) -> AdminVerificationOut:
        self.db.commit()
        if self.notifier:
            self.notifier.send_queued()
        self.db.expire_all()
        return self._admin_out(self.db.get(CategoryVerification, row.id))

    def _admin_out(self, row: CategoryVerification) -> AdminVerificationOut:
        return AdminVerificationOut(
            **verification_out(row).model_dump(),
            user_id=row.user_id,
            user_name=row.user.name,
            user_email=row.user.email,
            current_category=row.user.rate_category,
            reviewed_by_name=row.reviewer.name if row.reviewer is not None else None,
        )
