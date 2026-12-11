"""评分口径的读写口：发布、读取当前版本、校验能否用于新会话。

规则来自 ADR-0002 与不变量 I14/I15：
- 锚点是产品内容，发布后只读；要改口径就新增版本，不修改旧版本。
- 会话通过 `scoring_version` 挂到某一版上，老会话读的永远是它创建时那把尺子。
- `draft` 版本可以被建、被查看，但不能被新会话引用。

只读约束在 ORM 事件里强制执行，因为「没人会去改已发布的锚点」不是一条能靠自觉维持的规则。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import resources

from sqlalchemy import event, select, update
from sqlalchemy.orm import Session

from ..models.rubric import RubricAnchor, RubricVersion

DIMENSIONS: tuple[str, ...] = ("project_depth", "technical", "communication")
DIMENSION_LABELS: Mapping[str, str] = {
    "project_depth": "项目深度",
    "technical": "技术准确性",
    "communication": "表达结构",
}
SCORES: tuple[int, ...] = (1, 2, 3, 4, 5)
DEFAULT_VERSION = "v1"
STATUSES: tuple[str, ...] = ("draft", "active", "retired")


class RubricError(Exception):
    """评分口径相关错误的基类。"""


class InvalidManifest(RubricError):
    """内置口径内容不合规：缺档、重档、维度或分数越界。"""


class VersionExists(RubricError):
    """版本已存在；改口径只能新增版本。"""


class UnknownVersion(RubricError):
    """查了一个不存在的版本。"""


class NoActiveVersion(RubricError):
    """没有任何生效中的版本，评分无从下手。"""


class UnscorableVersion(RubricError):
    """版本存在但还不能用于新会话（draft）。"""


class RubricImmutable(RubricError):
    """已发布版本的锚点不可改、不可删。"""


@dataclass(frozen=True)
class Anchor:
    dimension: str
    score: int
    text: str


@dataclass(frozen=True)
class Manifest:
    """一版口径的内容，来源是一个 JSON 文件，不是运行时输入。"""

    version: str
    note: str | None
    anchors: tuple[Anchor, ...]


@dataclass(frozen=True)
class Rubric:
    version: str
    note: str | None
    status: str
    anchors: Mapping[str, Mapping[int, str]]

    def anchor(self, dimension: str, score: int) -> str:
        try:
            return self.anchors[dimension][score]
        except KeyError as exc:
            raise KeyError(f"{self.version} 没有 {dimension} 的 {score} 分档") from exc

    def is_scorable(self) -> bool:
        return self.status in {"active", "retired"}


def load_manifest(version: str = DEFAULT_VERSION) -> Manifest:
    """从打包内容里读一版口径。文件缺失就是版本不存在，不必再编一个错误类型。"""
    try:
        raw = resources.files("app.rubrics").joinpath(f"{version}.json").read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise UnknownVersion(f"内置口径里没有 {version}") from exc

    data = json.loads(raw)
    if data.get("version") != version:
        raise InvalidManifest(f"{version}.json 里写的是 {data.get('version')}，文件名与内容不一致")

    anchors = tuple(
        Anchor(
            dimension=str(item["dimension"]),
            score=int(item["score"]),
            text=str(item["text"]).strip(),
        )
        for item in data["anchors"]
    )
    return Manifest(version=version, note=data.get("note"), anchors=anchors)


def publish(db: Session, manifest: Manifest, *, status: str = "active") -> Rubric:
    """把一版口径写进库。只 INSERT，从不更新已有口径。"""
    if status not in STATUSES:
        raise InvalidManifest(f"未知状态 {status}；只能是 {', '.join(STATUSES)}")
    _validate(manifest)
    if db.get(RubricVersion, manifest.version) is not None:
        raise VersionExists(f"{manifest.version} 已存在；改口径请新增版本")

    # 同时只留一个生效版本；老版本转 retired，但它的锚点一个字都不动。
    if status == "active":
        db.execute(
            update(RubricVersion).where(RubricVersion.status == "active").values(status="retired")
        )

    db.add(RubricVersion(version=manifest.version, note=manifest.note, status=status))
    db.flush()  # 两张表之间没有 relationship，先落版本行，外键才有着落
    db.add_all(
        RubricAnchor(version=manifest.version, dimension=a.dimension, score=a.score, text=a.text)
        for a in manifest.anchors
    )
    db.commit()
    return get(db, manifest.version)


def current(db: Session) -> Rubric:
    """当前生效版本。契约上只有一个；真出现多个时取最新建的，不让评分随机挑尺子。"""
    row = db.execute(
        select(RubricVersion)
        .where(RubricVersion.status == "active")
        .order_by(RubricVersion.created_at.desc(), RubricVersion.version.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        raise NoActiveVersion("没有生效中的评分版本")
    return _load(db, row)


def get(db: Session, version: str) -> Rubric:
    """按版本号读取，不论它是否还在生效——老会话要能继续用它那把尺子。"""
    row = db.get(RubricVersion, version)
    if row is None:
        raise UnknownVersion(f"评分版本 {version} 不存在")
    return _load(db, row)


def require_scorable(db: Session, version: str) -> Rubric:
    """新会话开场时调用：draft 不能拿来评分。"""
    rubric = get(db, version)
    if not rubric.is_scorable():
        raise UnscorableVersion(f"评分版本 {version} 还是 {rubric.status}，不能用于新会话")
    return rubric


def seed_default(db: Session, version: str = DEFAULT_VERSION) -> Rubric:
    """启动时确保内置版本就位。幂等：已有的版本原样返回，不重写。"""
    row = db.get(RubricVersion, version)
    if row is not None:
        return _load(db, row)
    return publish(db, load_manifest(version))


def _validate(manifest: Manifest) -> None:
    seen: set[tuple[str, int]] = set()
    for anchor in manifest.anchors:
        if anchor.dimension not in DIMENSIONS:
            raise InvalidManifest(
                f"{manifest.version} 含未知维度 {anchor.dimension}；只能是 {', '.join(DIMENSIONS)}"
            )
        if anchor.score not in SCORES:
            raise InvalidManifest(
                f"{manifest.version} 的 {anchor.dimension} 出现 {anchor.score} 分档；分数只能是 1–5"
            )
        if not anchor.text:
            raise InvalidManifest(
                f"{manifest.version} 的 {anchor.dimension} {anchor.score} 分是空描述"
            )
        slot = (anchor.dimension, anchor.score)
        if slot in seen:
            raise InvalidManifest(
                f"{manifest.version} 重复定义了 {anchor.dimension} {anchor.score} 分档"
            )
        seen.add(slot)

    missing = [(d, s) for d in DIMENSIONS for s in SCORES if (d, s) not in seen]
    if missing:
        dimension, score = missing[0]
        raise InvalidManifest(
            f"{manifest.version} 缺 {dimension} 的 {score} 分档（共缺 {len(missing)} 档）"
        )


def _load(db: Session, row: RubricVersion) -> Rubric:
    anchors: dict[str, dict[int, str]] = {dimension: {} for dimension in DIMENSIONS}
    rows = db.execute(select(RubricAnchor).where(RubricAnchor.version == row.version)).scalars()
    for anchor in rows:
        anchors.setdefault(anchor.dimension, {})[anchor.score] = anchor.text
    return Rubric(version=row.version, note=row.note, status=row.status, anchors=anchors)


@event.listens_for(RubricAnchor, "before_update")
def _forbid_anchor_update(_mapper: object, _connection: object, target: RubricAnchor) -> None:
    raise RubricImmutable(f"{target.version} 已发布，锚点不可修改；改口径请新增版本")


@event.listens_for(RubricAnchor, "before_delete")
def _forbid_anchor_delete(_mapper: object, _connection: object, target: RubricAnchor) -> None:
    raise RubricImmutable(f"{target.version} 已发布，锚点不可删除；改口径请新增版本")
