"""
Telegram-бот: принимает текст отзыва, обрабатывает через OpenAI, пишет строку в Google Sheets.

Запуск из корня проекта:
  python telegram_bot.py

Переменные окружения — см. .env.example
"""

from __future__ import annotations

import asyncio
import logging
import sys

from openai import APIError
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from review_assistant.assistant import (
    analytics_report_for_sheet,
    load_rows,
    run_pipeline,
)
from review_assistant.client import get_client
from review_assistant.config import (
    TELEGRAM_ALLOWED_USER_IDS,
    TELEGRAM_BOT_TOKEN,
)
from review_assistant.sheets_report import append_review_report

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def _allowed(user_id: int) -> bool:
    if not TELEGRAM_ALLOWED_USER_IDS:
        return True
    return user_id in TELEGRAM_ALLOWED_USER_IDS


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user and not _allowed(update.effective_user.id):
        await update.message.reply_text("Доступ запрещён.")
        return
    await update.message.reply_text(
        "Пришлите текст отзыва одним или несколькими сообщениями. "
        "После обработки черновик и отчёт будут сохранены в Google Таблицу."
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await cmd_start(update, context)


def _process_review_sync(text: str, user_id: int, username: str | None) -> tuple[str, str]:
    """Классификация, черновик, отчёт и запись в Sheets. Выполняется в thread pool."""
    client = get_client()
    rows = load_rows()
    out = run_pipeline(client, text, rows)
    classification = out["classification"]
    draft = out["draft_reply"]
    report = analytics_report_for_sheet(client, text, classification, draft)
    append_review_report(
        review_text=text,
        classification=classification,
        draft_reply=draft,
        analytics_report=report,
        telegram_user_id=user_id,
        telegram_username=username,
    )
    return draft, report


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    uid = update.effective_user.id
    if not _allowed(uid):
        await update.message.reply_text("Доступ запрещён.")
        return
    text = (update.message.text or "").strip()
    if not text:
        return

    await update.message.chat.send_action(action="typing")
    try:
        draft, report = await asyncio.to_thread(
            _process_review_sync,
            text,
            uid,
            update.effective_user.username,
        )
    except APIError as e:
        logger.exception("OpenAI API error")
        await update.message.reply_text(f"Ошибка OpenAI API: {e}")
        return
    except RuntimeError as e:
        logger.exception("Runtime error")
        await update.message.reply_text(str(e))
        return
    except Exception as e:  # noqa: BLE001 — показываем пользователю кратко
        logger.exception("Unexpected error")
        await update.message.reply_text(f"Ошибка: {e}")
        return

    preview = draft[:3500] + ("…" if len(draft) > 3500 else "")
    await update.message.reply_text(
        "Обработано. Строка добавлена в Google Таблицу.\n\n"
        f"--- Черновик ответа ---\n{preview}",
    )


def main() -> None:
    if not TELEGRAM_BOT_TOKEN:
        print("Задайте TELEGRAM_BOT_TOKEN в .env (токен от @BotFather).", file=sys.stderr)
        sys.exit(1)

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, on_text)
    )

    if not TELEGRAM_ALLOWED_USER_IDS:
        logger.warning(
            "TELEGRAM_ALLOWED_USER_IDS не задан — бот принимает сообщения от любых пользователей "
            "(только личные чаты)."
        )

    logger.info("Запуск long polling…")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
