import re
from datetime import datetime
from pydantic import (BaseModel, EmailStr, Field, field_validator,
                      model_validator, ConfigDict)


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str
    price: float
    unit: str
    is_available: bool


class ProductUpdate(BaseModel):
    # "unit" is intentionally absent: it can't be changed from the admin page/API
    price: float = Field(ge=0, le=100000)
    is_available: bool


class OrderItem(BaseModel):
    product_id: int
    quantity: float = Field(gt=0, le=100)


class InquiryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    phone: str
    email: EmailStr | None = None
    items: list[OrderItem] = Field(default_factory=list, max_length=20)
    message: str | None = Field(default=None, max_length=1000)

    @field_validator("name", "message", mode="before")
    @classmethod
    def strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("email", "message", mode="before")
    @classmethod
    def empty_to_none(cls, v):
        return None if v in ("", None) else v

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, v: str):
        digits = re.sub(r"[\s\-+()]", "", v)
        if not digits.isdigit() or not 10 <= len(digits) <= 13:
            raise ValueError("Enter a valid phone number")
        return v.strip()

    @model_validator(mode="after")
    def need_items_or_message(self):
        if not self.items and not self.message:
            raise ValueError("Choose at least one product or write a message")
        ids = [i.product_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Each product can only appear once")
        return self


class InquiryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    phone: str
    email: str | None
    product: str
    items: list[dict] | None
    total: float
    message: str | None
    handled: bool
    created_at: datetime