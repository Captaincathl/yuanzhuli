"""复盘报告的纯函数：维度均分、证据引用、覆盖表、信息不足与改进动作。"""

from datetime import UTC, datetime

from app.models import AssessmentPoint, InterviewSession, Turn
from app.services import debrief

GENERATED_AT = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)


def _session(**overrides) -> InterviewSession:
    values = {
        "id": "s-1",
        "mode": "resume_job",
        "status": "finished",
        "round_budget": 12,
        "min_rounds": 8,
        "rounds_used": 4,
        "scoring_version": "v1",
        "incomplete": 0,
    }
    values.update(overrides)
    return InterviewSession(**values)


def _point(idx: int, label: str, dimension: str, *, layers_used: int = 1, resolved: bool = False):
    return AssessmentPoint(
        id=f"p-{idx}",
        session_id="s-1",
        idx=idx,
        label=label,
        dimension=dimension,
        target_layers=3,
        layers_used=layers_used,
        evidence_state="resolved" if resolved else "pending",
    )


def _turn(
    idx: int,
    *,
    point_id: str | None,
    dimension: str | None,
    question: str = "问一句",
    answer: str = "答一句足够长的话",
    quality: str = "answered",
    score: int | None = None,
    structure_score: int | None = None,
    evidence: tuple[str, ...] = (),
    insufficient: bool = False,
) -> Turn:
    return Turn(
        id=f"t-{idx}",
        session_id="s-1",
        point_id=point_id,
        idx=idx,
        question=question,
        answer=answer,
        quality=quality,
        dimension=dimension,
        score=score,
        structure_score=structure_score,
        evidence=list(evidence),
        insufficient=int(insufficient),
        hint_used=0,
    )


def _report(turns, points=None, session=None) -> debrief.Report:
    return debrief.build_report(
        session=session or _session(),
        points=points
        or (
            _point(0, "订单改造", "project_depth", resolved=True),
            _point(1, "缓存一致性", "technical", layers_used=2),
            _point(2, "跨团队协作", "communication"),
            _point(3, "容量规划", "technical"),
        ),
        turns=turns,
        generated_at=GENERATED_AT,
    )


def test_dimension_scores_are_means_of_scored_turns_only() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-0",
                dimension="project_depth",
                score=4,
                structure_score=3,
                evidence=("我把 P99 从 800ms 压到 120ms",),
            ),
            _turn(
                2,
                point_id="p-0",
                dimension="project_depth",
                score=2,
                structure_score=4,
                evidence=("主要是我在维护这套链路",),
            ),
            _turn(
                3,
                point_id="p-1",
                dimension="technical",
                score=5,
                structure_score=5,
                evidence=("用版本号加租约解决覆盖写",),
            ),
        ]
    )

    scores = {item.dimension: item.score for item in report.dimensions}
    assert scores == {"project_depth": 3.0, "technical": 5.0, "communication": 4.0}
    assert report.total.score == 4.0
    assert report.total.dimension_count == 3
    assert {item.dimension: item.turn_count for item in report.dimensions} == {
        "project_depth": 2,
        "technical": 1,
        "communication": 3,
    }


def test_communication_uses_the_structure_column() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-2",
                dimension="communication",
                score=1,
                structure_score=5,
                evidence=("我先说结论，再给两个依据",),
            ),
            _turn(
                2,
                point_id=None,
                dimension=None,
                structure_score=4,
                evidence=("最后补充一个反例",),
            ),
        ]
    )

    communication = next(item for item in report.dimensions if item.dimension == "communication")
    assert communication.score == 4.5
    assert communication.turn_count == 2


def test_insufficient_turns_do_not_enter_the_mean_and_are_listed() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-1",
                dimension="technical",
                score=5,
                evidence=("用版本号加租约",),
            ),
            _turn(
                2,
                point_id="p-1",
                dimension="technical",
                quality="skipped",
                insufficient=True,
            ),
            _turn(
                3,
                point_id="p-3",
                dimension="technical",
                quality="off_topic",
                insufficient=True,
            ),
        ]
    )

    technical = next(item for item in report.dimensions if item.dimension == "technical")
    assert technical.score == 5.0
    assert [item.turn_idx for item in report.insufficient_turns] == [2, 3]
    assert report.insufficient_turns[0].reason == "skipped"
    assert "没有得分，也没有扣分" in report.insufficient_turns[0].note


def test_dimension_without_evidence_shows_insufficient_and_no_score() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-0",
                dimension="project_depth",
                score=4,
                evidence=("我把 P99 压到 120ms",),
            )
        ]
    )

    technical = next(item for item in report.dimensions if item.dimension == "technical")
    assert technical.score is None
    assert technical.insufficient is True
    assert "信息不足" in technical.conclusion
    # 总分只在三维都有分时计算；缺一个维度就留空，不拿有分维度凑。
    assert report.total.score is None
    assert report.total.dimension_count == 1


def test_scored_dimension_without_a_quote_is_downgraded_to_insufficient() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-2",
                dimension="communication",
                score=5,
                structure_score=5,
                evidence=(),
            )
        ]
    )

    communication = next(item for item in report.dimensions if item.dimension == "communication")
    assert communication.score is None
    assert communication.insufficient is True
    assert report.total.score is None
    assert "没有取到可计分的证据" in debrief.to_payload(report)["total"]["note"]


def test_insufficient_turn_does_not_enter_the_structure_mean_either() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-2",
                dimension="communication",
                quality="answered",
                structure_score=5,
                evidence=("我先说结论，再给依据",),
            ),
            _turn(
                2,
                point_id="p-2",
                dimension="communication",
                quality="answered",
                structure_score=2,
                evidence=("这里只有一句没有证据的补充",),
                insufficient=True,
            ),
        ]
    )

    communication = next(item for item in report.dimensions if item.dimension == "communication")
    assert communication.score == 5.0
    assert communication.turn_count == 1
    assert [item.turn_idx for item in report.insufficient_turns] == [2]

def test_report_rounds_count_only_the_turns_that_were_counted() -> None:
    report = _report(
        [
            _turn(
                0,
                point_id="p-0",
                dimension="project_depth",
                quality="too_short",
                answer="嗯",
            ),
            _turn(
                1,
                point_id="p-0",
                dimension="project_depth",
                score=4,
                evidence=("我把 P99 压到 120ms",),
            ),
        ]
    )

    payload = debrief.to_payload(report)
    first, second = payload["turns"]
    assert first["round"] == 1
    assert first["counted"] is False
    assert second["round"] == 1
    assert second["counted"] is True
    assert payload["dimensions"][0]["evidence"][0]["round"] == 1


def test_each_scored_dimension_quotes_an_answer_and_points_at_the_round() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-0",
                dimension="project_depth",
                score=3,
                evidence=("只写了结论，没有指标",),
            ),
            _turn(
                2,
                point_id="p-0",
                dimension="project_depth",
                score=5,
                evidence=("我把 P99 从 800ms 压到 120ms",),
                question="结果怎么衡量？",
            ),
        ]
    )

    project = next(item for item in report.dimensions if item.dimension == "project_depth")
    assert project.evidence
    assert project.evidence[0].turn_idx == 2
    assert project.evidence[0].quote == "我把 P99 从 800ms 压到 120ms"
    assert project.evidence[0].question == "结果怎么衡量？"
    assert project.conclusion


def test_coverage_counts_rounds_and_resolution() -> None:
    points = (
        _point(0, "订单改造", "project_depth", layers_used=2, resolved=True),
        _point(1, "缓存一致性", "technical", layers_used=3),
        _point(2, "跨团队协作", "communication"),
        _point(3, "容量规划", "technical"),
    )
    report = _report(
        [
            _turn(1, point_id="p-0", dimension="project_depth", score=4, evidence=("原话一",)),
            # 过短回答不计轮，但仍然是这一点的记录。
            _turn(
                2,
                point_id="p-0",
                dimension="project_depth",
                quality="too_short",
                answer="嗯",
            ),
            _turn(3, point_id="p-1", dimension="technical", quality="skipped", insufficient=True),
        ],
        points=points,
    )

    coverage = {row.idx: row for row in report.coverage}
    assert coverage[0].rounds == 1
    assert coverage[0].resolved is True
    assert coverage[1].rounds == 1
    assert coverage[1].layers_used == 3
    assert coverage[1].resolved is False
    assert coverage[2].rounds == 0
    assert coverage[3].rounds == 0
    assert [row.label for row in report.coverage] == [
        "订单改造",
        "缓存一致性",
        "跨团队协作",
        "容量规划",
    ]


