from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.errors import ServiceError
from app.models.domain import ErrorEnvelope, GenerateCommentsRequest, ReplyRequest
from app.services.pipeline import CommentAgentService, build_service


def create_app(
    settings: Settings | None = None,
    service: CommentAgentService | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()
    app = FastAPI(title=app_settings.app_name, version="0.1.0")
    app.state.service = service or build_service(app_settings)

    @app.exception_handler(ServiceError)
    async def handle_service_error(_: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorEnvelope(
                error={
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=ErrorEnvelope(
                error={
                    "code": "validation_error",
                    "message": "请求参数校验失败",
                    "details": jsonable_encoder(exc.errors()),
                }
            ).model_dump(),
        )

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "service": app_settings.app_name}

    @app.post("/api/v1/comments/generate")
    async def generate_comments(request: GenerateCommentsRequest):
        return await app.state.service.generate(request)

    @app.post("/api/v1/comments/reply")
    async def reply_to_post(request: ReplyRequest):
        return await app.state.service.reply(request)

    return app


app = create_app()
