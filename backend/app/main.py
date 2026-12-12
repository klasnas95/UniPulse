"""FastAPI-сервер UniPulse: REST API + выдача собранного React SPA на одном порту."""

from __future__ import annotations

import hmac
import json
import logging
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .config import FRONTEND_DIST_DIR
from .exporter import (
    export_executive_pdf,
    export_incidents_csv,
    export_official_memo_pdf,
    export_result_json,
)
from .media_service import UPLOADS_DIR
from .models import (
    AdminChatPostRequest,
    AnalystChatRequest,
    BotSupportRequest,
    CommunityChatPostRequest,
    DetachAppealRequest,
    IncidentVerifyRequest,
    LiveAppealInput,
    MergeIncidentsRequest,
    OperatorActionRequest,
    SettingsUpdateRequest,
)
from .state import AppState

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("unipulse.api")

state = AppState()

app = FastAPI(
    title="UniPulse — Цифровой пульс университета",
    description="ИИ-система выявления системных проблем университета по обращениям студентов и сотрудников.",
    version="1.0.0",
)

class TelegramIframeHeaderMiddleware:
    """Чистый ASGI-middleware без BaseHTTPMiddleware (не конфликтует с GZip и CloudPub на iOS Safari)."""

    def __init__(self, app_inner: Any) -> None:
        self.app = app_inner

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                raw_headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() != b"x-frame-options"
                ]
                raw_headers.append(
                    (
                        b"content-security-policy",
                        b"frame-ancestors 'self' https://web.telegram.org https://*.telegram.org https://t.me *",
                    )
                )
                message = {**message, "headers": raw_headers}
            await send(message)

        await self.app(scope, receive, send_wrapper)


app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TelegramIframeHeaderMiddleware)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "profile": state.config.llm.profile,
        "llm_provider": state.config.llm.provider,
        "embedding_model": state.config.llm.embedding_model,
        "dataset_loaded": state.result.dataset_name if state.result else None,
        "telegram_configured": bool(state.config.telegram_bot_token.strip()),
        "admin_bot_configured": bool(state.config.admin_bot_token.strip()),
    }


@app.get("/api/analysis")
def get_analysis() -> dict[str, Any]:
    res = state.ensure_demo_loaded(use_llm=False)
    return res.model_dump()


@app.get("/api/pulse-version")
def get_pulse_version() -> dict[str, Any]:
    """Сверхлёгкий маркер (~80 байт) для live-обновления на телефоне без скачивания 400 КБ каждые 5 сек."""
    res = state.ensure_demo_loaded(use_llm=False)
    top_ts = res.incidents[0].updated_at if res.incidents else ""
    top_id = res.incidents[0].incident_id if res.incidents else ""
    version = (
        f"{res.dataset_name}:r{state.revision}:c{state.admin_chat_revision}:p{state.community_chat_revision}:"
        f"{res.summary.total_appeals}:{res.summary.total_incidents}:{top_id}:{top_ts}"
    )
    return {
        "version": version,
        "total_appeals": res.summary.total_appeals,
        "admin_chat_revision": state.admin_chat_revision,
        "community_chat_revision": state.community_chat_revision,
    }


@app.get("/api/admin-bot/events")
def get_admin_bot_events(after: int = Query(default=0, ge=0)) -> dict[str, Any]:
    """Лента новых живых обращений и чатов для служебного Telegram-бота айтишников."""
    return state.get_admin_events(after_id=after)


@app.get("/api/student-bot/events")
def get_student_bot_events(after: int = Query(default=0, ge=0)) -> dict[str, Any]:
    """Лента проактивных Push-уведомлений студентам (статус «Решается» и проверка «Решена»)."""
    return state.get_student_events(after_id=after)


@app.get("/api/admin/reporters")
def get_admin_reporters() -> dict[str, Any]:
    """Список авторов живых обращений (TG ID / @username) для Админ-панели."""
    return {"reporters": state.get_admin_reporters()}


@app.post("/api/analyze/preset/{preset}")
def analyze_preset(
    preset: str,
    use_llm: bool = Query(default=False),
) -> dict[str, Any]:
    try:
        res = state.analyze_preset(preset=preset, use_llm=use_llm)
        return res.model_dump()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Preset analysis failed")
        raise HTTPException(status_code=500, detail=f"Ошибка анализа: {exc}") from exc


