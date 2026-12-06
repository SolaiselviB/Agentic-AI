
import json

import pytest

from desk import llm


def test_large_result_is_saved_and_retrievable(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "RESULT_STORE_DIR", tmp_path)

    result = {"data": "x" * 6000}

    output = llm.limit_tool_result(result)
    parsed = json.loads(output)

    assert parsed["large_result_saved"] is True
    assert "result_id" in parsed
    assert parsed["characters"] > 4000

    saved_file = tmp_path / f"{parsed['result_id']}.json"
    assert saved_file.exists()

    page = llm.read_tool_result(parsed["result_id"], page=1)

    assert page["ok"] is True
    assert page["page"] == 1
    assert page["has_more"] is True


def test_pagination_returns_correct_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "RESULT_STORE_DIR", tmp_path)

    result_text = "A" * 4500
    saved = llm.save_tool_result(result_text)

    first = llm.read_tool_result(saved["result_id"], page=1)
    second = llm.read_tool_result(saved["result_id"], page=2)
    third = llm.read_tool_result(saved["result_id"], page=3)

    assert first["total_pages"] == 3
    assert len(first["content"]) == 2000
    assert len(second["content"]) == 2000
    assert len(third["content"]) == 500

    assert first["has_more"] is True
    assert second["has_more"] is True
    assert third["has_more"] is False


def test_search_saved_result(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "RESULT_STORE_DIR", tmp_path)

    saved = llm.save_tool_result(
        "Order A100\nCustomer Northstar\nPreferred carrier DHL"
    )

    result = llm.search_tool_result(
        saved["result_id"],
        "Northstar",
    )

    assert result["ok"] is True
    assert len(result["matches"]) == 1
    assert "Northstar" in result["matches"][0]["text"]


def test_invalid_page_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "RESULT_STORE_DIR", tmp_path)

    saved = llm.save_tool_result("Sample result")

    result = llm.read_tool_result(
        saved["result_id"],
        page=0,
    )

    assert result["ok"] is False


def test_invalid_result_id_is_rejected():
    with pytest.raises(ValueError):
        llm.get_result_path("../../orders.db")
