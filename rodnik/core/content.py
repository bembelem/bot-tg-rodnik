"""Единые тексты справки, которые администратор может менять в админке."""

from rodnik.core import texts

CONTENT_DEFAULTS = {
    "about": ("О лагере", texts.ABOUT),
    "shifts": ("Смены и даты", texts.SHIFTS),
    "prices": ("Стоимость", texts.PRICES),
    "included": ("Что входит в стоимость", texts.INCLUDED),
    "how_to_join": ("Как записаться", texts.HOW_TO_JOIN),
    "contacts": ("Контакты", texts.CONTACTS),
}
