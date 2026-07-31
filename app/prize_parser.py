import csv
import io
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ParsedPrizes:
    detected_format: str
    records: list[dict[str, Any]]
    errors: list[str]


def _normalize(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        if not value:
            raise ValueError("记录不能为空对象")
        return value
    if isinstance(value, (str, int, float, bool)) or value is None:
        return {"value": value}
    raise ValueError("每条奖品必须是 JSON 对象或标量")


def _looks_like_csv(text: str, filename: str | None) -> bool:
    if filename and filename.lower().endswith(".csv"):
        return True
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines:
        try:
            if all(isinstance(json.loads(line), (dict, str, int, float, bool, type(None))) for line in lines):
                return False
        except json.JSONDecodeError:
            pass
    sample = "\n".join(text.splitlines()[:5])
    if not sample:
        return False
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        return dialect.delimiter in {",", ";", "\t"}
    except csv.Error:
        return False


def _parse_csv(text: str) -> ParsedPrizes:
    errors: list[str] = []
    records: list[dict[str, Any]] = []
    stream = io.StringIO(text.lstrip("\ufeff"))
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(stream, dialect)
    rows = list(reader)
    if not rows:
        return ParsedPrizes("csv", [], ["文件中没有记录"])

    header = [cell.strip() or f"column_{index + 1}" for index, cell in enumerate(rows[0])]
    if len(set(header)) != len(header):
        return ParsedPrizes("csv", [], ["CSV 表头包含重复列名"])
    for line_no, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(header):
            errors.append(f"第 {line_no} 行：列数应为 {len(header)}，实际为 {len(row)}")
            continue
        records.append(dict(zip(header, (cell.strip() for cell in row), strict=True)))
    if not records and not errors:
        errors.append("CSV 只有表头，没有奖品记录")
    return ParsedPrizes("csv", records, errors)


def parse_prizes(text: str, filename: str | None = None) -> ParsedPrizes:
    text = text.strip()
    if not text:
        return ParsedPrizes("empty", [], ["导入内容为空"])
    if _looks_like_csv(text, filename):
        return _parse_csv(text)

    records: list[dict[str, Any]] = []
    errors: list[str] = []
    json_lines = 0
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
            json_lines += 1
            records.append(_normalize(value))
        except json.JSONDecodeError:
            records.append({"value": line})
        except ValueError as exc:
            errors.append(f"第 {line_no} 行：{exc}")
    detected = "jsonl" if json_lines == len(records) + len(errors) else "text"
    return ParsedPrizes(detected, records, errors)
