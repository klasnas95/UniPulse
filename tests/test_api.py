"""Интеграционные тесты FastAPI-сервера UniPulse (загрузка CSV, Human-in-the-Loop, экспорт, настройки)."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import DATA_DIR
from backend.app.main import app

client = TestClient(app)


def test_health_and_initial_demo_analysis() -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    a = client.get("/api/analysis")
    assert a.status_code == 200
    data = a.json()
    assert data["summary"]["total_appeals"] >= 300
    assert len(data["incidents"]) >= 10
    assert len(data["pulse"]) >= 5


def test_upload_cp1251_csv_and_human_in_the_loop_actions() -> None:
    raw = (DATA_DIR / "appeals_holdout_cp1251.csv").read_bytes()
    resp = client.post(
        "/api/analyze/upload",
        files={"appeals_file": ("jury_test.csv", raw, "text/csv")},
        data={"use_llm": "false"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["summary"]["total_appeals"] == 150
    assert payload["csv_meta"]["encoding"] == "cp1251"
    assert len(payload["incidents"]) >= 8

    # Подтверждение инцидента оператором
    first_inc = payload["incidents"][0]
    patch_resp = client.patch(
        f"/api/incidents/{first_inc['incident_id']}",
        json={"status": "confirmed", "operator_note": "Проверено дежурным инженером"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "confirmed"

    # Открепление одного обращения
    detach_resp = client.post(
        "/api/incidents/detach",
        json={
            "incident_id": first_inc["incident_id"],
            "appeal_id": first_inc["appeal_ids"][0],
        },
    )
    assert detach_resp.status_code == 200

    # Проверка экспортов
    assert client.get("/api/export/csv").status_code == 200
    assert client.get("/api/export/json").status_code == 200
    pdf_r = client.get("/api/export/pdf")
    assert pdf_r.status_code == 200
    assert pdf_r.content.startswith(b"%PDF")


def test_settings_switch_and_masking() -> None:
    r = client.get("/api/settings")
    assert r.status_code == 200
    s = r.json()
    assert "provider" in s

    upd = client.post(
        "/api/settings",
        json={"provider": "extractive_fallback", "cluster_threshold": 0.45},
    )
    assert upd.status_code == 200
    assert upd.json()["provider"] == "extractive_fallback"

    t = client.post("/api/settings/test", params={"provider": "extractive_fallback"})
    assert t.status_code == 200
    assert t.json()["ok"] is True


def test_building_stats_and_analyst_chat_endpoint() -> None:
    a = client.get("/api/analysis")
    assert a.status_code == 200
    data = a.json()
    assert len(data["building_stats"]) >= 4
    assert len(data["department_stats"]) >= 4

    # Проверяем чат ИИ-Аналитика (в автономном режиме — гарантированно быстрый и без сети)
    client.post("/api/settings", json={"provider": "extractive_fallback"})
    chat = client.post(
        "/api/analyst/chat",
        json={"question": "Сколько персональных данных скрыл Щит ПДн?", "history": []},
    )
    assert chat.status_code == 200
    body = chat.json()
    assert "ПДн" in body["answer"] or "маскир" in body["answer"].lower()


def test_bot_support_distinguishes_greeting_from_incident_and_bubbles_to_top() -> None:
    client.post("/api/analyze/preset/demo", params={"use_llm": "false"})
    client.post("/api/settings", json={"provider": "extractive_fallback"})

    before_count = client.get("/api/analysis").json()["summary"]["total_appeals"]

    # 1. Приветствие НИКОГДА не должно создавать обращение!
    r_hi = client.post("/api/bot/support", json={"message": "привет", "user_name": "Ахмед"})
    assert r_hi.status_code == 200
    hi_data = r_hi.json()
    assert hi_data["intent"] == "chat"
    assert hi_data["created_appeal_id"] is None
    assert client.get("/api/analysis").json()["summary"]["total_appeals"] == before_count

    # 2. Реальная жалоба должна фиксироваться и сразу подниматься на #1 списка инцидентов!
    r_inc = client.post(
        "/api/bot/support",
        json={"message": "В 305 кабинете второго корпуса не открывается сайт Google", "channel": "telegram"},
    )
    assert r_inc.status_code == 200
    inc_data = r_inc.json()
    assert inc_data["intent"] == "incident_report"
    assert inc_data["created_appeal_id"] is not None
    assert inc_data["matched_incident"] is not None

    top_card = client.get("/api/analysis").json()["incidents"][0]
    assert top_card["incident_id"] == inc_data["matched_incident"]["incident_id"]
    assert top_card["is_live_updated"] is True

    # 3. Кнопка «У меня тоже (+1)» увеличивает счётчик и держит карточку сверху
    target_id = client.get("/api/analysis").json()["incidents"][3]["incident_id"]
    before_target_cnt = client.get("/api/analysis").json()["incidents"][3]["appeals_count"]
    r_me = client.post(f"/api/incidents/{target_id}/me-too")
    assert r_me.status_code == 200
    assert r_me.json()["appeals_count"] == before_target_cnt + 1
    assert client.get("/api/analysis").json()["incidents"][0]["incident_id"] == target_id
