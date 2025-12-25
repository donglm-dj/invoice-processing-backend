# app/schemas/base.py
from pydantic import BaseModel


class BaseSchema(BaseModel):
    class Config:
        from_attributes = True  # Cho phép load từ ORM object
