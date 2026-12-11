"""结构化内容的缝：v1 形状、敏感值占位符化与可逆回填。"""

import json

import pytest

from app.services.resume_content import (
    ResumeInvalid,
    empty_draft,
    has_content,
    normalize_parsed,
    open_parsed,
    seal_parsed,
)

DRAFT = {
    "basics": {
        "name": "张三",
        "title": "后端工程师",
        "years": 5,
        "location": "北京",
        "phone": "13800138000",
        "email": "zhangsan@example.com",
    },
    "summary": "五年后端经验",
    "skills": ["Python", "Go", "Python"],
    "projects": [
        {
            "name": "订单系统",
            "role": "负责人",
            "period": "2023-2024",
            "summary": "把下单链路拆成事件驱动",
            "highlights": ["QPS 提升三倍", "  "],
        }
    ],
    "experience": [
        {
            "company": "北京字节跳动科技有限公司",
            "title": "后端工程师",
            "period": "2021-2024",
            "summary": "负责交易链路",
        }
    ],
    "education": [
        {"school": "北京大学", "major": "计算机", "degree": "本科", "period": "2017-2021"}
    ],
}


def test_normalize_shapes_the_v1_draft_and_drops_unknown_fields() -> None:
    normalized = normalize_parsed({**DRAFT, "unknown": "ignored"})

    assert normalized["skills"] == ["Python", "Go"]
    assert normalized["projects"][0]["highlights"] == ["QPS 提升三倍"]
    assert normalized["basics"]["years"] == 5
    assert "unknown" not in normalized


def test_empty_payload_stays_empty_so_the_api_keeps_its_old_contract() -> None:
    assert normalize_parsed({}) == {}
    assert not has_content({})


def test_non_object_payload_is_rejected() -> None:
    with pytest.raises(ResumeInvalid):
        normalize_parsed(["not", "an", "object"])


def test_years_accepts_resume_wording_and_ignores_nonsense() -> None:
    assert normalize_parsed({"basics": {"years": "3 年"}})["basics"]["years"] == 3
    assert normalize_parsed({"basics": {"years": "资深"}})["basics"]["years"] is None


def test_seal_replaces_sensitive_values_and_open_restores_them() -> None:
    stored, blob = seal_parsed(DRAFT)

    serialized = json.dumps(stored, ensure_ascii=False)
    for raw in ("张三", "13800138000", "zhangsan@example.com", "字节跳动", "北京大学"):
        assert raw not in serialized
    assert stored["basics"]["name"] == "[姓名_1]"
    assert stored["basics"]["phone"] == "[手机_1]"
    assert stored["experience"][0]["company"] == "[公司_1]"
    assert stored["education"][0]["school"] == "[学校_1]"
    assert blob is not None

    restored = open_parsed(stored, blob)
    assert restored["basics"]["name"] == "张三"
    assert restored["basics"]["phone"] == "13800138000"
    assert restored["experience"][0]["company"] == "北京字节跳动科技有限公司"
    assert restored["education"][0]["school"] == "北京大学"
    # 非敏感内容不加工
    assert restored["skills"] == ["Python", "Go"]


def test_secrets_blob_is_encrypted_not_plain_json() -> None:
    _, blob = seal_parsed(DRAFT)

    assert blob is not None
    assert b"13800138000" not in blob
    assert b"zhangsan@example.com" not in blob


def test_empty_payload_produces_no_secrets_blob() -> None:
    stored, blob = seal_parsed({})

    assert stored == {}
    assert blob is None
    assert open_parsed(stored, blob) == {}


def test_a_corrupt_secrets_blob_falls_back_to_placeholders_instead_of_crashing() -> None:
    stored, blob = seal_parsed(DRAFT)
    assert blob is not None

    restored = open_parsed(stored, blob[:-1] + b"x")

    assert restored["basics"]["name"] == "[姓名_1]"


def test_oversized_collections_are_rejected() -> None:
    too_many = empty_draft()
    too_many["skills"] = [f"skill-{index}" for index in range(61)]

    with pytest.raises(ResumeInvalid):
        normalize_parsed(too_many)


def test_each_save_gets_its_own_placeholder_numbering() -> None:
    first, _ = seal_parsed(DRAFT)
    second, _ = seal_parsed(DRAFT)

    assert first["basics"]["name"] == second["basics"]["name"] == "[姓名_1]"
