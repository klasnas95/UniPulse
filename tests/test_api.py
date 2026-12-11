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


def test_incident_tribunal_endpoint_and_recompute_on_detach() -> None:
    client.post("/api/analyze/preset/demo", params={"use_llm": "false"})
    client.post("/api/settings", json={"provider": "extractive_fallback"})

    analysis = client.get("/api/analysis").json()
    target = next(c for c in analysis["incidents"] if c["appeals_count"] >= 3)
    inc_id = target["incident_id"]

    assert target["tribunal"]["prosecutor_ru"]
    assert target["tribunal"]["defender_ru"]
    assert target["tribunal"]["judge_ru"]

    resp = client.post(f"/api/incidents/{inc_id}/tribunal")
    assert resp.status_code == 200
    card = resp.json()
    assert card["tribunal"]["verdict"] in {"confirmed", "partial", "needs_review"}
    assert card["tribunal"]["prosecutor_ru"]
    assert card["tribunal"]["defender_ru"]
    assert card["tribunal"]["judge_ru"]

    # Открепление одного обращения должно пересчитать аудит (tribunal) без ошибок
    detach = client.post(
        "/api/incidents/detach",
        json={"incident_id": inc_id, "appeal_id": target["appeal_ids"][0]},
    )
    assert detach.status_code == 200
    updated_inc = next(c for c in detach.json()["incidents"] if c["incident_id"] == inc_id)
    assert str(target["appeals_count"] - 1) in updated_inc["tribunal"]["prosecutor_ru"]


def test_admin_status_in_progress_notifies_users_and_admin_events() -> None:
    """Проверяет сквозной сценарий: инженер ставит «Решается (14:00)» -> сайт и бот сразу отвечают об этом + событие в Админ-бот."""
    client.post("/api/analyze/preset/chgu_v2", params={"use_llm": "false"})
    client.post("/api/settings", json={"provider": "extractive_fallback"})

    analysis = client.get("/api/analysis").json()
    inc_321 = next(c for c in analysis["incidents"] if c.get("room") == "3-21" and "телекоммуникац" in c["department"].lower())
    inc_id = inc_321["incident_id"]

    v_before = client.get("/api/pulse-version").json()["version"]
    ev_before = client.get("/api/admin-bot/events", params={"after": 0}).json()["latest_id"]

    # 1. Инженер переводит проблему в статус «Решается» с ориентиром 14:00
    patch = client.patch(
        f"/api/incidents/{inc_id}",
        json={"status": "in_progress", "resolution_eta": "14:00"},
    )
    assert patch.status_code == 200
    assert patch.json()["status"] == "in_progress"
    assert patch.json()["resolution_eta"] == "14:00"
    assert client.get("/api/pulse-version").json()["version"] != v_before

    # 2. Студент сообщает о сбое через сайт -> получает уведомление с ориентиром 14:00 + событие летит в Админ-бот
    live = client.post(
        "/api/appeals/live",
        json={"text": "В ауд. 3-21 на Дудаева снова не работает интернет", "channel": "web"},
    )
    assert live.status_code == 200
    live_data = live.json()
    assert "14:00" in live_data["status_notice"]
    assert "Знаем про" in live_data["status_notice"]

    ev_after = client.get("/api/admin-bot/events", params={"after": ev_before}).json()
    assert len(ev_after["events"]) >= 1
    assert ev_after["events"][-1]["incident"]["incident_id"] == inc_id

    # 3. Студент пишет или спрашивает про 3-21 в Telegram-боте -> ему сразу отвечают, что проблема решается до 14:00
    bot_msg = client.post(
        "/api/bot/support",
        json={"message": "В 3-21 на Дудаева не открывается UComplex и нет интернета", "channel": "telegram"},
    )
    assert bot_msg.status_code == 200
    bot_data = bot_msg.json()
    assert "14:00" in bot_data["reply"]
    assert "14:00" in bot_data["status_notice"]

    # 4. Инженер отмечает проблему решённой
    done = client.patch(f"/api/incidents/{inc_id}", json={"status": "resolved"})
    assert done.status_code == 200
    assert done.json()["status"] == "resolved"


