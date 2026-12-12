"""评分口径的读写口：发布、启用、读取当前版本、校验能否用于新会话。

规则来自 ADR-0002 与不变量 I14/I15：
- 锚点是产品内容，发布后只读；要改口径就新增版本，不修改旧版本。
- 会话通过 `scoring_version` 挂到某一版上，老会话读的永远是它创建时那把尺子。
- 新建的版本先是 `draft`，可以被查看、被校验，但不能被新会话引用；`activate()` 之后才接管。

只读约束在 ORM 事件里强制执行，因为「没人会去改已发布的锚点」不是一条能靠自觉维持的规则。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib import resources

from sqlalchemy import event, select, update
from sqlalchemy.orm import Session

from ..errors import AppError
from ..models.rubric import RubricAnchor, RubricVersion

DIMENSIONS: tuple[str, ...] = ("project_depth", "technical", "communication")
DIMENSION_LABELS: Mapping[str, str] = {
    "project_depth": "项目深度",
    "technical": "技术准确性",
    "communication": "表达结构",
}
SCORES: tuple[int, ...] = (1, 2, 3, 4, 5)
STATUSES: tuple[str, ...] = ("draft", "active", "retired")
SCORABLE_STATUSES: tuple[str, ...] = ("active", "retired")
DEFAULT_VERSION = "v1"


class RubricError(AppError):
    """评分口径相关错误的基类；将来接路由时同样走统一错误信封。"""

    status_code = 400
    code = "rubric_error"


class InvalidManifest(RubricError):
    """内置口径内容不合规：缺档、重档、维度或分数越界、状态未知。"""


class VersionExists(RubricError):
    """版本已存在；改口径只能新增版本。"""


class UnknownVersion(RubricError):
    """查了一个不存在的版本。"""

    status_code = 422
    code = "unknown_scoring_version"


class NoActiveVersion(RubricError):
    """没有任何生效中的版本，评分无从下手。"""


class UnscorableVersion(RubricError):
    """版本存在但还不能用于新会话（draft）。"""


class RubricImmutable(RubricError):
    """已发布版本的锚点不可改、不可删；已发布版本自身也不可删。"""


@dataclass(frozen=True)
class Anchor:
    dimension: str
    score: int
    anchor: str


@dataclass(frozen=True)
class Manifest:
    """一版口径的内容，来源是一个 JSON 文件，不是运行时输入。"""

    version: str
    note: str | None
    anchors: tuple[Anchor, ...]
    status: str = "active"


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
        return self.status in SCORABLE_STATUSES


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
            anchor=str(item["anchor"]).strip(),
        )
        for item in data["anchors"]
    )
    return Manifest(
        version=version,
        note=data.get("note"),
        anchors=anchors,
        status=str(data.get("status", "active")),
    )


def bundled_manifests() -> tuple[Manifest, ...]:
    """`app/rubrics/` 下的全部口径文件，按版本号排序（v2 在 v10 之前）。"""
    names = sorted(
        (
            entry.name
            for entry in resources.files("app.rubrics").iterdir()
            if entry.name.endswith(".json")
        ),
        key=lambda name: _version_key(name.removesuffix(".json")),
    )
    return tuple(load_manifest(name.removesuffix(".json")) for name in names)


def publish(db: Session, manifest: Manifest, *, status: str | None = None) -> Rubric:
    """把一版口径写进库。只 INSERT，从不更新已有版本的口径。"""
    status = status or manifest.status
    if status not in STATUSES:
        raise InvalidManifest(f"未知状态 {status}；只能是 {', '.join(STATUSES)}")
    _validate(manifest)
    if db.get(RubricVersion, manifest.version) is not None:
        raise VersionExists(f"{manifest.version} 已存在；改口径请新增版本")

    # 同时只留一个生效版本；老版本转 retired，但它的锚点一个字都不动。
    if status == "active":
        _retire_active(db)

    db.add(RubricVersion(version=manifest.version, note=manifest.note, status=status))
    db.flush()  # 两张表之间没有 relationship，先落版本行，外键才有着落
    db.add_all(
        RubricAnchor(
            version=manifest.version, dimension=a.dimension, score=a.score, anchor=a.anchor
        )
        for a in manifest.anchors
    )
    db.commit()
    return get(db, manifest.version)


def activate(db: Session, version: str) -> Rubric:
    """把草稿启用为当前口径。已发布过的版本不能复活——改口径只往前走。"""
    row = db.get(RubricVersion, version)
    if row is None:
        raise UnknownVersion(f"评分版本 {version} 不存在")
    if row.status == "active":
        return _load(db, row)
    if row.status != "draft":
        raise RubricError(f"{version} 已是 {row.status}，只有草稿能被启用")

    _retire_active(db)
    row.status = "active"
    db.commit()
    return _load(db, row)


def current(db: Session) -> Rubric:
    """当前生效版本。数据库保证至多一个 active，这里不必再挑。"""
    row = db.execute(
        select(RubricVersion).where(RubricVersion.status == "active")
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


def ensure_bundled(db: Session, manifests: Sequence[Manifest] | None = None) -> Rubric:
    """启动时把内置版本播种进库。幂等：已有的版本原样跳过，不重写。

    新增一版口径 = 往 `app/rubrics/` 放一个 JSON 文件，重启即生效，不改代码。
    """
    for manifest in bundled_manifests() if manifests is None else manifests:
        if db.get(RubricVersion, manifest.version) is None:
            publish(db, manifest)
    return current(db)


def _version_key(version: str) -> tuple[int, str]:
    suffix = version.removeprefix("v")
    return (0, f"{int(suffix):06d}") if suffix.isdigit() else (1, version)


def _retire_active(db: Session) -> None:
    db.execute(
        update(RubricVersion).where(RubricVersion.status == "active").values(status="retired")
    )


def _validate(manifest: Manifest) -> None:
    if manifest.status not in STATUSES:
        raise InvalidManifest(
            f"{manifest.version} 的状态 {manifest.status} 不认识；只能是 {', '.join(STATUSES)}"
        )

    seen: set[tuple[str, int]] = set()
    for item in manifest.anchors:
        if item.dimension not in DIMENSIONS:
            raise InvalidManifest(
                f"{manifest.version} 含未知维度 {item.dimension}；只能是 {', '.join(DIMENSIONS)}"
            )
        if item.score not in SCORES:
            raise InvalidManifest(
                f"{manifest.version} 的 {item.dimension} 出现 {item.score} 分档；分数只能是 1–5"
            )
        if not item.anchor:
            raise InvalidManifest(f"{manifest.version} 的 {item.dimension} {item.score} 分是空描述")
        slot = (item.dimension, item.score)
        if slot in seen:
            raise InvalidManifest(
                f"{manifest.version} 重复定义了 {item.dimension} {item.score} 分档"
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
        anchors[anchor.dimension][anchor.score] = anchor.anchor
    return Rubric(version=row.version, note=row.note, status=row.status, anchors=anchors)


@event.listens_for(RubricAnchor, "before_update")
def _forbid_anchor_update(_mapper: object, _connection: object, target: RubricAnchor) -> None:
    raise RubricImmutable(f"{target.version} 的锚点不可修改；改口径请新增版本")


@event.listens_for(RubricAnchor, "before_delete")
def _forbid_anchor_delete(_mapper: object, _connection: object, target: RubricAnchor) -> None:
    raise RubricImmutable(f"{target.version} 的锚点不可删除；改口径请新增版本")


@event.listens_for(RubricVersion, "before_delete")
def _forbid_published_version_delete(
    _mapper: object, _connection: object, target: RubricVersion
) -> None:
    # 草稿可以整版删掉重来；已发布版本一律留着——删它会级联清空锚点，老会话就没有尺子了。
    if target.status != "draft":
        raise RubricImmutable(f"{target.version} 是 {target.status}，不可删除；改口径请新增版本")
