from datetime import date
from typing import Optional
from pydantic import BaseModel, Field


class EventIDFilter(BaseModel):
    id: int


class EventActiveFilter(BaseModel):
    is_active: bool


class EventCreate(BaseModel):
    title: str = Field(..., min_length=2)
    description: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    price: int = Field(0, ge=0)
    max_participants: Optional[int] = None
    age_min: Optional[int] = None
    age_max: Optional[int] = None
    is_active: bool = True


class EventToggleActive(BaseModel):
    is_active: bool


class RegistrationIDFilter(BaseModel):
    id: int


class RegistrationStatusUpdate(BaseModel):
    status: str
