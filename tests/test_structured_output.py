import pytest
from types import SimpleNamespace
from unittest.mock import Mock

from desk.llm import extract_order_request

from desk.llm import extract_order_request
from types import SimpleNamespace
from unittest.mock import Mock

from pydantic import ValidationError

from desk.llm import extract_order_request
from desk.schemas import OrderRequest

def test_extract_single_email():

    email = """
    Hello,

    Please send 10 brass ball valves,
    SKU MS-VLV-0200.

    Regards,
    John Miller
    """

    result = extract_order_request(email)

    print("\nStructured output:")
    print(result.model_dump_json(indent=2))

    assert result.intent == "order"
    assert len(result.line_items) >= 1
    assert result.line_items[0].sku == "MS-VLV-0200"
    assert result.line_items[0].quantity == 10
    

def test_validation_failure_triggers_repair(monkeypatch):

    invalid_data = {
        "customer": "John Miller",
        "intent": "invalid_intent",
        "line_items": [],
        "confidence": 1.5
    }

    valid_result = OrderRequest(
        customer="John Miller",
        intent="order",
        line_items=[],
        confidence=0.95
    )

    invalid_response = SimpleNamespace(
        output_parsed=SimpleNamespace(
            model_dump=lambda: invalid_data
        )
    )

    valid_response = SimpleNamespace(
        output_parsed=valid_result
    )

    mock_client = Mock()
    mock_client.responses.parse.side_effect = [
        invalid_response,
        valid_response
    ]

    monkeypatch.setattr(
        "desk.llm.get_client",
        lambda: mock_client
    )

    result = extract_order_request("Please send my order.")

    assert result.intent == "order"
    assert mock_client.responses.parse.call_count == 2
    
    


def test_extraction_stops_after_two_repairs(monkeypatch):

    invalid_data = {
        "customer": "John Miller",
        "intent": "invalid_intent",
        "line_items": [],
        "confidence": 1.5
    }

    invalid_response = SimpleNamespace(
        output_parsed=SimpleNamespace(
            model_dump=lambda: invalid_data
        )
    )

    mock_client = Mock()

    # Initial response + two failed repair attempts
    mock_client.responses.parse.side_effect = [
        invalid_response,
        invalid_response,
        invalid_response
    ]

    monkeypatch.setattr(
        "desk.llm.get_client",
        lambda: mock_client
    )

    with pytest.raises(ValueError, match="repair attempts"):
        extract_order_request(
            "Please send my order.",
            max_repairs=2
        )

    assert mock_client.responses.parse.call_count == 3