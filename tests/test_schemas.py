
from desk.schemas import OrderRequest


def test_valid_order_request():
    data = {
        "customer": "John Miller",
        "intent": "order",
        "line_items": [
            {
                "sku": "MS-VLV-0200",
                "description": "Brass ball valves",
                "quantity": 10,
                "unit": None
            }
        ],
        "requested_date": None,
        "urgency": "normal",
        "confidence": 0.95
    }

    result = OrderRequest.model_validate(data)

    assert result.intent == "order"
    assert result.line_items[0].quantity == 10
    assert result.confidence == 0.95
