"""简历档案的路由：列表、建档、改名/编辑、解析、复制、设默认、软删除。"""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, field_serializer

from ..config import settings
from ..models import ResumeProfile
from ..services import resume_content, resume_parse
from ..services import resumes as resume_service
from ..services.resume_parse import RAW_TEXT_MAX
from ..services.resumes import DIRECTION_MAX, NAME_MAX
from .deps import CurrentUser, DbSession

router = APIRouter(prefix="/resumes", tags=["简历档案"])


class ResumeIn(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX)
    direction: str | None = Field(default=None, max_length=DIRECTION_MAX)


class ResumePatch(BaseModel):
    name: str | None = Field(default=None, max_length=NAME_MAX)
    direction: str | None = Field(default=None, max_length=DIRECTION_MAX)
    parsed: dict[str, Any] | None = None
    is_default: bool | None = None


class ResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    direction: str | None
    is_default: bool
    parsed: dict[str, Any]
    created_at: datetime
    updated_at: datetime | None

    @field_serializer("created_at", "updated_at")
    def _serialize_moment(self, value: datetime | None) -> str | None:
        # 库里是朴素 UTC，出站必须带时区，前端才不会差 8 小时。
        if value is None:
            return None
        return value.replace(tzinfo=UTC).isoformat()


class ResumeListOut(BaseModel):
    items: list[ResumeOut]
    limit: int
    count: int
    default_id: str | None


class ParseIn(BaseModel):
    resume_id: str
    text: str = Field(min_length=1, max_length=RAW_TEXT_MAX)


class ParseOut(BaseModel):
    parsed: dict[str, Any]
    masked_text: str
    cached: bool
    degraded: bool
    error: str | None


def _out(row: ResumeProfile) -> ResumeOut:
    return ResumeOut(
        id=row.id,
        name=row.name,
        direction=row.direction,
        is_default=bool(row.is_default),
        parsed=resume_content.open_parsed(row.parsed, row.secrets_enc),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("", response_model=ResumeListOut)
def list_resumes(user: CurrentUser, db: DbSession) -> ResumeListOut:
    rows = resume_service.list_resumes(db, user.id)
    return ResumeListOut(
        items=[_out(row) for row in rows],
        limit=settings.resume_limit,
        count=len(rows),
        default_id=next((row.id for row in rows if row.is_default), None),
    )


@router.post("", response_model=ResumeOut, status_code=201)
def create_resume(payload: ResumeIn, user: CurrentUser, db: DbSession) -> ResumeOut:
    return _out(
        resume_service.create_resume(
            db,
            user.id,
            name=payload.name,
            direction=payload.direction,
        )
    )


@router.post("/parse", response_model=ParseOut)
def parse_resume(payload: ParseIn, user: CurrentUser, db: DbSession) -> ParseOut:
    draft = resume_parse.parse_resume_text(db, user.id, payload.resume_id, payload.text)
    return ParseOut(
        parsed=draft.parsed,
        masked_text=draft.masked_text,
        cached=draft.cached,
        degraded=draft.degraded,
        error=draft.error,
    )


@router.patch("/{resume_id}", response_model=ResumeOut)
def update_resume(
    resume_id: str, payload: ResumePatch, user: CurrentUser, db: DbSession
) -> ResumeOut:
    changes = payload.model_dump(exclude_unset=True)
    return _out(resume_service.update_resume(db, user.id, resume_id, **changes))


@router.delete("/{resume_id}", status_code=204)
def delete_resume(resume_id: str, user: CurrentUser, db: DbSession) -> Response:
    resume_service.delete_resume(db, user.id, resume_id)
    return Response(status_code=204)


@router.post("/{resume_id}/copy", response_model=ResumeOut, status_code=201)
def copy_resume(resume_id: str, user: CurrentUser, db: DbSession) -> ResumeOut:
    return _out(resume_service.copy_resume(db, user.id, resume_id))
