from app.prize_parser import parse_prizes


def test_parses_json_lines_without_mistaking_commas_for_csv():
    result = parse_prizes('{"code":"A1","name":"礼品卡"}\n{"code":"A2","name":"咖啡券"}')

    assert result.detected_format == "jsonl"
    assert result.records == [
        {"code": "A1", "name": "礼品卡"},
        {"code": "A2", "name": "咖啡券"},
    ]
    assert result.errors == []


def test_parses_plain_text_as_one_prize_per_non_empty_line():
    result = parse_prizes("CODE-001\n\nCODE-002", "prizes.txt")

    assert result.detected_format == "text"
    assert result.records == [{"value": "CODE-001"}, {"value": "CODE-002"}]


def test_parses_csv_header_and_rows():
    result = parse_prizes("code,name\nA1,礼品卡\nA2,咖啡券", "prizes.csv")

    assert result.detected_format == "csv"
    assert result.records[1] == {"code": "A2", "name": "咖啡券"}
    assert result.errors == []


def test_reports_csv_column_count_errors():
    result = parse_prizes("code,name\nA1\nA2,咖啡券", "prizes.csv")

    assert result.records == [{"code": "A2", "name": "咖啡券"}]
    assert "第 2 行" in result.errors[0]


def test_rejects_empty_input():
    result = parse_prizes("  \n ")

    assert result.records == []
    assert result.errors == ["导入内容为空"]