def test_admin_login_password_gate() -> None:
    bad = client.post("/api/admin/login", json={"password": "wrong"})
    assert bad.status_code == 401

    empty = client.post("/api/admin/login", json={"password": ""})
    assert empty.status_code == 401

    ok1 = client.post("/api/admin/login", json={"password": "admin111"})
    assert ok1.status_code == 200
    d1 = ok1.json()
    assert d1["ok"] is True
    assert d1["admin_id"] == "111"
    assert d1["name"] == "111"

    ok2 = client.post("/api/admin/login", json={"password": "admin222"})
    assert ok2.status_code == 200
    d2 = ok2.json()
    assert d2["ok"] is True
    assert d2["admin_id"] == "222"
    assert d2["name"] == "222"


def test_admin_chat_and_cabinet_attribution() -> None:
    from backend.app.main import state as app_state

    prev_msgs = list(app_state._admin_chat)
    prev_seq = app_state._admin_chat_seq
    prev_disk = app_state._admin_chat_path.read_text(encoding="utf-8") if app_state._admin_chat_path.exists() else None
    try:
        ev_before = client.get("/api/admin-bot/events", params={"after": 0}).json()["latest_id"]

        m1 = client.post(
            "/api/admin/chat",
            json={"room": "dm", "sender": "111", "text": "Беру 3-21 на себя", "source": "web", "incident_id": "INC-01"},
        )
        assert m1.status_code == 200
        assert m1.json()["sender"] == "111"
        assert m1.json()["room"] == "dm"

        m2 = client.post(
            "/api/admin/chat",
            json={"room": "general", "sender": "222", "text": "Смена принята, корпус №2 в работе", "source": "admin_miniapp"},
        )
        assert m2.status_code == 200
        assert m2.json()["sender"] == "222"
        assert m2.json()["room"] == "general"

        chat_all = client.get("/api/admin/chat").json()
        assert chat_all["counts"]["general"] >= 1
        assert chat_all["counts"]["dm"] >= 1
        assert len(client.get("/api/admin/chat", params={"room": "general"}).json()["messages"]) >= 1
        assert len(client.get("/api/admin/chat", params={"room": "dm"}).json()["messages"]) >= 1

        # Оба сообщения должны улететь в ленту событий Админ-бота
        ev_after = client.get("/api/admin-bot/events", params={"after": ev_before}).json()["events"]
        chat_events = [e for e in ev_after if e["event_type"] == "admin_chat"]
        assert len(chat_events) >= 2
        assert {e["sender"] for e in chat_events} >= {"111", "222"}

        # Проверка атрибуции updated_by на инциденте
        inc_id = client.get("/api/analysis").json()["incidents"][0]["incident_id"]
        upd = client.patch(f"/api/incidents/{inc_id}", json={"status": "in_progress", "updated_by": "222"})
        assert upd.status_code == 200
        assert upd.json()["updated_by"] == "222"
    finally:
        app_state._admin_chat = prev_msgs
        app_state._admin_chat_seq = prev_seq
        if prev_disk is not None:
            app_state._admin_chat_path.write_text(prev_disk, encoding="utf-8")
        elif app_state._admin_chat_path.exists():
            app_state._admin_chat_path.unlink()


def test_evaluate_new_100_and_all_datasets() -> None:
    r100 = client.post("/api/evaluate", params={"dataset": "new_100"})
    assert r100.status_code == 200
    d100 = r100.json()
    assert d100["total_samples"] == 100
    assert d100["classification_accuracy"] >= 0.85
    assert all(st["passed"] for st in d100["stress_tests"])

    rall = client.post("/api/evaluate", params={"dataset": "all"})
    assert rall.status_code == 200
    dall = rall.json()
    assert dall["total_samples"] == 495
    assert dall["classification_accuracy"] >= 0.85
    assert all(st["passed"] for st in dall["stress_tests"])


