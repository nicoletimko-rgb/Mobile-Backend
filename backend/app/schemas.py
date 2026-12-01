from datetime import date
from decimal import Decimal
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

Name = str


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
    ingredients: List[Ingredient] = Field(min_length=1, max_length=100)
    instructions: str = ""
    notes: str = ""
    favorite: bool = False
    source_url: str = ""
    archived: bool = False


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
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=6)
    unit: str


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


class BudgetIn(BaseModel):
    period: Literal["week", "month"]
    date: date
    cents: int = Field(gt=0)


class Suggestions(Range):
    today: date
    excluded: List[str] = Field(default_factory=list, max_length=100)
    max_minutes: Optional[int] = Field(default=None, gt=0)
