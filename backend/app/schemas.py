from base64 import b64decode
from binascii import Error
from datetime import date
from decimal import Decimal
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

Name = str


def recipe_photo_type(photo):
    if photo.startswith(b"\xff\xd8\xff") and photo.endswith(b"\xff\xd9"):
        return "image/jpeg"
    if photo.startswith(b"\x89PNG\r\n\x1a\n") and photo.endswith(b"IEND\xaeB`\x82"):
        return "image/png"
    raise ValueError("Choose a JPEG or PNG recipe photo.")


class StockIn(BaseModel):
    name: Name = Field(min_length=1, max_length=150)
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=6)
    unit: str
    location: str = Field(default="Pantry", min_length=1, max_length=80)
    purchased: date
    expires: Optional[date] = None


class Adjustment(BaseModel):
    amount: Decimal = Field(max_digits=15, decimal_places=6)
    kind: Literal["use", "discard", "correction"] = "correction"


class Ingredient(BaseModel):
    name: Name = Field(min_length=1, max_length=150)
    amount: Optional[str] = None
    unit: str = ""
    optional: bool = False


class RecipeIn(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    servings: Decimal = Field(gt=0, max_digits=9, decimal_places=3)
    minutes: int = Field(default=0, ge=0)
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    ingredients: List[Ingredient] = Field(max_length=100)
    instructions: str = ""
    notes: str = ""
    favorite: bool = False
    source_url: str = ""
    photo_base64: Optional[str] = Field(default=None, max_length=6_990_508)
    archived: bool = False

    @field_validator("photo_base64")
    @classmethod
    def validate_photo(cls, value):
        if value is None:
            return None
        try:
            photo = b64decode(value, validate=True)
        except Error:
            raise ValueError("Choose a valid recipe photo.") from None
        if len(photo) > 5 * 1024 * 1024:
            raise ValueError("Choose a recipe photo under 5 MB.")
        recipe_photo_type(photo)
        return value


class MealIn(BaseModel):
    date: date
    slot: Literal["Breakfast", "Lunch", "Dinner", "Snack"]
    recipe_id: Optional[int] = None
    title: str = ""
    servings: Decimal = Field(gt=0, max_digits=9, decimal_places=3)


class Range(BaseModel):
    start: date
    end: date


class Generate(Range):
    save: bool = False
    store: str = "Trader Joe's"


class Deduction(BaseModel):
    name: Name = Field(min_length=1, max_length=150)
    amount: Decimal = Field(gt=0, max_digits=24, decimal_places=12)
    unit: str


class CookingIn(BaseModel):
    key: str = Field(min_length=1, max_length=100)
    meal_id: int
    servings: Decimal = Field(gt=0, max_digits=9, decimal_places=3)
    deductions: List[Deduction] = Field(max_length=100)


class ListItemIn(BaseModel):
    name: Name = Field(min_length=1, max_length=150)
    amount: Decimal = Field(gt=0, max_digits=21, decimal_places=12)
    unit: str
    location: str = Field(default="Pantry", max_length=80)
    display_unit: Optional[str] = None


class Checked(BaseModel):
    checked: bool


class Purchase(BaseModel):
    name: Name = Field(min_length=1, max_length=150)
    line_cents: int = Field(ge=0)
    category: str = "Other"
    quantity: Decimal = Field(gt=0, max_digits=9, decimal_places=3)
    package_size: Optional[Decimal] = Field(default=None, gt=0, max_digits=12, decimal_places=6)
    unit: str = ""
    location: str = "Pantry"
    inventory: bool = False
    list_id: Optional[int] = None


class TripIn(BaseModel):
    key: str = Field(min_length=1, max_length=100)
    store: str = Field(min_length=1, max_length=100)
    date: date
    items: List[Purchase] = Field(min_length=1, max_length=200)
    tax_cents: int = Field(default=0, ge=0)
    discount_cents: int = Field(default=0, ge=0)
    total_cents: int = Field(ge=0)


class CheckedPurchase(BaseModel):
    id: int
    expires: Optional[date] = None
    line_cents: Optional[int] = Field(default=None, ge=0)


class CheckedTripIn(BaseModel):
    key: str = Field(min_length=1, max_length=100)
    date: date
    items: List[CheckedPurchase] = Field(min_length=1)
    total_cents: Optional[int] = Field(default=None, ge=0)


class ReceiptPhotoIn(BaseModel):
    receipt_base64: Optional[str] = Field(default=None, max_length=6_990_508)

    @field_validator("receipt_base64")
    @classmethod
    def validate_receipt(cls, value):
        if value is None:
            return None
        try:
            photo = b64decode(value, validate=True)
            recipe_photo_type(photo)
        except ValueError:
            raise ValueError("Choose a valid JPEG or PNG receipt photo.") from None
        if len(photo) > 5 * 1024 * 1024:
            raise ValueError("Choose a receipt photo under 5 MB.")
        return value


class ReceiptTripIn(ReceiptPhotoIn):
    key: str = Field(min_length=1, max_length=100)
    date: date
    total_cents: int = Field(ge=0)


class TripUpdate(ReceiptPhotoIn):
    total_cents: Optional[int] = Field(default=None, ge=0)


class BudgetIn(BaseModel):
    period: Literal["week", "month"]
    date: date
    cents: int = Field(gt=0)