def test_student_push_verify_reopen_reporters_memo_photo_and_community_chat() -> None:
    import io
    from PIL import Image
    from backend.app.main import state as app_state

    prev_watchers = {k: list(v) for k, v in app_state._incident_watchers.items()}
    prev_pub = list(app_state._community_chat)
    prev_pub_seq = app_state._community_chat_seq
    prev_w_disk = app_state._watchers_path.read_text(encoding="utf-8") if app_state._watchers_path.exists() else None
    prev_c_disk = app_state._community_chat_path.read_text(encoding="utf-8") if app_state._community_chat_path.exists() else None
    created_photo_path = None

    try:
        client.post("/api/analyze/preset/chgu_v2", params={"use_llm": "false"})
        client.post("/api/settings", json={"provider": "extractive_fallback"})

        # 1. Студент отправляет фото с TG ID — фото сохраняется, автор фиксируется для админа
        img_buf = io.BytesIO()
        Image.new("RGB", (64, 64), color=(12, 133, 119)).save(img_buf, format="JPEG")
        ev_s_before = client.get("/api/student-bot/events", params={"after": 0}).json()["latest_id"]

        p_resp = client.post(
            "/api/appeals/photo",
            files={"photo_file": ("broken.jpg", img_buf.getvalue(), "image/jpeg")},
            data={
                "caption": "В ауд. 3-21 на Дудаева не работает интернет и роутер мигает красным",
                "reporter_tg_id": "777001122",
                "reporter_username": "student_demo",
                "reporter_name": "Ислам",
            },
        )
        assert p_resp.status_code == 200
        p_data = p_resp.json()
        assert p_data["photo_url"].startswith("/api/uploads/photo_")
        inc_id = p_data["matched_incident"]["incident_id"]
        assert p_data["photo_url"] in p_data["matched_incident"]["photo_urls"]
        assert client.get(p_data["photo_url"]).status_code == 200
        created_photo_path = DATA_DIR / "uploads" / Path(p_data["photo_url"]).name

        # Админ видит TG ID автора и текст его сообщения через /api/admin/reporters
        reps = client.get("/api/admin/reporters").json()["reporters"]
        assert any(
            r.get("tg_id") == 777001122 and "интернет" in str(r.get("message", "")).lower()
            for r in reps.get(inc_id, [])
        )

        # 2. Админ ставит «Решается (15:00)» -> студенту в очередь летит student_notify!
        client.patch(f"/api/incidents/{inc_id}", json={"status": "in_progress", "resolution_eta": "15:00"})
        s_evs = client.get("/api/student-bot/events", params={"after": ev_s_before}).json()["events"]
        assert any(e["event_type"] == "student_notify" and 777001122 in e["tg_ids"] for e in s_evs)

        # 3. Админ ставит «Решена» -> студенту летит опрос student_verify!
        ev_s_mid = client.get("/api/student-bot/events", params={"after": 0}).json()["latest_id"]
        client.patch(f"/api/incidents/{inc_id}", json={"status": "resolved"})
        s_evs2 = client.get("/api/student-bot/events", params={"after": ev_s_mid}).json()["events"]
        assert any(e["event_type"] == "student_verify" and 777001122 in e["tg_ids"] for e in s_evs2)

        # 4. Студент жмёт «👎 Всё ещё не работает» -> инцидент возвращается в очередь ("new"), НЕ в "in_progress"!
        reopen = client.post(
            f"/api/incidents/{inc_id}/verify",
            json={"ok": False, "reporter_tg_id": 777001122, "reporter_username": "student_demo"},
        )
        assert reopen.status_code == 200
        assert reopen.json()["status"] == "new"
        assert reopen.json()["resolution_eta"] == ""
        assert reopen.json()["reopened_count"] >= 1

        # 5. Генератор служебной записки проректору (JSON + кириллический PDF)
        memo = client.post(f"/api/incidents/{inc_id}/memo")
        assert memo.status_code == 200
        m_data = memo.json()
        assert m_data["incident_id"] == inc_id
        assert "Проректору" in m_data["addressee"]
        pdf_r = client.get(f"/api/incidents/{inc_id}/memo/pdf")
        assert pdf_r.status_code == 200
        assert pdf_r.content.startswith(b"%PDF")

        # 6. Общий чат пользователей (только сайт) + маскировка ПДн
        c_post = client.post(
            "/api/community/chat",
            json={"author_name": "Магомед", "text": "В 3-21 починили? Мой номер +7 928 123-45-67"},
        )
        assert c_post.status_code == 200
        c_msg = c_post.json()
        assert "123-45-67" not in c_msg["text"]
        assert c_msg["pii_redacted"] >= 1
        assert len(client.get("/api/community/chat").json()["messages"]) >= 1

        # 7. Диалоговое доприкрепление фото к существующей заявке + вопрос статуса заявки
        ask_photo = client.post(
            "/api/bot/support",
            json={
                "message": "Можешь прикрепить к нему ещё и фото?",
                "last_incident_id": inc_id,
                "channel": "telegram",
            },
        )
        assert ask_photo.status_code == 200
        ap_data = ask_photo.json()
        assert ap_data["intent"] == "attach_photo"
        assert ap_data["target_incident_id"] == inc_id
        assert "фото" in ap_data["reply"].lower()

        # Прикрепляем дополнительное фото прямо к существующей заявке inc_id
        attach_r = client.post(
            f"/api/incidents/{inc_id}/photo",
            files={"photo_file": ("extra.jpg", img_buf.getvalue(), "image/jpeg")},
            data={"caption": "Вот фото роутера", "reporter_tg_id": "777001122"},
        )
        assert attach_r.status_code == 200
        extra_url = attach_r.json()["photo_url"]
        assert extra_url in attach_r.json()["incident"]["photo_urls"]
        extra_disk = DATA_DIR / "uploads" / Path(extra_url).name
        if extra_disk.exists():
            extra_disk.unlink(missing_ok=True)
    finally:
        app_state._incident_watchers = prev_watchers
        app_state._community_chat = prev_pub
        app_state._community_chat_seq = prev_pub_seq
        if prev_w_disk is not None:
            app_state._watchers_path.write_text(prev_w_disk, encoding="utf-8")
        elif app_state._watchers_path.exists():
            app_state._watchers_path.unlink()
        if prev_c_disk is not None:
            app_state._community_chat_path.write_text(prev_c_disk, encoding="utf-8")
        elif app_state._community_chat_path.exists():
            app_state._community_chat_path.unlink()
        if created_photo_path and created_photo_path.exists():
            created_photo_path.unlink(missing_ok=True)


