"""评分锚点 v1：15 条内容落库、发布后只读、新版本不动老会话的口径。

这里的「只读」是产品承诺，不是实现细节：改口径只能新增版本，否则「第 3 场比第 7 场低 0.8 分」
是在比两把不同的尺子。所以更新与删除都要被拒绝，而不是靠「没人会去改」。
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.rubric import RubricAnchor, RubricVersion
from app.services import rubric


def _manifest(version: str = "v2", *, status: str = "active") -> rubric.Manifest:
    """复制 v1 的档位结构、改掉文案，用来模拟「下一版口径」。"""
    base = rubric.load_manifest("v1")
    return rubric.Manifest(
        version=version,
        note=f"{version} 测试口径",
        anchors=tuple(
            rubric.Anchor(a.dimension, a.score, f"{a.anchor}（{version}）") for a in base.anchors
        ),
        status=status,
    )


def _anchor_count(db: Session) -> int:
    return db.execute(text("SELECT COUNT(*) FROM rubric_anchors")).scalar_one()


def test_ensure_bundled_publishes_complete_v1(db: Session) -> None:
    seeded = rubric.ensure_bundled(db)
    assert seeded.version == "v1"

    current = rubric.current(db)
    assert current.version == "v1"
    assert current.status == "active"
    assert set(current.anchors) == set(rubric.DIMENSIONS)
    for dimension in rubric.DIMENSIONS:
        assert set(current.anchors[dimension]) == {1, 2, 3, 4, 5}
        for score in range(1, 6):
            assert current.anchor(dimension, score).strip()


def test_ensure_bundled_is_idempotent(db: Session) -> None:
    rubric.ensure_bundled(db)
    rubric.ensure_bundled(db)

    assert _anchor_count(db) == 15
    assert db.execute(text("SELECT COUNT(*) FROM rubric_versions")).scalar_one() == 1


def test_ensure_bundled_publishes_new_bundled_version(db: Session) -> None:
    rubric.ensure_bundled(db)
    v1 = rubric.get(db, "v1")

    current = rubric.ensure_bundled(db, [*rubric.bundled_manifests(), _manifest("v2")])

    assert current.version == "v2"
    assert rubric.get(db, "v1").status == "retired"
    # 老会话读到的仍然是它创建时那把尺子
    assert rubric.get(db, "v1").anchors == v1.anchors


def test_same_version_dimension_score_is_rejected_by_database(db: Session) -> None:
    rubric.ensure_bundled(db)

    with pytest.raises(IntegrityError):
        db.execute(
            text(
                "INSERT INTO rubric_anchors (version, dimension, score, anchor) "
                "VALUES ('v1', 'technical', 3, '重复的一档')"
            )
        )
    db.rollback()

    assert _anchor_count(db) == 15


def test_second_active_version_is_rejected_by_database(db: Session) -> None:
    rubric.ensure_bundled(db)

    with pytest.raises(IntegrityError):
        db.execute(text("INSERT INTO rubric_versions (version, status) VALUES ('v2', 'active')"))
    db.rollback()

    assert rubric.current(db).version == "v1"


def test_publishing_an_existing_version_is_rejected(db: Session) -> None:
    rubric.ensure_bundled(db)

    with pytest.raises(rubric.VersionExists):
        rubric.publish(db, rubric.load_manifest("v1"))


def test_manifest_missing_a_score_is_rejected_without_partial_write(db: Session) -> None:
    manifest = rubric.load_manifest("v1")
    broken = rubric.Manifest(
        version="v2",
        note=None,
        anchors=tuple(a for a in manifest.anchors if (a.dimension, a.score) != ("technical", 5)),
    )

    with pytest.raises(rubric.InvalidManifest, match="technical"):
        rubric.publish(db, broken)

    assert db.execute(text("SELECT COUNT(*) FROM rubric_versions")).scalar_one() == 0
    assert _anchor_count(db) == 0


def test_manifest_with_duplicate_slot_is_rejected(db: Session) -> None:
    anchors = (*rubric.load_manifest("v1").anchors, rubric.Anchor("technical", 3, "又一条 3 分"))

    with pytest.raises(rubric.InvalidManifest, match="重复"):
        rubric.publish(db, rubric.Manifest("v2", None, anchors))


@pytest.mark.parametrize(
    ("anchor", "message"),
    [
        (rubric.Anchor("salary", 3, "维度不存在"), "salary"),
        (rubric.Anchor("technical", 6, "分数越界"), "6"),
    ],
)
def test_manifest_with_invalid_slot_is_rejected(
    db: Session, anchor: rubric.Anchor, message: str
) -> None:
    anchors = (*rubric.load_manifest("v1").anchors[:-1], anchor)

    with pytest.raises(rubric.InvalidManifest, match=message):
        rubric.publish(db, rubric.Manifest("v2", None, anchors))

    assert _anchor_count(db) == 0


def test_manifest_with_unknown_status_is_rejected(db: Session) -> None:
    with pytest.raises(rubric.InvalidManifest, match="published"):
        rubric.publish(db, _manifest("v2", status="published"))


def test_anchor_cannot_be_updated(db: Session) -> None:
    rubric.ensure_bundled(db)
    anchor = db.get(RubricAnchor, ("v1", "technical", 3))
    assert anchor is not None

    anchor.anchor = "偷偷改掉三分的口径"
    with pytest.raises(rubric.RubricImmutable):
        db.commit()
    db.rollback()

    assert db.get(RubricAnchor, ("v1", "technical", 3)).anchor != "偷偷改掉三分的口径"


def test_anchor_cannot_be_deleted(db: Session) -> None:
    rubric.ensure_bundled(db)
    anchor = db.get(RubricAnchor, ("v1", "project_depth", 1))
    assert anchor is not None

    db.delete(anchor)
    with pytest.raises(rubric.RubricImmutable):
        db.commit()
    db.rollback()

    assert _anchor_count(db) == 15


def test_published_version_cannot_be_deleted(db: Session) -> None:
    rubric.ensure_bundled(db)
    version = db.get(RubricVersion, "v1")
    assert version is not None

    # 删版本会级联清空锚点，老会话就没尺子了——所以这条也必须拦
    db.delete(version)
    with pytest.raises(rubric.RubricImmutable):
        db.commit()
    db.rollback()

    assert _anchor_count(db) == 15


def test_draft_version_can_be_deleted(db: Session) -> None:
    rubric.ensure_bundled(db)
    rubric.publish(db, _manifest("v2", status="draft"))

    draft = db.get(RubricVersion, "v2")
    assert draft is not None
    db.delete(draft)
    db.commit()

    assert db.get(RubricVersion, "v2") is None
    assert _anchor_count(db) == 15  # 只带走了自己的锚点


def test_no_active_version_means_no_current_rubric(db: Session) -> None:
    with pytest.raises(rubric.NoActiveVersion):
        rubric.current(db)


def test_unknown_version_is_rejected(db: Session) -> None:
    rubric.ensure_bundled(db)

    with pytest.raises(rubric.UnknownVersion):
        rubric.get(db, "v9")


def test_draft_version_is_not_used_by_new_sessions(db: Session) -> None:
    rubric.ensure_bundled(db)
    rubric.publish(db, _manifest("v2", status="draft"))

    assert rubric.current(db).version == "v1"
    with pytest.raises(rubric.UnscorableVersion):
        rubric.require_scorable(db, "v2")


def test_activate_makes_a_draft_current(db: Session) -> None:
    rubric.ensure_bundled(db)
    rubric.publish(db, _manifest("v2", status="draft"))

    activated = rubric.activate(db, "v2")

    assert activated.status == "active"
    assert rubric.current(db).version == "v2"
    assert rubric.get(db, "v1").status == "retired"


def test_activate_refuses_a_retired_version(db: Session) -> None:
    rubric.ensure_bundled(db)
    rubric.publish(db, _manifest("v2"))
    rubric.publish(db, _manifest("v3"))

    with pytest.raises(rubric.RubricError, match="retired"):
        rubric.activate(db, "v2")


def test_new_version_retires_previous_but_keeps_it_readable(db: Session) -> None:
    rubric.ensure_bundled(db)
    v1 = rubric.current(db)

    rubric.publish(db, _manifest("v2"))

    assert rubric.current(db).version == "v2"
    retired = rubric.get(db, "v1")
    assert retired.status == "retired"
    assert retired.anchors == v1.anchors
    # 在飞的 v1 会话仍可继续评分
    assert rubric.require_scorable(db, "v1").version == "v1"


def test_v1_anchors_are_one_sentence_each() -> None:
    manifest = rubric.load_manifest("v1")
    texts = [a.anchor for a in manifest.anchors]

    assert len(texts) == 15
    assert len(set(texts)) == 15
    assert all(6 <= len(t) <= 60 for t in texts), [t for t in texts if not 6 <= len(t) <= 60]
