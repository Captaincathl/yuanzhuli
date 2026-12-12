"""设置与隐私的路由：额度、脱敏开关、外发预览、导出、删号。

设置页一次取齐四件事，避免前端为了一个页面串四个请求；开关与预览共用同一个
偏好，切换后不需要重启或重新登录。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, EmailStr, field_serializer

from ..services import export as export_service
from ..services import quota
from ..services import settings as settings_service
from .deps import CurrentUser, DbSession

router = APIRouter(prefix="/settings", tags=["设置与隐私"])


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    plan: str
    created_at: datetime
    email_verified_at: datetime | None

    @field_serializer("created_at", "email_verified_at")
    def _serialize_moment(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC).isoformat()


class QuotaOut(BaseModel):
    limit: int
    remaining: int
    resets_at: str


class PreferencesOut(BaseModel):
    mask_company_names: bool


class SettingsOut(BaseModel):
    account: AccountOut
    quota: QuotaOut
    preferences: PreferencesOut


class SettingsPatch(BaseModel):
    mask_company_names: bool


class PreviewMessageOut(BaseModel):
    role: str
    content: str


class PreviewOut(BaseModel):
    purpose: str
    model: str
    messages: list[PreviewMessageOut]
    placeholders: list[str]
    note: str


class DeleteAccountIn(BaseModel):
    email: EmailStr


def _settings_out(db: DbSession, user: CurrentUser) -> SettingsOut:
    snapshot = quota.quota_snapshot(db, user.id)
    return SettingsOut(
        account=AccountOut.model_validate(user),
        quota=QuotaOut(
            limit=int(snapshot["limit"]),
            remaining=int(snapshot["remaining"]),
            resets_at=str(snapshot["resets_at"]),
        ),
        preferences=PreferencesOut(
            mask_company_names=settings_service.company_masking_enabled(db, user.id)
        ),
    )


@router.get("", response_model=SettingsOut)
def get_settings(user: CurrentUser, db: DbSession) -> SettingsOut:
    return _settings_out(db, user)


@router.patch("", response_model=SettingsOut)
def update_settings(payload: SettingsPatch, user: CurrentUser, db: DbSession) -> SettingsOut:
    settings_service.update_preferences(
        db, user.id, mask_company_names=payload.mask_company_names
    )
    return _settings_out(db, user)


@router.get("/outbound-preview", response_model=PreviewOut)
def outbound_preview(user: CurrentUser, db: DbSession) -> PreviewOut:
    preview = settings_service.outbound_preview(db, user.id)
    return PreviewOut(
        purpose=preview.purpose,
        model=preview.model,
        messages=[
            PreviewMessageOut(role=message.get("role", "user"), content=message.get("content", ""))
            for message in preview.messages
        ],
        placeholders=list(preview.placeholders),
        note=preview.note,
    )


@router.get("/export")
def export_data(user: CurrentUser, db: DbSession) -> Response:
    bundle = export_service.build_export(db, user.id)
    filename = f"yuanzhuli-export-{quota.day_key()}.json"
    return Response(
        content=json.dumps(bundle, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/account", status_code=204)
def delete_account(
    payload: DeleteAccountIn, user: CurrentUser, db: DbSession
) -> Response:
    settings_service.delete_account_confirmed(db, user.id, payload.email)
    return Response(status_code=204)