def test_multi_issue_splitting_and_human_cluster_summary() -> None:
    """Проверяет: 1) разделение 2 независимых проблем на 2 разные службы/карточки;
    2) сохранение причинной пары (Wi-Fi + UComplex) как 1 проблемы;
    3) осмысленную общую характеристику без сухого шаблона [UP-...]."""
    client.post("/api/analyze/preset/chgu_v2", params={"use_llm": "false"})
    client.post("/api/settings", json={"provider": "extractive_fallback"})

    # 1. Проверяем осмысленную общую характеристику на карточке с интернетом в 3-21
    analysis = client.get("/api/analysis").json()
    inc_321 = next(
        c for c in analysis["incidents"] if c.get("room") == "3-21" and "телекоммуникац" in c["department"].lower()
    )
    assert "Зафиксировано" not in inc_321["summary"]
    assert "Характерные сигналы" not in inc_321["summary"]
    assert "3-21" in inc_321["summary"]
    assert "интернет" in inc_321["summary"].lower() or "сет" in inc_321["summary"].lower()

    # 2. Одно сообщение с ДВУМЯ разными проблемами через /api/appeals/live -> разделяется на 2 заявки в разные службы!
    multi_live = client.post(
        "/api/appeals/live",
        json={
            "text": "В аудитории 3-21 на Дудаева пропал интернет и Wi-Fi, а ещё в столовой на Дудаева сломался терминал и огромная очередь",
            "channel": "web",
        },
    )
    assert multi_live.status_code == 200
    ml = multi_live.json()
    assert ml["split_count"] == 2
    assert len(ml["items"]) == 2
    depts = {it["department"].lower() for it in ml["items"]}
    assert any("телекоммуникац" in d for d in depts)
    assert any("питания" in d for d in depts)
    assert ml["items"][0]["incident_id"] != ml["items"][1]["incident_id"]

    # 3. То же самое через Telegram-поддержку (/api/bot/support)
    multi_bot = client.post(
        "/api/bot/support",
        json={
            "message": "В 3-21 на Дудаева не работает интернет, а в общежитии на Яшина нет горячей воды",
            "channel": "telegram",
        },
    )
    assert multi_bot.status_code == 200
    mb = multi_bot.json()
    assert mb["intent"] == "incident_report"
    assert len(mb["created_items"]) == 2
    assert mb["created_items"][0]["incident_id"] != mb["created_items"][1]["incident_id"]

    # 4. Причинно-связанная пара в одной аудитории (Wi-Fi + UComplex + телефон) НЕ должна рваться на 2 заявки!
    single_causal = client.post(
        "/api/appeals/live",
        json={
            "text": "В 3-21 на Дудаева пропал Wi-Fi и не открывается UComplex! Мой тел +7 928 555-01-42",
            "channel": "web",
        },
    )
    assert single_causal.status_code == 200
    sc = single_causal.json()
    assert sc["split_count"] == 1
    assert len(sc["items"]) == 1
    assert sc["appeal"]["pii_count"] >= 1

