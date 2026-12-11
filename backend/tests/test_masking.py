"""出站脱敏的缝：敏感实体换成可逆占位符，技术名词原样保留。"""

from app.services.masking import mask_text, mask_texts, restore_text, restore_value

SAMPLE = """张三
手机：13800138000
邮箱：zhangsan@example.com
身份证：110101199001011234
银行卡：6222 0212 3456 7890
公司：北京字节跳动科技有限公司
学校：北京大学
技能：Python、Go、Kubernetes
项目：分布式订单系统
"""


def test_phone_email_id_and_bank_card_are_replaced_as_a_whole() -> None:
    masked = mask_text(SAMPLE)

    for raw in ("13800138000", "zhangsan@example.com", "110101199001011234", "6222 0212 3456 7890"):
        assert raw not in masked.text
    assert "[手机_1]" in masked.text
    assert "[邮箱_1]" in masked.text
    assert "[身份证_1]" in masked.text
    assert "[银行卡_1]" in masked.text


def test_name_company_and_school_become_numbered_placeholders() -> None:
    masked = mask_text(SAMPLE)

    assert "[姓名_1]" in masked.text
    assert "[公司_1]" in masked.text
    assert "[学校_1]" in masked.text
    assert "张三" not in masked.text
    assert "字节跳动" not in masked.text
    assert "北京大学" not in masked.text


def test_restore_returns_the_exact_original_text() -> None:
    masked = mask_text(SAMPLE)

    assert restore_text(masked.text, masked.mapping) == SAMPLE


def test_the_same_company_is_numbered_once_even_when_mentioned_inline() -> None:
    masked = mask_text(
        "公司：北京字节跳动科技有限公司\n"
        "工作经历：2021-2024 在北京字节跳动科技有限公司做后端工程师。"
    )

    assert masked.text.count("[公司_1]") == 2
    assert "[公司_2]" not in masked.text
    assert "在北京[公司_1]" not in masked.text
    assert "在[公司_1]做后端工程师" in masked.text


def test_school_lead_in_words_are_kept_outside_the_placeholder() -> None:
    masked = mask_text("本科毕业于北京大学")

    assert "本科毕业于[学校_1]" in masked.text


def test_salary_is_never_sent_to_the_model() -> None:
    text = "姓名：张三\n期望薪资：30-40K\n当前年薪 25 万\n工作年限 3-5 年"

    masked = mask_text(text)

    assert "30-40K" not in masked.text
    assert "25 万" not in masked.text
    assert "[薪资_1]" in masked.text
    assert "[薪资_2]" in masked.text
    assert "3-5 年" in masked.text
    assert restore_text(masked.text, masked.mapping) == text


def test_name_after_a_resume_heading_is_still_masked() -> None:
    masked = mask_text("个人简历\n张三\n手机：13800138000")

    assert "张三" not in masked.text
    assert "[姓名_1]" in masked.text


def test_one_line_contact_header_masks_the_name() -> None:
    masked = mask_text("张三，男，25岁，13800138000，zhangsan@example.com")

    assert "张三" not in masked.text
    assert "[姓名_1]" in masked.text
    assert restore_text(masked.text, masked.mapping) == (
        "张三，男，25岁，13800138000，zhangsan@example.com"
    )


def test_multiple_messages_share_one_numbering_table() -> None:
    masked, mapping = mask_texts(["张三", "姓名：张三"])

    assert masked[0] == "[姓名_1]"
    assert masked[1].endswith("[姓名_1]")
    assert mapping == {"[姓名_1]": "张三"}


def test_same_value_reuses_the_same_number_and_new_values_increment() -> None:
    text = (
        "公司：北京字节跳动科技有限公司\n"
        "公司：北京字节跳动科技有限公司\n"
        "公司：上海某网络有限公司"
    )
    masked = mask_text(text)

    assert masked.text.count("[公司_1]") == 2
    assert "[公司_2]" in masked.text


def test_numbers_restart_for_each_request_so_nothing_leaks_across_requests() -> None:
    first = mask_text("姓名：张三")
    second = mask_text("姓名：李四")

    assert "[姓名_1]" in first.text
    assert "[姓名_1]" in second.text
    assert "[姓名_2]" not in second.text
    assert first.mapping == {"[姓名_1]": "张三"}
    assert second.mapping == {"[姓名_1]": "李四"}


def test_project_and_tech_names_stay_visible() -> None:
    masked = mask_text("项目：分布式订单系统\n技能：Python、Go、Kubernetes")

    assert "分布式订单系统" in masked.text
    assert "Python、Go、Kubernetes" in masked.text


def test_section_headings_are_not_mistaken_for_names() -> None:
    headings = "个人简历\n教育背景\n工作经历\n项目经历\n专业技能\n自我评价"

    assert mask_text(headings).text == headings


def test_english_name_in_a_contact_line_is_masked() -> None:
    masked = mask_text("Zhang San | 13800138000 | zhangsan@example.com")

    assert "Zhang San" not in masked.text
    assert "[姓名_1]" in masked.text
    assert restore_text(masked.text, masked.mapping) == (
        "Zhang San | 13800138000 | zhangsan@example.com"
    )


def test_company_visibility_can_be_switched_off_without_unmasking_other_entities() -> None:
    masked = mask_text("姓名：张三\n公司：北京字节跳动科技有限公司", mask_companies=False)

    assert "北京字节跳动科技有限公司" in masked.text
    assert "张三" not in masked.text
    assert "[公司_1]" not in masked.text


def test_restore_tolerates_spaces_inside_the_placeholder() -> None:
    text = "候选人 [ 姓名_1 ]，电话 [手机_1]"

    assert restore_text(text, {"[姓名_1]": "张三", "[手机_1]": "13800138000"}) == (
        "候选人 张三，电话 13800138000"
    )


def test_restore_walks_nested_json_values() -> None:
    payload = {
        "basics": {"name": "[姓名_1]", "skills": ["Python"]},
        "projects": [{"summary": "在 [公司_1] 做 [项目名]"}],
    }

    restored = restore_value(payload, {"[姓名_1]": "张三", "[公司_1]": "字节跳动"})

    assert restored["basics"]["name"] == "张三"
    assert restored["projects"][0]["summary"] == "在 字节跳动 做 [项目名]"
