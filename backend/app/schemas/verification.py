"""Govt./PSU proof documents: what the user and the admin see."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VerificationStatus = Literal["PENDING", "APPROVED", "REJECTED"]


class VerificationOut(BaseModel):
    id: int
    status: VerificationStatus
    requested_category: Literal["GOVT"]
    original_filename: str
    content_type: str
    size_bytes: int
    uploaded_at: datetime
    review_remark: str | None
    reviewed_at: datetime | None


class AdminVerificationOut(VerificationOut):
    user_id: int
    user_name: str
    user_email: str
    current_category: str | None
    reviewed_by_name: str | None


class AdminVerificationListOut(BaseModel):
    items: list[AdminVerificationOut]
    total: int
    pending: int


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    remark: str | None = Field(default=None, max_length=1000)


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=1000)
