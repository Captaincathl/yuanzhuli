"""出站脱敏：把可定位的敏感实体换成一次性编号占位符，模型返回后再回填。

两个刻意的取舍：

- **占位符而不是星号。** `[公司_1]` 保留了指代关系，模型还能说“你在 [公司_1] 做了什么”；
  打成 `**` 两轮之后它自己都分不清指的是谁。星号只用于界面展示，不用于外发。
- **映射表只活在调用栈里。** `MaskedText.mapping` 是本次请求的返回值，不写库、不写文件；
  下一次请求重新编号（`[姓名_1]` 从 1 开始），不会带着上一次的对照关系。

识别是规则式的，做不到 NER 的水平：手机/邮箱/身份证/银行卡/薪资用精确格式，姓名靠
「标签 + 简历开头 + 紧邻联系方式」，「公司/学校」靠「标签 + 后缀」。宁可多藏一点，也不把
真实姓名或公司名漏出去；项目名、技术栈默认保留，保证解析质量。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# 占位符允许模型在两轮之间插入空格（“ [ 姓名_1 ] ”），回填时按规范名查表。
_PLACEHOLDER = re.compile(r"\[\s*(姓名|公司|学校|手机|邮箱|身份证|银行卡|薪资)_(\d+)\s*\]")

_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:\+?86[-\s]?)?1[3-9]\d(?:[-\s]?\d){8}(?!\d)")
_ID_CARD = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)|(?<!\d)\d{15}(?!\d)")
_BANK_CARD = re.compile(r"(?<!\d)(?:\d{4}[ -]?){3,4}\d{3,4}(?!\d)")

# 薪资按 PRD 属于“绝不外发”：带标签的写法与裸区间都替换成 [薪资_n]。
_UNIT = r"[kK千万元Ww]"
_SALARY_LABEL = re.compile(
    r"(?:期望薪资|薪资|薪酬|年薪|月薪|待遇|Salary)\s*[:：]?\s*"
    r"([0-9]+(?:\.[0-9]+)?\s*" + _UNIT + r"?\s*[-~—–至]\s*[0-9]+(?:\.[0-9]+)?\s*" + _UNIT +
    r"?(?:\s*[·x×*]\s*[0-9]{1,2}\s*薪)?"
    r"|[0-9]+(?:\.[0-9]+)?\s*" + _UNIT + r"(?:\s*[·x×*]\s*[0-9]{1,2}\s*薪)?)",
    re.IGNORECASE,
)
_SALARY_RANGE = re.compile(
    r"(?<![\d.])(?!\d{4}\s*[-~—–至]\s*\d{4})"
    r"[0-9]{1,3}(?:\.[0-9]+)?\s*" + _UNIT + r"?\s*[-~—–至]\s*"
    r"[0-9]{1,3}(?:\.[0-9]+)?\s*" + _UNIT +
    r"(?:\s*[·x×*]\s*[0-9]{1,2}\s*薪)?"
)

_NAME_LABEL = re.compile(
    r"(?:姓\s*名|名\s*字|Name)\s*[:：]\s*([A-Za-z][A-Za-z .'\-]{1,40}|[\u4e00-\u9fa5·]{2,8})",
    re.IGNORECASE,
)
_FIRST_LINE_NAME = re.compile(r"^[\u4e00-\u9fa5·]{2,4}$")
_NAME_NEAR_CONTACT = re.compile(
    r"([\u4e00-\u9fa5·]{2,4})(?=\s*(?:[|｜·/,，、]\s*)*\[(?:手机|邮箱)_\d+\])"
)
_EN_NAME_NEAR_CONTACT = re.compile(
    r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})(?=\s*(?:[|｜·/,，、]\s*)*\[(?:手机|邮箱)_\d+\])"
)
_NAME_NEAR_PHONE = re.compile(r"([\u4e00-\u9fa5·]{2,4})(?=\s+\[手机_\d+\])")
_EN_NAME_NEAR_PHONE = re.compile(r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})(?=\s+\[手机_\d+\])")
# 一行式抬头：“张三，男，25 岁，[手机_1]”或“张三，男，25 岁”。
_NAME_HEADER_WITH_CONTACT = re.compile(
    r"^([\u4e00-\u9fa5·]{2,4})(?=[，,、|｜\s].*\[(?:手机|邮箱)_\d+\])", re.MULTILINE
)
_NAME_WITH_TRAITS = re.compile(
    r"^([\u4e00-\u9fa5·]{2,4})(?=[，,]\s*(?:男|女|年龄|\d{1,2}\s*岁))", re.MULTILINE
)

_COMPANY_LABEL = re.compile(
    r"(?:公司|单位|雇主|Company)\s*[:：]\s*([^\s\n][^\n，,。;；|｜]{1,39}?)\s*(?=\n|$)",
    re.IGNORECASE,
)
_COMPANY_SUFFIX = re.compile(
    r"(?:就职于|任职于|工作在|入职|在|于|到|去|为|从)?"
    r"([A-Za-z\u4e00-\u9fa5][A-Za-z0-9\u4e00-\u9fa5（）()·&.\-]{1,38}"
    r"(?:股份有限公司|有限责任公司|集团有限公司|有限公司|集团|银行|研究院|设计院|工作室|事务所))"
)

_SCHOOL_LABEL = re.compile(
    r"(?:学校|院校|毕业院校|School)\s*[:：]\s*([^\s\n][^\n，,。;；|｜]{1,39}?)\s*(?=\n|$)",
    re.IGNORECASE,
)
_SCHOOL_SUFFIX = re.compile(
    r"(?:本科|硕士|博士|研究生|专科)?(?:就读于|毕业于|在读|在|于)?"
    r"([\u4e00-\u9fa5]{2,20}(?:大学|学院|学校|中学))"
)

# 简历开头常见的、不是姓名的标题；不挡掉会把“个人简历”发成 `[姓名_1]`。
_HEADINGS = frozenset(
    {
        "个人简历",
        "简历",
        "求职简历",
        "求职意向",
        "基本信息",
        "个人信息",
        "联系方式",
        "教育背景",
        "教育经历",
        "工作经历",
        "工作经验",
        "实习经历",
        "项目经历",
        "项目经验",
        "专业技能",
        "技能清单",
        "自我评价",
        "荣誉奖项",
        "获奖情况",
        "校园经历",
        "语言能力",
    }
)
_SECTION_LABEL = re.compile(
    r"^(?:姓名|性别|年龄|求职意向|联系方式|电话|手机|邮箱|地址|教育背景|工作经历|项目经历|专业技能|自我评价)\s*[:：]"
)

_SCHOOL_REJECT_PREFIXES = ("读", "上", "在", "毕", "就", "是", "了", "的")


@dataclass(frozen=True)
class MaskedText:
    """一次外发请求的全部脱敏结果；mapping 的键是占位符，值是真实原文。"""

    text: str
    mapping: dict[str, str]


class PlaceholderBook:
    """占位符编号簿：同值复用编号，映射归调用方所有，生命周期由调用方决定。"""

    def __init__(self) -> None:
        self.mapping: dict[str, str] = {}
        self._counts: dict[str, int] = {}
        self._assigned: dict[tuple[str, str], str] = {}

    def placeholder(self, kind: str, value: str) -> str:
        key = (kind, value)
        existing = self._assigned.get(key)
        if existing is not None:
            return existing
        index = self._counts.get(kind, 0) + 1
        self._counts[kind] = index
        placeholder = f"[{kind}_{index}]"
        self._assigned[key] = placeholder
        self.mapping[placeholder] = value
        return placeholder


def mask_text(text: str, *, mask_companies: bool = True) -> MaskedText:
    masked, mapping = mask_texts([text], mask_companies=mask_companies)
    return MaskedText(text=masked[0], mapping=mapping)


def mask_texts(
    texts: list[str], *, mask_companies: bool = True
) -> tuple[list[str], dict[str, str]]:
    """多段内容共用一张编号表：多轮对话里 `[姓名_1]` 始终指同一个人。"""
    masker = _Masker()
    masked = [_mask_one(text, masker, mask_companies) for text in texts]
    return masked, dict(masker.mapping)


def _mask_one(text: str, masker: _Masker, mask_companies: bool) -> str:
    result = _mask_leading_name(text, masker)
    result = masker.replace(result, _EMAIL, "邮箱")
    result = masker.replace(result, _PHONE, "手机")
    result = masker.replace(result, _ID_CARD, "身份证")
    result = masker.replace(result, _BANK_CARD, "银行卡")
    result = masker.replace(result, _SALARY_LABEL, "薪资", group=1)
    result = masker.replace(result, _SALARY_RANGE, "薪资")
    result = masker.replace(result, _SCHOOL_LABEL, "学校", group=1)
    result = masker.replace(result, _SCHOOL_SUFFIX, "学校", group=1, accept=_is_school_name)
    if mask_companies:
        result = masker.replace(result, _COMPANY_LABEL, "公司", group=1)
        result = masker.replace(result, _COMPANY_SUFFIX, "公司", group=1)
    result = masker.replace(result, _NAME_LABEL, "姓名", group=1)
    result = masker.replace(result, _EN_NAME_NEAR_CONTACT, "姓名")
    result = masker.replace(result, _NAME_NEAR_CONTACT, "姓名")
    result = masker.replace(result, _EN_NAME_NEAR_PHONE, "姓名")
    result = masker.replace(result, _NAME_NEAR_PHONE, "姓名")
    result = masker.replace(result, _NAME_HEADER_WITH_CONTACT, "姓名")
    result = masker.replace(result, _NAME_WITH_TRAITS, "姓名")
    return result


def is_placeholder(value: str) -> bool:
    return bool(_PLACEHOLDER.fullmatch(value.strip()))


def restore_text(text: str, mapping: dict[str, str]) -> str:
    if not text or not mapping:
        return text

    def substitute(match: re.Match[str]) -> str:
        canonical = f"[{match.group(1)}_{match.group(2)}]"
        return mapping.get(canonical, match.group(0))

    return _PLACEHOLDER.sub(substitute, text)


def restore_value(value: Any, mapping: dict[str, str]) -> Any:
    """对模型返回的 JSON 递归回填；只动字符串值，不动键。"""
    if not mapping:
        return value
    if isinstance(value, str):
        return restore_text(value, mapping)
    if isinstance(value, list):
        return [restore_value(item, mapping) for item in value]
    if isinstance(value, dict):
        return {key: restore_value(item, mapping) for key, item in value.items()}
    return value


def _mask_leading_name(text: str, masker: _Masker) -> str:
    """简历开头几行常只有姓名；跳过标题/字段行后再认 2–4 个汉字的名字。"""
    offset = 0
    considered = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if not stripped:
            offset += len(line)
            continue
        considered += 1
        if considered > 5:
            break
        if stripped in _HEADINGS or _SECTION_LABEL.match(stripped):
            offset += len(line)
            continue
        if _FIRST_LINE_NAME.fullmatch(stripped):
            start = offset + line.index(stripped)
            placeholder = masker.placeholder("姓名", stripped)
            return text[:start] + placeholder + text[start + len(stripped) :]
        break
    return text


def _is_school_name(value: str) -> bool:
    return not value.startswith(_SCHOOL_REJECT_PREFIXES)


class _Masker:
    def __init__(self) -> None:
        self.book = PlaceholderBook()
        self.mapping = self.book.mapping

    def placeholder(self, kind: str, value: str) -> str:
        return self.book.placeholder(kind, value)

    def replace(
        self,
        text: str,
        pattern: re.Pattern[str],
        kind: str,
        *,
        group: int = 0,
        accept: Any = None,
    ) -> str:
        def substitute(match: re.Match[str]) -> str:
            value = match.group(group).strip()
            if not value:
                return match.group(0)
            if accept is not None and not accept(value):
                return match.group(0)
            placeholder = self.placeholder(kind, value)
            if group == 0:
                return placeholder
            # 只换捕获组，保留“公司：”“姓名：”这类标签本身。
            start = match.start(group) - match.start(0)
            end = match.end(group) - match.start(0)
            whole = match.group(0)
            return whole[:start] + placeholder + whole[end:]

        return pattern.sub(substitute, text)