@app.post("/api/analyze/upload")
async def analyze_upload(
    appeals_file: UploadFile = File(...),
    departments_file: UploadFile | None = File(default=None),
    use_llm: bool = Form(default=True),
    column_overrides_json: str = Form(default=""),
) -> dict[str, Any]:
    try:
        appeals_bytes = await appeals_file.read()
        if not appeals_bytes:
            raise HTTPException(status_code=400, detail="Загруженный CSV-файл пуст.")
        dept_bytes = await departments_file.read() if departments_file else None
        overrides = json.loads(column_overrides_json) if column_overrides_json.strip() else None
        res = state.analyze_bytes(
            appeals_bytes=appeals_bytes,
            filename=appeals_file.filename or "uploaded.csv",
            departments_bytes=dept_bytes,
            use_llm=use_llm,
            column_overrides=overrides,
        )
        return res.model_dump()
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("CSV upload analysis failed")
        raise HTTPException(status_code=500, detail=f"Ошибка обработки CSV: {exc}") from exc


@app.post("/api/appeals/live")
def add_live_appeal(payload: LiveAppealInput) -> dict[str, Any]:
    outcome = state.add_live_appeal(payload)
    return {
        "appeal": outcome["appeal"].model_dump(),
        "matched_incident": (
            outcome["matched_incident"].model_dump() if outcome["matched_incident"] else None
        ),
        "status_notice": outcome.get("status_notice", ""),
        "created_new_incident": outcome["created_new_incident"],
        "match_score": outcome["match_score"],
        "split_count": outcome.get("split_count", 1),
        "items": outcome.get("items", []),
        "summary": state.ensure_demo_loaded(use_llm=False).summary.model_dump(),
    }


