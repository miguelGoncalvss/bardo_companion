"""Dates the way people say them: "Hoje", "Ontem", "12 de março"."""

from __future__ import annotations

from datetime import date, timedelta

from localization.i18n import TranslationManager


def day_label(i18n: TranslationManager, day: date) -> str:
    today = date.today()
    if day == today:
        return i18n.t("chat.day.today")
    if day == today - timedelta(days=1):
        return i18n.t("chat.day.yesterday")
    key = "chat.day.date" if day.year == today.year else "chat.day.date_year"
    return i18n.t(key, day=day.day, month=i18n.t(f"chat.month.{day.month}"), year=day.year)
