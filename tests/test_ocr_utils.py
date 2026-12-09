from kanalens.ocr import OCRLine, join_lines, reading_order


def line(text, x0, y0, x1, y1):
    return OCRLine(text, (x0, y0, x1, y1), 0.9)


def test_reading_order_rows_then_columns():
    lines = [line("C", 200, 100, 260, 130), line("B", 100, 102, 160, 132),
             line("A", 100, 10, 160, 40)]
    assert [l.text for l in reading_order(lines)] == ["A", "B", "C"]


def test_join_lines_has_no_spaces():
    assert join_lines([line("今日は", 0, 0, 1, 1), line("いい天気", 0, 2, 1, 3)]) == "今日はいい天気"


def test_empty():
    assert reading_order([]) == []
