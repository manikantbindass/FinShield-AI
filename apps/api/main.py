from fastapi import FastAPI, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from neo4j.exceptions import DriverError, Neo4jError
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse

from apps.api import analytics, auth, cases, compliance, cyber_assets, governance, regulatory
from apps.api.config import settings
from apps.api.db import database
from apps.api.telemetry import instrument_requests, telemetry_lifespan, trace_provider
from services.graph_engine.graph import driver

MAX_BODY = 2_100_000
API_PREFIX = "/v1"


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
    provider = trace_provider(config.otel_exporter_otlp_endpoint)
    app = FastAPI(
        title="FinShield AI",
        version="0.1.0",
        description="Independent financial risk intelligence",
        docs_url="/docs" if config.environment != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if config.environment != "production" else None,
        lifespan=telemetry_lifespan(provider),
    )
    for router in (
        auth.router,
        analytics.router,
        cyber_assets.router,
        cases.router,
        regulatory.router,
        compliance.router,
        governance.router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    app.add_middleware(RequestGuard)
    instrument_requests(app, provider, api_prefix=API_PREFIX)

    @app.exception_handler(RequestValidationError)
    async def sanitized_validation_error(_request, error):
        detail = [
            {"loc": issue["loc"], "msg": issue["msg"], "type": issue["type"]}
            for issue in error.errors()
        ]
        return JSONResponse({"detail": detail}, status_code=422)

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

    return app


app = create_app()
