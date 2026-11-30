from backend.extraction.prompts import EXTRACTION_PROMPT, EXTRACT_INSTRUCTION, build_repair_instruction
from backend.extraction.llm_clients import build_content


def test_system_prompt_covers_locations_and_formats():
    assert "YYYY-MM-DD" in EXTRACTION_PROMPT
    assert "0 to 1000" in EXTRACTION_PROMPT
    assert "source_text" in EXTRACTION_PROMPT


def test_repair_instruction_lists_problems():
    text = build_repair_instruction(["totals.total_amount: missing", "invoice: no supplier"])
    assert "- totals.total_amount: missing" in text
    assert "- invoice: no supplier" in text


def test_build_content_orders_images_then_text_then_instruction():
    page = {"media_type": "image/png", "data": b"abc", "width": 1, "height": 1}
    content = build_content("hello", [page, page], EXTRACT_INSTRUCTION)
    types = [c["type"] for c in content]
    assert types == ["text", "image", "text", "image", "text", "text"]
    assert content[0]["text"] == "Page 1:"
    assert content[1]["source"]["media_type"] == "image/png"
    assert "<document_text>\nhello\n</document_text>" in content[4]["text"]
    assert content[-1]["text"] == EXTRACT_INSTRUCTION


def test_build_content_text_only():
    content = build_content("hello", [], EXTRACT_INSTRUCTION)
    assert [c["type"] for c in content] == ["text", "text"]
    assert content[0]["text"].startswith("Document content:")
