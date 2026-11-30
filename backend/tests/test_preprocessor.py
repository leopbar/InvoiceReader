from backend.extraction.preprocessor import preprocess


def test_none_and_empty():
    assert preprocess(None) == ""
    assert preprocess("") == ""


def test_keeps_line_structure():
    text = "Invoice #:   INV-1\r\nDate:\t 2025-01-01\n\n\n\nTotal:   $5"
    assert preprocess(text) == "Invoice #: INV-1\nDate: 2025-01-01\n\nTotal: $5"


def test_does_not_truncate():
    text = "line\n" * 20000
    assert len(preprocess(text)) == len(text.strip())


def test_strips_nul_bytes():
    assert preprocess("a\x00b") == "ab"
