import json
import logging
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from neo4j.exceptions import DriverError, Neo4jError
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse

from apps.api import analytics, auth, cases, governance, regulatory
from apps.api.config import settings
from apps.api.db import database
from services.graph_engine.graph import driver

MAX_BODY = 2_100_000
log = logging.getLogger("uvicorn.error")
requests = Counter("finshield_http_requests", "HTTP requests", ["route", "status"])
latency = Histogram("finshield_http_duration_seconds", "HTTP latency", ["route"])


class RequestGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["method"] in {"POST", "PUT", "PATCH"}:
            if any(
                value.lower() not in {b"identity"}
                for key, value in scope["headers"]
                if key == b"content-encoding"
            ):
                await JSONResponse({"detail": "Unsupported body encoding"}, 415)(
                    scope, receive, send
                )
                return
            body = bytearray()
            while True:
                event = await receive()
                if event["type"] == "http.disconnect":
                    return
                if len(body) + len(event.get("body", b"")) > MAX_BODY:
                    await JSONResponse({"detail": "Request body is too large"}, 413)(
                        scope,
                        receive,
                        send,
                    )
                    return
                body.extend(event.get("body", b""))
                if not event.get("more_body"):
                    break
            original = receive

            async def replay():
                nonlocal body
                if body is None:
                    return await original()
                event = {"type": "http.request", "body": bytes(body), "more_body": False}
                body = None
                return event

            await self.app(scope, replay, send)
        else:
            await self.app(scope, receive, send)


def create_app():
    config = settings()
    app = FastAPI(
        title="FinShield AI",
        version="0.1.0",
        description="Independent financial risk intelligence",
        docs_url="/docs" if config.environment != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if config.environment != "production" else None,
    )
    for router in (
        auth.router,
        analytics.router,
        cases.router,
        regulatory.router,
        governance.router,
    ):
        app.include_router(router, prefix="/v1")
    app.add_middleware(RequestGuard)

    @app.exception_handler(RequestValidationError)
    async def sanitized_validation_error(_request, error):
        detail = [
            {"loc": issue["loc"], "msg": issue["msg"], "type": issue["type"]}
            for issue in error.errors()
        ]
        return JSONResponse({"detail": detail}, status_code=422)

    @app.middleware("http")
    async def observe(request, call_next):
        started = perf_counter()
        request_id = str(uuid4())
        response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", "unmatched")
        duration = perf_counter() - started
        requests.labels(route, str(response.status_code)).inc()
        latency.labels(route).observe(duration)
        response.headers["X-Request-ID"] = request_id
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        log.info(
            json.dumps(
                {
                    "event": "http.request",
                    "request_id": request_id,
                    "route": route,
                    "method": request.method,
                    "status": response.status_code,
                    "duration_ms": round(duration * 1000, 1),
                }
            )
        )
        return response

    @app.get("/health/live", include_in_schema=False)
    def live():
        return {"status": "up"}

    @app.get("/health/ready", include_in_schema=False)
    def ready():
        try:
            with database(config.database_url).connect() as db:
                db.execute(text("SELECT 1 FROM alembic_version"))
            if config.redis_url:
                auth.redis_client(config.redis_url).ping()
            if config.neo4j_uri:
                driver(
                    config.neo4j_uri, config.neo4j_user, config.neo4j_password
                ).verify_connectivity()
        except (SQLAlchemyError, RedisError, DriverError, Neo4jError) as exc:
            raise HTTPException(503, "A dependency is unavailable") from exc
        return {"status": "ready"}

    if config.metrics_enabled:

        @app.get("/metrics", include_in_schema=False)
        def metrics():
            return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    if config.otel_exporter_otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        tracer = TracerProvider(resource=Resource.create({"service.name": "finshield-api"}))
        endpoint = f"{config.otel_exporter_otlp_endpoint.rstrip('/')}/v1/traces"
        tracer.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        FastAPIInstrumentor.instrument_app(
            app, tracer_provider=tracer, excluded_urls="health/.*,metrics"
        )
    return app


app = create_app()