def test_report_carries_scoring_version_and_incomplete_marker() -> None:
    report = _report([], session=_session(incomplete=1, rounds_used=9))

    assert report.scoring_version == "v1"
    assert report.session_status == "finished"
    assert report.incomplete is True
    assert report.generated_at == GENERATED_AT


def test_per_turn_review_keeps_question_answer_and_scores() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-0",
                dimension="project_depth",
                question="订单系统怎么改的？",
                answer="拆成事件驱动，QPS 提升三倍。",
                score=4,
                structure_score=3,
                evidence=("QPS 提升三倍",),
            )
        ]
    )

    review = report.turns[0]
    assert review.idx == 1
    assert review.question == "订单系统怎么改的？"
    assert review.answer == "拆成事件驱动，QPS 提升三倍。"
    assert review.score == 4
    assert review.structure_score == 3
    assert review.evidence == ("QPS 提升三倍",)
    assert review.comment


def test_actions_are_exactly_three_and_focus_the_weakest_dimension() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-0",
                dimension="project_depth",
                score=5,
                evidence=("原话一",),
            ),
            _turn(
                2,
                point_id="p-1",
                dimension="technical",
                score=2,
                evidence=("原话二",),
            ),
        ]
    )

    assert len(report.actions) == 3
    assert len(set(report.actions)) == 3
    assert any("技术准确性" in action for action in report.actions)


def test_insufficient_turns_distinguish_a_scored_answer_from_a_skip() -> None:
    report = _report(
        [
            _turn(
                1,
                point_id="p-1",
                dimension="technical",
                quality="answered",
                answer="没有证据，这轮说不出来。",
                insufficient=True,
            ),
            _turn(2, point_id="p-1", dimension="technical", quality="skipped", insufficient=True),
        ]
    )

    assert [item.reason for item in report.insufficient_turns] == ["insufficient", "skipped"]


def test_apply_narrative_does_not_paint_over_insufficient_rows() -> None:
    base = _report(
        [
            _turn(
                1,
                point_id="p-1",
                dimension="technical",
                quality="skipped",
                insufficient=True,
            )
        ]
    )
    narrative = debrief.Narrative(
        conclusions={"technical": "模型夸了一句，但这一维度其实没有证据。"},
        comments={1: "模型写了一条泛泛的点评。"},
        actions=(),
    )

    report = debrief.apply_narrative(base, narrative)

    technical = next(item for item in report.dimensions if item.dimension == "technical")
    assert technical.score is None
    assert "信息不足" in technical.conclusion
    assert "跳过" in report.turns[0].comment


def test_apply_narrative_uses_model_text_but_keeps_our_evidence() -> None:
    base = _report(
        [
            _turn(
                1,
                point_id="p-1",
                dimension="technical",
                score=2,
                evidence=("原话二",),
            )
        ]
    )
    narrative = debrief.Narrative(
        conclusions={"technical": "技术细节还停在名词层，追问下没有落到实现。"},
        comments={1: "这一轮只说了用什么，没有说为什么。"},
        actions=("把缓存一致性重写成 3 句话：问题、方案、验证。",),
    )

    report = debrief.apply_narrative(base, narrative)

    technical = next(item for item in report.dimensions if item.dimension == "technical")
    assert technical.conclusion.startswith("技术准确性 2.0 分")
    assert "技术细节还停在名词层" in technical.conclusion
    assert technical.evidence[0].quote == "原话二"
    assert report.turns[0].comment == "这一轮只说了用什么，没有说为什么。"
    assert report.actions[0] == "把缓存一致性重写成 3 句话：问题、方案、验证。"
    # 模型只给了一条动作，剩下两条用基础动作补齐，报告不能缺条目。
    assert len(report.actions) == 3
    assert report.narrative_source == "model"


def test_apply_narrative_ignores_unknown_dimensions_and_blank_text() -> None:
    base = _report([])

    report = debrief.apply_narrative(
        base,
        debrief.Narrative(conclusions={"no_such": "瞎编"}, comments={99: "幻觉"}, actions=()),
    )

    assert all(item.conclusion for item in report.dimensions)
    assert all(turn.comment for turn in report.turns)
    assert len(report.actions) == 3
    assert report.narrative_source == "model"
