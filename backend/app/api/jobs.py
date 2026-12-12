"""岗位档案的路由：列表、建档、状态流转、编辑、软删除、JD 解析。"""

from datetime import UTC, datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, field_serializer

from ..config import settings
from ..models import JobProfile
from ..services import job_parse
from ..services import jobs as job_service
from ..services import settings as settings_service
from ..services.jobs import COMPANY_MAX, JD_TEXT_MAX, TITLE_MAX
from .deps import CurrentUser, DbSession

router = APIRouter(prefix="/jobs", tags=["岗位档案"])


class JdParsedIn(BaseModel):
    responsibilities: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)


class JobIn(BaseModel):
    company: str = Field(min_length=1, max_length=COMPANY_MAX)
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    source: str = "text"
    status: str = "todo"
    jd_text: str | None = Field(default=None, max_length=JD_TEXT_MAX)
    jd_parsed: JdParsedIn = Field(default_factory=JdParsedIn)


class JobPatch(BaseModel):
    company: str | None = Field(default=None, max_length=COMPANY_MAX)
    title: str | None = Field(default=None, max_length=TITLE_MAX)
    source: str | None = None
    status: str | None = None
    jd_text: str | None = Field(default=None, max_length=JD_TEXT_MAX)
    jd_parsed: JdParsedIn | None = None


class JobOut(BaseModel):
    id: str
    company: str
    title: str
    source: str
    status: str
    responsibilities: list[str]
    requirements: list[str]
    keywords: list[str]
    jd_text: str | None
    created_at: datetime
    updated_at: datetime | None

    @field_serializer("created_at", "updated_at")
    def _serialize_moment(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC).isoformat()


class JobListOut(BaseModel):
    items: list[JobOut]
    limit: int
    count: int


class JdParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=JD_TEXT_MAX)


class JdParseOut(BaseModel):
    company: str
    title: str
    responsibilities: list[str]
    requirements: list[str]
    keywords: list[str]
    masked_text: str
    degraded: bool
    error: str | None


def _out(row: JobProfile) -> JobOut:
    parsed = job_service.jd_parsed_of(row)
    return JobOut(
        id=row.id,
        company=job_service.company_of(row),
        title=row.title,
        source=row.source,
        status=row.status,
        responsibilities=parsed["responsibilities"],
        requirements=parsed["requirements"],
        keywords=parsed["keywords"],
        jd_text=job_service.jd_text_of(row),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("", response_model=JobListOut)
def list_jobs(user: CurrentUser, db: DbSession) -> JobListOut:
    rows = job_service.list_jobs(db, user.id)
    return JobListOut(
        items=[_out(row) for row in rows],
        limit=settings.job_limit,
        count=len(rows),
    )


@router.post("", response_model=JobOut, status_code=201)
def create_job(payload: JobIn, user: CurrentUser, db: DbSession) -> JobOut:
    return _out(
        job_service.create_job(
            db,
            user.id,
            company=payload.company,
            title=payload.title,
            source=payload.source,
            status=payload.status,
            jd_text=payload.jd_text,
            jd_parsed=payload.jd_parsed.model_dump(),
        )
    )


@router.post("/parse", response_model=JdParseOut)
def parse_jd(payload: JdParseIn, user: CurrentUser, db: DbSession) -> JdParseOut:
    draft = job_parse.parse_jd_text(
        user.id,
        payload.text,
        mask_companies=settings_service.company_masking_enabled(db, user.id),
    )
    return JdParseOut(
        company=draft.company,
        title=draft.title,
        responsibilities=draft.responsibilities,
        requirements=draft.requirements,
        keywords=draft.keywords,
        masked_text=draft.masked_text,
        degraded=draft.degraded,
        error=draft.error,
    )


@router.patch("/{job_id}", response_model=JobOut)
def update_job(job_id: str, payload: JobPatch, user: CurrentUser, db: DbSession) -> JobOut:
    changes = payload.model_dump(exclude_unset=True)
    return _out(job_service.update_job(db, user.id, job_id, **changes))


@router.delete("/{job_id}", status_code=204)
def delete_job(job_id: str, user: CurrentUser, db: DbSession) -> Response:
    job_service.delete_job(db, user.id, job_id)
    return Response(status_code=204)
