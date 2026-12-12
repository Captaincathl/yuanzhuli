"""模型包：导入即注册到 Base.metadata，Alembic 与环境共用同一份元数据。"""

from .auth import DeletedAccount, Identity, LoginCode, RefreshToken, User
from .base import new_id, utcnow
from .interview import AssessmentPoint, DebriefReport, InterviewSession, QuotaDay, Turn
from .job import JobProfile
from .question import PracticeRecord, Question
from .resume import ResumeProfile
from .rubric import RubricAnchor, RubricVersion
from .study_plan import StudyPlan, StudyPlanAddition, StudyPlanDay

__all__ = [
    "AssessmentPoint",
    "DebriefReport",
    "DeletedAccount",
    "Identity",
    "InterviewSession",
    "JobProfile",
    "LoginCode",
    "PracticeRecord",
    "Question",
    "QuotaDay",
    "RefreshToken",
    "ResumeProfile",
    "RubricAnchor",
    "RubricVersion",
    "StudyPlan",
    "StudyPlanAddition",
    "StudyPlanDay",
    "Turn",
    "User",
    "new_id",
    "utcnow",
]
