import json
import logging
from contextlib import asynccontextmanager, nullcontext
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, Status, StatusCode, format_span_id, format_trace_id
from prometheus_client import Counter, Histogram
from starlette.concurrency import run_in_threadpool

log = logging.getLogger("uvicorn.error")
requests = Counter("finshield_http_requests", "HTTP requests", ["route", "status"])
latency = Histogram("finshield_http_duration_seconds", "HTTP latency", ["route"])
untraced_paths = {"/health/live", "/health/ready", "/metrics"}


def trace_provider(endpoint: str | None) -> TracerProvider | None:
    if not endpoint:
        return None
    provider = TracerProvider(resource=Resource.create({"service.name": "finshield-api"}))
    exporter = OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces", timeout=5)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


def telemetry_lifespan(provider: TracerProvider | None):
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            if provider is not None:
                await run_in_threadpool(provider.shutdown)

    return lifespan


def instrument_requests(app: FastAPI, provider: TracerProvider | None, *, api_prefix: str) -> None:
    tracer = provider.get_tracer(__name__) if provider else None
    api_root = api_prefix + "/"

    @app.middleware("http")
    async def observe(request: Request, call_next):
        started = perf_counter()
        request_id = str(uuid4())
        status = 500
        context = nullcontext()
        if tracer is not None and request.url.path not in untraced_paths:
            context = tracer.start_as_current_span(
                "HTTP request",
                kind=SpanKind.SERVER,
                record_exception=False,
                set_status_on_exception=False,
            )
        with context as span:
            try:
                response = await call_next(request)
                status = response.status_code
                response.headers["X-Request-ID"] = request_id
                response.headers["Cache-Control"] = "no-store"
                response.headers["X-Content-Type-Options"] = "nosniff"
                return response
            finally:
                route = getattr(request.scope.get("route"), "path", "unmatched")
                # Recent FastAPI versions expose the original router path in the scope,
                # while older versions include the mount prefix in the route object.
                if (
                    route != "unmatched"
                    and request.url.path.startswith(api_root)
                    and not route.startswith(api_root)
                ):
                    route = api_prefix + route
                duration = perf_counter() - started
                requests.labels(route, str(status)).inc()
                latency.labels(route).observe(duration)
                event = {
                    "event": "http.request",
                    "request_id": request_id,
                    "route": route,
                    "method": request.method,
                    "status": status,
                    "duration_ms": round(duration * 1000, 1),
                }
                if span is not None and span.is_recording():
                    # Instrument matched templates only. URLs, query strings and payloads
                    # can contain case references or other data that should stay in FinShield.
                    span.update_name(f"{request.method} {route}")
                    span.set_attributes(
                        {
                            "http.request.method": request.method,
                            "http.route": route,
                            "http.response.status_code": status,
                            "finshield.request_id": request_id,
                        }
                    )
                    if status >= 500:
                        span.set_status(Status(StatusCode.ERROR))
                    span_context = span.get_span_context()
                    event["trace_id"] = format_trace_id(span_context.trace_id)
                    event["span_id"] = format_span_id(span_context.span_id)
                log.info(json.dumps(event))
