from datetime import date
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class TelegramIDFilter(BaseModel):
    telegram_id: int
    model_config = ConfigDict(from_attributes=True)


class ParentCreate(BaseModel):
    telegram_id: int
    username: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    phone: Optional[str] = None


class ParentPhoneUpdate(BaseModel):
    telegram_id: int


class ParentPhoneSet(BaseModel):
    phone: str


class ChildCreate(BaseModel):
    parent_id: int
    first_name: str
    last_name: str
    birth_date: Optional[date] = None
    notes: Optional[str] = None


class ChildIDFilter(BaseModel):
    id: int


class EventIDFilter(BaseModel):
    id: int


class EventActiveFilter(BaseModel):
    is_active: bool = True


class RegistrationCreate(BaseModel):
    event_id: int
    parent_id: int
    child_id: Optional[int] = None
    participant_name: Optional[str] = None
    status: str = 'pending'
    comment: Optional[str] = None


class RegistrationIDFilter(BaseModel):
    id: int


class RegistrationStatusUpdate(BaseModel):
    status: str
