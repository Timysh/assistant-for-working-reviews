"""Запись отчётов об обработке отзывов в Google Таблицу (сервисный аккаунт)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import gspread
from gspread.exceptions import WorksheetNotFound

from review_assistant.config import (
    GOOGLE_SERVICE_ACCOUNT_JSON,
    GOOGLE_SHEETS_SPREADSHEET_ID,
    GOOGLE_SHEETS_WORKSHEET_NAME,
)

HEADERS = [
    "timestamp_utc",
    "telegram_user_id",
    "telegram_username",
    "review_text",
    "sentiment",
    "topic",
    "scenario",
    "confidence",
    "classification_summary",
    "draft_reply",
    "analytics_report",
]


def _worksheet():
    path = GOOGLE_SERVICE_ACCOUNT_JSON
    if not path:
        raise RuntimeError(
            "Задайте GOOGLE_SERVICE_ACCOUNT_JSON в .env — путь к JSON ключу сервисного аккаунта."
        )
    p = Path(path)
    if not p.is_file():
        raise RuntimeError(f"Файл учётных данных Google не найден: {p}")

    sid = GOOGLE_SHEETS_SPREADSHEET_ID
    if not sid:
        raise RuntimeError(
            "Задайте GOOGLE_SHEETS_SPREADSHEET_ID в .env (ID таблицы из URL)."
        )

    gc = gspread.service_account(filename=str(p.resolve()))
    sh = gc.open_by_key(sid)
    name = GOOGLE_SHEETS_WORKSHEET_NAME
    try:
        return sh.worksheet(name)
    except WorksheetNotFound:
        return sh.add_worksheet(title=name, rows=2000, cols=len(HEADERS))


def _ensure_headers(ws: gspread.Worksheet) -> None:
    rows = ws.get_all_values()
    if not rows:
        ws.append_row(HEADERS, value_input_option="USER_ENTERED")


def append_review_report(
    *,
    review_text: str,
    classification: dict[str, Any],
    draft_reply: str,
    analytics_report: str,
    telegram_user_id: int,
    telegram_username: str | None,
) -> None:
    """Добавляет строку с результатами обработки отзыва."""
    ws = _worksheet()
    _ensure_headers(ws)

    max_cell = 45000
    text = review_text.strip()
    if len(text) > max_cell:
        text = text[: max_cell - 3] + "..."

    row = [
        datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        str(telegram_user_id),
        (telegram_username or "").strip(),
        text,
        str(classification.get("sentiment", "")),
        str(classification.get("topic", "")),
        str(classification.get("scenario", "")),
        str(classification.get("confidence", "")),
        str(classification.get("short_summary", "")),
        draft_reply.strip()[:max_cell] if len(draft_reply) > max_cell else draft_reply.strip(),
        analytics_report.strip()[:max_cell]
        if len(analytics_report) > max_cell
        else analytics_report.strip(),
    ]
    ws.append_row(row, value_input_option="USER_ENTERED")
