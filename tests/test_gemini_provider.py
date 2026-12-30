import json
from types import SimpleNamespace
from unittest.mock import Mock

from desk import llm
from desk.schemas import OrderRequest


def fake_response(text="hello", calls=None):
    part = SimpleNamespace(function_call=SimpleNamespace(name="check_stock", args=calls)) if calls else None
    content = SimpleNamespace(parts=[part] if part else [])
    candidate = SimpleNamespace(content=content)
    return SimpleNamespace(text=text, candidates=[candidate], usage_metadata=SimpleNamespace(
        prompt_token_count=3, candidates_token_count=2
    ))


def test_gemini_client_uses_gemini_configuration(monkeypatch):
    fake_models = Mock()
    fake_models.generate_content.return_value = fake_response("answer")
    fake_genai = Mock()
    fake_genai.Client.return_value = SimpleNamespace(models=fake_models)
    monkeypatch.setattr(llm, "genai", fake_genai)
    monkeypatch.setattr(llm, "API_KEY", "test-key")
    result = llm.get_client().responses.create(model="gemini-2.5-flash", input="hello")
    assert result.output_text == "answer"
    fake_models.generate_content.assert_called_once()


def test_gemini_function_call_is_normalized():
    fake_models = Mock()
    fake_models.generate_content.return_value = fake_response("", {"sku": "MS-1"})
    client = llm._GeminiClient.__new__(llm._GeminiClient)
    client._client = SimpleNamespace(models=fake_models)
    client.responses = llm._GeminiResponses(client._client)
    result = client.responses.create(model="gemini-2.5-flash", input="check stock")
    assert result.output[0].type == "function_call"
    assert json.loads(result.output[0].arguments) == {"sku": "MS-1"}


def test_gemini_structured_parse_validates_pydantic():
    fake_models = Mock()
    payload = {"customer": "Ravi", "intent": "status", "line_items": [], "confidence": 1.0}
    fake_models.generate_content.return_value = fake_response(json.dumps(payload))
    client = llm._GeminiClient.__new__(llm._GeminiClient)
    client._client = SimpleNamespace(models=fake_models)
    client.responses = llm._GeminiResponses(client._client)
    result = client.responses.parse(model="gemini-2.5-flash", input="status", text_format=OrderRequest)
    assert isinstance(result.output_parsed, OrderRequest)