@app.post("/api/appeals/photo")
async def add_photo_appeal(
    photo_file: UploadFile = File(...),
    caption: str = Form(default=""),
    building: str | None = Form(default=None),
    room: str | None = Form(default=None),
    channel: str = Form(default="telegram_photo"),
    reporter_tg_id: int | None = Form(default=None),
    reporter_username: str | None = Form(default=None),
    reporter_name: str | None = Form(default=None),
) -> dict[str, Any]:
    raw = await photo_file.read()
    try:
        outcome = state.ingest_photo_appeal(
            image_bytes=raw,
            caption=caption,
            building=building or None,
            room=room or None,
            channel=channel,
            reporter_tg_id=reporter_tg_id,
            reporter_username=reporter_username,
            reporter_name=reporter_name,
        )
        return {
            "appeal": outcome["appeal"].model_dump(),
            "matched_incident": (
                outcome["matched_incident"].model_dump() if outcome["matched_incident"] else None
            ),
            "status_notice": outcome.get("status_notice", ""),
            "photo_url": outcome["photo_url"],
            "vision_description": outcome.get("vision_description", ""),
            "created_new_incident": outcome["created_new_incident"],
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/incidents/{incident_id}/photo")
async def attach_photo_to_incident(
    incident_id: str,
    photo_file: UploadFile = File(...),
    caption: str = Form(default=""),
    reporter_tg_id: int | None = Form(default=None),
    reporter_username: str | None = Form(default=None),
    reporter_name: str | None = Form(default=None),
) -> dict[str, Any]:
    raw = await photo_file.read()
    try:
        return state.attach_photo_to_incident(
            incident_id=incident_id,
            image_bytes=raw,
            caption=caption,
            reporter_tg_id=reporter_tg_id,
            reporter_username=reporter_username,
            reporter_name=reporter_name,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/appeals/voice")
async def add_voice_appeal(
    audio_file: UploadFile = File(...),
    channel: str = Form(default="telegram_voice"),
    reporter_tg_id: int | None = Form(default=None),
    reporter_username: str | None = Form(default=None),
    reporter_name: str | None = Form(default=None),
    last_incident_id: str | None = Form(default=None),
) -> dict[str, Any]:
    raw = await audio_file.read()
    try:
        return state.ingest_voice_appeal(
            audio_bytes=raw,
            filename=audio_file.filename or "voice.ogg",
            channel=channel,
            reporter_tg_id=reporter_tg_id,
            reporter_username=reporter_username,
            reporter_name=reporter_name,
            last_incident_id=last_incident_id or None,
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/uploads/{filename}")
def serve_uploaded_media(filename: str) -> Response:
    safe_name = Path(filename).name
    target = UPLOADS_DIR / safe_name
    if not safe_name or not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден")
    return FileResponse(str(target), media_type="image/jpeg")


@app.post("/api/incidents/{incident_id}/verify")
def verify_incident(incident_id: str, req: IncidentVerifyRequest) -> dict[str, Any]:
    try:
        return state.verify_incident(incident_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/incidents/{incident_id}/memo")
def create_official_memo(incident_id: str) -> dict[str, Any]:
    try:
        memo, _card = state.generate_official_memo(incident_id)
        return memo.model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/incidents/{incident_id}/memo/pdf")
def download_official_memo_pdf(incident_id: str) -> Response:
    try:
        memo, card = state.generate_official_memo(incident_id)
        pdf_bytes = export_official_memo_pdf(memo, card)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="memo_{incident_id}.pdf"'
            },
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/community/chat")
def get_community_chat(limit: int = Query(default=100, ge=1, le=200)) -> dict[str, Any]:
    """Общий чат пользователей (только на сайте)."""
    return state.get_community_chat(limit=limit)


@app.post("/api/community/chat")
def post_community_chat(req: CommunityChatPostRequest) -> dict[str, Any]:
    """Отправка сообщения в общий чат пользователей на сайте (с защитой ПДн)."""
    try:
        return state.post_community_chat(req).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/incidents/{incident_id}")
def update_incident(incident_id: str, action: OperatorActionRequest) -> dict[str, Any]:
    try:
        return state.update_incident(incident_id, action)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/incidents/{incident_id}/enrich")
def enrich_incident(incident_id: str) -> dict[str, Any]:
    try:
        return state.enrich_incident(incident_id).model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/incidents/{incident_id}/tribunal")
def run_incident_tribunal(incident_id: str) -> dict[str, Any]:
    try:
        return state.run_incident_tribunal(incident_id).model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/analysis/enrich")
def enrich_top_incidents(limit: int = Query(default=8, ge=1, le=25)) -> dict[str, Any]:
    res = state.enrich_top_incidents(limit=limit)
    return res.model_dump()


@app.post("/api/analysis/deep-link")
def deep_causal_link() -> dict[str, Any]:
    return state.run_deep_causal_link()


@app.post("/api/analyst/chat")
def analyst_chat(req: AnalystChatRequest) -> dict[str, Any]:
    return state.ask_analyst(req).model_dump()


@app.post("/api/bot/support")
def bot_support(req: BotSupportRequest) -> dict[str, Any]:
    return state.handle_bot_support(req).model_dump()


@app.post("/api/incidents/{incident_id}/me-too")
def incident_me_too(incident_id: str) -> dict[str, Any]:
    try:
        return state.confirm_me_too(incident_id, channel="miniapp").model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/incidents/detach")
def detach_appeal(req: DetachAppealRequest) -> dict[str, Any]:
    try:
        res = state.detach_appeal(req.incident_id, req.appeal_id)
        return res.model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/incidents/merge")
def merge_incidents(req: MergeIncidentsRequest) -> dict[str, Any]:
    try:
        res = state.merge_incidents(req.source_incident_id, req.target_incident_id)
        return res.model_dump()
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return state.config.llm.public_view()


@app.post("/api/settings")
def update_settings(req: SettingsUpdateRequest) -> dict[str, Any]:
    return state.update_llm_settings(req)


@app.post("/api/settings/test")
def test_settings(provider: str | None = Query(default=None)) -> dict[str, Any]:
    return state.pipeline.llm.test_connection(provider=provider)  # type: ignore[arg-type]


@app.post("/api/admin/login")
def admin_login(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Проверка пароля входа в Админ-панель (admin111 -> Кабинет 111, admin222 -> Кабинет 222)."""
    entered = str(payload.get("password", "")).strip()
    account = state.config.resolve_admin_account(entered)
    if account is None:
        raise HTTPException(status_code=401, detail="Неверный пароль администратора.")
    return {"ok": True, **account}


@app.get("/api/admin/chat")
def get_admin_chat(
    limit: int = Query(default=100, ge=1, le=200),
    room: str = Query(default="all", pattern="^(all|general|dm)$"),
) -> dict[str, Any]:
    """Общий и личный служебные чаты кабинетов 111 и 222 (сайт + Админ Mini App + Админ-бот)."""
    return state.get_admin_chat(limit=limit, room=room)


@app.post("/api/admin/chat")
def post_admin_chat(req: AdminChatPostRequest) -> dict[str, Any]:
    """Отправка сообщения в общий служебный чат кабинетов 111 и 222."""
    try:
        return state.post_admin_chat(req).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/evaluate")
def run_evaluation(
    dataset: str = Query(default="new_100", pattern="^(new_100|all|demo|holdout)$"),
) -> dict[str, Any]:
    report = state.run_evaluation(dataset=dataset)
    return report.model_dump()


@app.get("/api/export/csv")
def export_csv() -> Response:
    res = state.ensure_demo_loaded(use_llm=False)
    data = export_incidents_csv(res)
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="unipulse_incidents.csv"'},
    )


@app.get("/api/export/json")
def export_json() -> Response:
    res = state.ensure_demo_loaded(use_llm=False)
    data = export_result_json(res)
    return Response(
        content=data,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="unipulse_report.json"'},
    )


@app.get("/api/export/pdf")
def export_pdf() -> Response:
    res = state.ensure_demo_loaded(use_llm=False)
    data = export_executive_pdf(res)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="unipulse_executive_report.pdf"'},
    )


# Раздача собранного React SPA (один порт для сайта + API!)
if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        candidate: Path = FRONTEND_DIST_DIR / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(
            str(FRONTEND_DIST_DIR / "index.html"),
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )
