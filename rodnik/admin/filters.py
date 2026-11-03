"""Фильтры списков с русскими подписями."""

from typing import Any

from sqladmin.filters import BooleanFilter, ForeignKeyFilter, StaticValuesFilter
from sqlalchemy import Select

from rodnik.core.models import Delivery, Registration, Submitter

ALL = ("", "Все")


class YesNoFilter(BooleanFilter):
    async def lookups(self, request, model, run_query) -> list[tuple[str, str]]:
        return [("all", "Все"), ("true", "Да"), ("false", "Нет")]


class ChoiceFilter(StaticValuesFilter):
    async def lookups(self, request, model, run_query) -> list[tuple[str, str]]:
        return [ALL, *self.values]


class RelatedFilter(ForeignKeyFilter):
    async def lookups(self, request, model, run_query) -> list[tuple[str, str]]:
        return [ALL, *(await super().lookups(request, model, run_query))[1:]]


class _FlagFilter:
    """Фильтр с одним вариантом «Да»."""

    has_operator = False
    title = ""
    parameter_name = ""

    async def lookups(self, request, model, run_query) -> list[tuple[str, str]]:
        return [ALL, ("yes", "Да")]

    async def get_filtered_query(self, query: Select, value: Any, model: Any) -> Select:
        return query.where(self.condition()) if value == "yes" else query

    def condition(self):
        raise NotImplementedError


class NotByGuardianFilter(_FlagFilter):
    title = "Подал не родитель"
    parameter_name = "not_guardian"

    def condition(self):
        return Registration.submitted_by != Submitter.GUARDIAN


class UndeliveredFilter(_FlagFilter):
    title = "Не доставлено"
    parameter_name = "undelivered"

    def condition(self):
        return Delivery.sent_at.is_(None)
