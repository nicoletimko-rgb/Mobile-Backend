import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import JSON, Column, Date, ForeignKey, Integer, String, create_engine, event
from sqlalchemy.orm import declarative_base

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
URL = os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'from-scratch.sqlite3'}")
Base = declarative_base()


def make_engine(url):
    engine = create_engine(url)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def configure(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=5000")
    return engine


engine = make_engine(URL)


class Lot(Base):
    __tablename__ = "inventory_lots"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    ingredient = Column(String, nullable=False, index=True)
    unit = Column(String, nullable=False)
    remaining = Column(String, nullable=False)
    location = Column(String, nullable=False)
    purchased = Column(Date, nullable=False)
    expires = Column(Date)
    trip_id = Column(ForeignKey("shopping_trips.id"))


class StockEvent(Base):
    __tablename__ = "inventory_events"
    id = Column(Integer, primary_key=True)
    lot_id = Column(ForeignKey("inventory_lots.id"), nullable=False, index=True)
    amount = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    source = Column(String)
    created = Column(String, nullable=False)


class Recipe(Base):
    __tablename__ = "recipes"
    id = Column(Integer, primary_key=True)
    data = Column(JSON, nullable=False)


class Meal(Base):
    __tablename__ = "planned_meals"
    id = Column(Integer, primary_key=True)
    date = Column(Date, nullable=False, index=True)
    recipe_id = Column(ForeignKey("recipes.id"))
    snapshot = Column(JSON, nullable=False)
    servings = Column(String, nullable=False)
    slot = Column(String, nullable=False)
    status = Column(String, nullable=False)


class Cooking(Base):
    __tablename__ = "cooking_events"
    id = Column(Integer, primary_key=True)
    key = Column(String, nullable=False, unique=True)
    meal_id = Column(ForeignKey("planned_meals.id"), nullable=False)
    data = Column(JSON, nullable=False)


class ShoppingItem(Base):
    __tablename__ = "shopping_items"
    id = Column(Integer, primary_key=True)
    data = Column(JSON, nullable=False)


class Trip(Base):
    __tablename__ = "shopping_trips"
    id = Column(Integer, primary_key=True)
    key = Column(String, nullable=False, unique=True)
    date = Column(Date, nullable=False, index=True)
    total_cents = Column(Integer, nullable=False)
    data = Column(JSON, nullable=False)


class Budget(Base):
    __tablename__ = "budgets"
    id = Column(String, primary_key=True)
    cents = Column(Integer, nullable=False)
