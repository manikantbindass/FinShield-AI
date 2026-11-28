import json
import logging
from secrets import token_urlsafe

import httpx
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from apps.api import regulatory
from apps.api.config import Settings
from apps.api.telemetry import instrument_requests, telemetry_lifespan
from services.compliance_engine.retrieval import INSUFFICIENT


def test_otel_correlates_logs_and_uses_route_templates(caplog):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    app = FastAPI(lifespan=telemetry_lifespan(provider))
    instrument_requests(app, provider, api_prefix="/v1")
    router = APIRouter()

    @router.get("/cases/{case_id}")
    def load_case(case_id: str):
        return {"id": case_id}

    app.include_router(router, prefix="/v1")
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    private_value = token_urlsafe(18)
    with TestClient(app) as client:
        response = client.get(f"/v1/cases/{private_value}", params={"query": private_value})
        (span,) = exporter.get_finished_spans()
        assert response.status_code == 200
        assert span.name == "GET /v1/cases/{case_id}"
        assert dict(span.attributes) == {
            "http.request.method": "GET",
            "http.route": "/v1/cases/{case_id}",
            "http.response.status_code": 200,
            "finshield.request_id": response.headers["x-request-id"],
        }
        event = json.loads(caplog.records[-1].message)
        assert event["trace_id"] == f"{span.context.trace_id:032x}"
        assert event["span_id"] == f"{span.context.span_id:016x}"
        assert event["request_id"] == response.headers["x-request-id"]
        assert private_value not in caplog.records[-1].message


def test_authenticated_reranking_is_opt_in_and_cannot_return_provider_text(signed_in, monkeypatch):
    client, headers, _ = signed_in
    token = token_urlsafe(18)
    config = Settings(
        _env_file=None,
        environment="test",
        llm_base_url="https://provider.example.invalid/v1",
        llm_model="test-reranker",
        llm_api_key=token,
    )
    assert token not in repr(config)
    monkeypatch.setattr(regulatory, "settings", lambda: config)
    messages = []
    responses = iter(("1", "0", "0,1", "Unverified assertion"))

    def reranker(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://provider.example.invalid/v1/chat/completions"
        assert request.headers["authorization"] == f"Bearer {token}"
        messages.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": next(responses)}}]})

    with httpx.Client(transport=httpx.MockTransport(reranker)) as provider:
        monkeypatch.setattr("services.compliance_engine.retrieval.httpx.post", provider.post)
        path = "/v1/regulatory/query"
        question = "What does the payment security standard say about privileged authentication?"
        body = {"question": question, "use_provider": True}
        default = client.post(path, headers=headers, json={"question": question}).json()
        assert default["sources"]
        assert not messages
        unsupported = client.post(
            path, headers=headers, json={**body, "question": "Quantum livestock harvest greenhouse"}
        ).json()
        assert unsupported == {"answer": INSUFFICIENT, "sources": []}
        assert not messages
        reranked = client.post(path, headers=headers, json=body).json()
        assert reranked == default
        assert messages[0]["model"] == "test-reranker"
        assert question in messages[0]["messages"][-1]["content"]
        assert default["sources"][0]["content"] in messages[0]["messages"][-1]["content"]
        assert client.post(path, headers=headers, json=body).json() == unsupported
        assert client.post(path, headers=headers, json=body).json() == default
        assert client.post(path, headers=headers, json=body).json() == default
