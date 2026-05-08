from __future__ import annotations

import re

_DIGITS = "零一二三四五六七八九"
_UNITS = ["", "十", "百", "千"]
_SECTION_UNITS = ["", "万", "亿", "万亿"]


def _digits_to_cn(text: str) -> str:
    return "".join(_DIGITS[int(ch)] if ch.isdigit() else ch for ch in str(text))


def _int_under_10000(value: int) -> str:
    if value == 0:
        return "零"
    parts: list[str] = []
    zero_pending = False
    digits = [int(ch) for ch in str(value)]
    total = len(digits)
    for idx, num in enumerate(digits):
        pos = total - idx - 1
        if num == 0:
            zero_pending = bool(parts)
            continue
        if zero_pending:
            parts.append("零")
            zero_pending = False
        if not (num == 1 and pos == 1 and not parts):
            parts.append(_DIGITS[num])
        parts.append(_UNITS[pos])
    return "".join(parts).rstrip("零")


def integer_to_chinese(value: int) -> str:
    if value == 0:
        return "零"
    if value < 0:
        return "负" + integer_to_chinese(abs(value))

    parts: list[str] = []
    unit_idx = 0
    need_zero = False
    while value > 0:
        section = value % 10000
        value //= 10000
        if section == 0:
            need_zero = bool(parts)
            unit_idx += 1
            continue
        section_text = _int_under_10000(section)
        if need_zero and not section_text.startswith("零"):
            parts.append("零")
        parts.append(_SECTION_UNITS[unit_idx])
        parts.append(section_text)
        need_zero = section < 1000
        unit_idx += 1
    return "".join(reversed(parts)).replace("零零", "零").rstrip("零")


def number_to_chinese(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if re.fullmatch(r"0\d+", text):
        return _digits_to_cn(text)
    if "." in text:
        whole, frac = text.split(".", 1)
        prefix = integer_to_chinese(int(whole or "0"))
        suffix = _digits_to_cn(frac)
        return prefix + "点" + suffix
    return integer_to_chinese(int(text))


def _replace_time(match: re.Match[str]) -> str:
    hour = int(match.group(1))
    minute = int(match.group(2))
    second_raw = match.group(3)
    parts = [integer_to_chinese(hour), "点"]
    if minute:
        if minute < 10:
            parts.extend(["零", integer_to_chinese(minute), "分"])
        else:
            parts.extend([integer_to_chinese(minute), "分"])
    elif second_raw:
        parts.append("零分")
    if second_raw is not None:
        second = int(second_raw)
        if second:
            if second < 10:
                parts.extend(["零", integer_to_chinese(second), "秒"])
            else:
                parts.extend([integer_to_chinese(second), "秒"])
    return "".join(parts)


def _replace_percent(match: re.Match[str]) -> str:
    return "百分之" + number_to_chinese(match.group(1))


def _replace_temperature(match: re.Match[str]) -> str:
    return number_to_chinese(match.group(1)) + "摄氏度"


def _replace_decimal_unit(match: re.Match[str]) -> str:
    value = number_to_chinese(match.group(1))
    unit = match.group(2)
    mapping = {
        "mmhg": "毫米汞柱",
        "mmol/l": "毫摩尔每升",
        "bpm": "次每分钟",
        "kg": "公斤",
        "g": "克",
        "ml": "毫升",
        "cm": "厘米",
        "km": "公里",
    }
    return value + mapping.get(unit.lower(), unit)


def _replace_plain_number(match: re.Match[str]) -> str:
    return number_to_chinese(match.group(0))


def normalize_for_tts(text: str) -> str:
    normalized = str(text or "").strip()
    if not normalized:
        return ""

    normalized = normalized.replace("℃", "°C")
    normalized = normalized.replace("％", "%")
    normalized = normalized.replace("／", "/")
    normalized = normalized.replace("：", ":")
    normalized = normalized.replace("·", "，")

    normalized = re.sub(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", _replace_time, normalized)
    normalized = re.sub(r"(\d+(?:\.\d+)?)\s*%", _replace_percent, normalized)
    normalized = re.sub(r"(\d+(?:\.\d+)?)\s*(?:°C|°c)", _replace_temperature, normalized)
    normalized = re.sub(r"(\d+(?:\.\d+)?)\s*(mmHg|mmol/L|bpm|kg|g|ml|cm|km)\b", _replace_decimal_unit, normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"(?<=\d)\s*/\s*(?=\d)", "比", normalized)
    normalized = normalized.replace("+", "加")
    normalized = normalized.replace("=", "等于")
    normalized = normalized.replace("&", "和")
    normalized = normalized.replace("@", "艾特")
    normalized = normalized.replace("#", "井号")
    normalized = normalized.replace("/", "斜杠")
    normalized = normalized.replace("~", "到")

    normalized = re.sub(r"\b\d+(?:\.\d+)?\b", _replace_plain_number, normalized)
    normalized = re.sub(r"[()\\[\\]{}<>]", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized

