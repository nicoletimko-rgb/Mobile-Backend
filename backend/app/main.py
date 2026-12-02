from base64 import b64decode
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import HttpUrl
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import schemas as s
from .db import Budget, Cooking, Lot, Meal, Recipe, ShoppingItem, StockEvent, Trip, engine
from .services.quantities import canonical, demand, normalize, stock_totals, unit_info

app = FastAPI(title="From Scratch", version="0.1.0", openapi_url="/api/v1/openapi.json")
API = "/api/v1"


@app.exception_handler(HTTPException)
async def http_error(request: Request, error: HTTPException):
    return JSONResponse(status_code=error.status_code,
                        content={"code": f"http_{error.status_code}", "message": error.detail})


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    fields = [{"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
              for item in error.errors()]
    return JSONResponse(status_code=422, content={"code": "invalid_input",
                        "message": fields[0]["message"], "fields": fields})


@app.exception_handler(ValueError)
async def value_error(request: Request, error: ValueError):
    return JSONResponse(status_code=422, content={"code": "invalid_value", "message": str(error)})


def session():
    with Session(engine) as db:
        yield db


def writer(db=Depends(session)):
    # SQLite takes the write lock before any idempotency or stock reads.
    db.execute(text("BEGIN IMMEDIATE"))
    return db


def find(db, model, identifier):
    item = db.get(model, identifier)
    if item is None:
        raise HTTPException(404, "Record not found.")
    return item


def serialize(row):
    return {column.name: getattr(row, column.name) for column in row.__table__.columns}


def record(row):
    return {"id": row.id, **row.data}


def stock_change(db, lot, amount, kind, source=None):
    balance = Decimal(lot.remaining) + amount
    if balance < 0:
        raise HTTPException(409, f"Only {lot.remaining} {lot.unit} of {lot.name} is available.")
    lot.remaining = str(balance)
    db.add(StockEvent(lot_id=lot.id, amount=str(amount), kind=kind, source=source,
                      created=datetime.now(timezone.utc).isoformat()))


def add_lot(db, name, amount, unit, location, purchased, expires=None, trip_id=None, preferred_unit=None):
    if expires and expires < purchased:
        raise ValueError("Expiration precedes the purchase date.")
    dimension, amount = canonical(amount, unit, allow_custom=True)
    if amount <= 0:
        raise ValueError("Quantity is too small.")
    ingredient = normalize(name)
    unit = preferred_unit or dimension
    existing_units = db.scalars(select(Lot.unit).where(Lot.ingredient == ingredient).order_by(Lot.id))
    for existing_unit in existing_units:
        if unit_info(existing_unit, allow_custom=True)[0] == dimension:
            unit = existing_unit
            break
    _, factor = unit_info(unit, allow_custom=True)
    lot = Lot(name=name.strip(), ingredient=ingredient, unit=unit, remaining="0",
              location=location, purchased=purchased, expires=expires, trip_id=trip_id)
    db.add(lot)
    db.flush()
    stock_change(db, lot, amount / factor, "purchase" if trip_id else "correction")
    return lot


@app.get(API + "/health")
def health(db=Depends(session)):
    db.execute(select(Budget.id).limit(1))
    return {"status": "ok"}


@app.get(API + "/inventory")
def inventory(q: str = "", include_empty: bool = False, db=Depends(session)):
    lots = db.scalars(select(Lot).order_by(Lot.location, Lot.name, Lot.id))
    search = normalize(q) if q.strip() else ""
    return [serialize(lot) for lot in lots if (include_empty or Decimal(lot.remaining) > 0)
            and (search in lot.ingredient or search in lot.name.casefold())]


@app.post(API + "/inventory", status_code=201)
def create_stock(body: s.StockIn, db=Depends(writer)):
    lot = add_lot(db, **body.model_dump())
    result = serialize(lot)
    db.commit()
    return result


@app.post(API + "/inventory/{identifier}/adjustments")
def adjust_stock(identifier: int, body: s.Adjustment, db=Depends(writer)):
    if body.kind != "correction" and body.amount >= 0:
        raise ValueError("Use and discard adjustments must remove stock.")
    lot = find(db, Lot, identifier)
    stock_change(db, lot, body.amount, body.kind)
    result = serialize(lot)
    db.commit()
    return result


@app.get(API + "/recipes")
def recipes(q: str = "", db=Depends(session)):
    rows = [recipe_record(row) for row in db.scalars(select(Recipe))
            if not row.data["archived"] and q.casefold() in row.data["title"].casefold()]
    return sorted(rows, key=lambda row: row["title"].casefold())


def recipe_record(row):
    photo = row.data.get("photo_base64")
    return {"id": row.id, **{key: value for key, value in row.data.items() if key != "photo_base64"},
            "has_photo": bool(photo)}


def recipe_data(body, existing=None):
    if not body.title.strip():
        raise ValueError("Enter a recipe title.")
    previous = existing or {}
    data = body.model_dump(mode="json")
    data["source_url"] = body.source_url.strip()
    if data["source_url"] and data["source_url"] != previous.get("source_url"):
        try:
            if not data["source_url"].lower().startswith(("https://", "http://")):
                raise ValueError
            HttpUrl(data["source_url"])
        except ValueError:
            raise ValueError("Enter a recipe link starting with http:// or https://.") from None
    if "photo_base64" not in body.model_fields_set:
        data["photo_base64"] = previous.get("photo_base64")
    if not body.ingredients and not (data["source_url"] or data["photo_base64"]):
        raise ValueError("Add an ingredient, a recipe link, or a photo.")
    for item in body.ingredients:
        normalize(item.name)
    return data


@app.post(API + "/recipes", status_code=201)
def create_recipe(body: s.RecipeIn, db=Depends(writer)):
    row = Recipe(data=recipe_data(body))
    db.add(row)
    db.flush()
    result = recipe_record(row)
    db.commit()
    return result


@app.get(API + "/recipes/{identifier}")
def get_recipe(identifier: int, db=Depends(session)):
    return recipe_record(find(db, Recipe, identifier))


@app.get(API + "/recipes/{identifier}/photo")
def get_recipe_photo(identifier: int, db=Depends(session)):
    photo = find(db, Recipe, identifier).data.get("photo_base64")
    if not photo:
        raise HTTPException(404, "Recipe photo not found.")
    image = b64decode(photo)
    return Response(image, media_type=s.recipe_photo_type(image), headers={"Cache-Control": "no-store"})


@app.put(API + "/recipes/{identifier}")
def edit_recipe(identifier: int, body: s.RecipeIn, db=Depends(writer)):
    row = find(db, Recipe, identifier)
    row.data = recipe_data(body, row.data)
    result = recipe_record(row)
    db.commit()
    return result


def week_start(day):
    return day - timedelta(days=day.weekday())


def meals_between(db, start, end):
    if start > end or (end - start).days > 366:
        raise ValueError("Choose a date range of up to 367 days.")
    return list(db.scalars(select(Meal).where(Meal.date.between(start, end)).order_by(Meal.date, Meal.id)))


@app.get(API + "/meal-plans")
def meals(week: date, sunday_first: bool = False, db=Depends(session)):
    start = week - timedelta(days=(week.weekday() + 1) % 7) if sunday_first else week_start(week)
    return [serialize(meal) for meal in meals_between(db, start, start + timedelta(days=6))]


@app.post(API + "/planned-meals", status_code=201)
def create_meal(body: s.MealIn, db=Depends(writer)):
    if body.recipe_id is None:
        if not body.title.strip():
            raise ValueError("Enter a meal title or choose a recipe.")
        snapshot = {"title": body.title.strip(), "ingredients": [], "servings": str(body.servings)}
    else:
        snapshot = {key: value for key, value in find(db, Recipe, body.recipe_id).data.items()
                    if key != "photo_base64"}
        if snapshot["archived"]:
            raise HTTPException(409, "That recipe is archived.")
    row = Meal(date=body.date, recipe_id=body.recipe_id, snapshot=snapshot,
               servings=str(body.servings), slot=body.slot, status="planned")
    db.add(row)
    db.flush()
    result = serialize(row)
    db.commit()
    return result


@app.post(API + "/meal-plans/duplicate", status_code=201)
def duplicate_week(body: s.Range, db=Depends(writer)):
    source, target = week_start(body.start), week_start(body.end)
    if source == target:
        raise ValueError("Choose a different target week.")
    if meals_between(db, target, target + timedelta(days=6)):
        raise HTTPException(409, "The target week already has meals.")
    meals = meals_between(db, source, source + timedelta(days=6))
    db.add_all(Meal(date=target + (meal.date - source), recipe_id=meal.recipe_id,
                    snapshot=meal.snapshot, servings=meal.servings, slot=meal.slot,
                    status="planned") for meal in meals)
    db.commit()
    return {"count": len(meals), "week": target}


@app.delete(API + "/planned-meals/{identifier}")
def remove_meal(identifier: int, db=Depends(writer)):
    row = find(db, Meal, identifier)
    if db.scalar(select(Cooking.id).where(Cooking.meal_id == row.id).limit(1)):
        raise HTTPException(409, "This meal has cooking history and must be kept.")
    db.delete(row)
    db.commit()
    return {"removed": identifier}


@app.get(API + "/planned-meals/{identifier}/deductions")
def preview_cooking(identifier: int, servings: Decimal = Query(gt=0, le=999999), db=Depends(session)):
    meal = find(db, Meal, identifier)
    rows, unresolved = demand([(meal.snapshot, servings)])
    return {"items": [{"name": row["name"], "unit": row["unit"], "amount": str(row["required"])}
                      for row in rows.values()], "unresolved": unresolved}


def replay(db, model, body):
    row = db.scalar(select(model).where(model.key == body.key))
    if row and row.data["request"] != body.model_dump(mode="json"):
        raise HTTPException(409, "This submission key was already used with different details.")
    return row


@app.post(API + "/cooking-events", status_code=201)
def cook(body: s.CookingIn, db=Depends(writer)):
    existing = replay(db, Cooking, body)
    if existing:
        return record(existing)
    meal = find(db, Meal, body.meal_id)
    if meal.status != "planned":
        raise HTTPException(409, "This meal has already been cooked.")
    row = Cooking(key=body.key, meal_id=meal.id, data={})
    db.add(row)
    db.flush()
    deductions = []
    for item in body.deductions:
        unit, to_use = canonical(item.amount, item.unit)
        lots = db.scalars(select(Lot).where(Lot.ingredient == normalize(item.name))
                         .order_by(Lot.expires.is_(None), Lot.expires, Lot.purchased, Lot.id))
        for lot in lots:
            lot_unit, available = canonical(lot.remaining, lot.unit, allow_custom=True)
            if lot_unit != unit:
                continue
            used = min(available, to_use)
            if used:
                _, factor = unit_info(lot.unit, allow_custom=True)
                lot_amount = Decimal(lot.remaining) if used == available else used / factor
                stock_change(db, lot, -lot_amount, "use", f"cooking:{row.id}")
                deductions.append({"lot_id": lot.id, "amount": str(lot_amount)})
                to_use -= used
            if not to_use:
                break
        if to_use:
            raise HTTPException(409, f"Insufficient {item.name} stock. Adjust the confirmed amounts.")
    meal.status = "cooked"
    row.data = {"request": body.model_dump(mode="json"), "deductions": deductions,
                "cooked_at": datetime.now(timezone.utc).isoformat(), "reversed": False}
    result = record(row)
    db.commit()
    return result


@app.post(API + "/cooking-events/{identifier}/reverse")
def reverse(identifier: int, db=Depends(writer)):
    row = find(db, Cooking, identifier)
    if not row.data["reversed"]:
        for item in row.data["deductions"]:
            stock_change(db, find(db, Lot, item["lot_id"]), Decimal(item["amount"]),
                         "undo_use", f"cooking:{row.id}")
        find(db, Meal, row.meal_id).status = "planned"
        row.data = {**row.data, "reversed": True}
    result = record(row)
    db.commit()
    return result


@app.get(API + "/cooking-events")
def cooking_events(meal_id: int, db=Depends(session)):
    return [record(row) for row in db.scalars(select(Cooking).where(Cooking.meal_id == meal_id)
                                             .order_by(Cooking.id.desc()))]


def confirmed_purchases(db, store=None):
    for trip in db.scalars(select(Trip).order_by(Trip.date.desc(), Trip.id.desc())):
        if store is None or trip.data["request"]["store"].casefold() == store.strip().casefold():
            yield from trip.data["request"]["items"]


def prices(db, store):
    latest = {}
    for item in confirmed_purchases(db, store):
        if item["inventory"] and item["package_size"]:
            unit, size = canonical(item["package_size"], item["unit"], allow_custom=True)
            price = Decimal(item["line_cents"]) / Decimal(item["quantity"])
            latest.setdefault((normalize(item["name"]), unit), (size, price))
    return latest


@app.get(API + "/shopping-list")
def shopping_list(db=Depends(session)):
    return [shopping_item_display(record(row)) for row in db.scalars(select(ShoppingItem).order_by(ShoppingItem.id))
            if Decimal(row.data["remaining"]) > 0]


def shopping_item_display(data):
    unit = data.get("display_unit")
    if not unit or unit == data["unit"]:
        return data
    _, factor = unit_info(unit, allow_custom=True)
    return {**data, **{f"display_{field}": str(Decimal(data[field]) / factor)
                      for field in ("remaining", "required", "owned") if field in data}}


@app.post(API + "/shopping-lists/generate")
def generate(body: s.Generate, db=Depends(writer)):
    planned = [meal for meal in meals_between(db, body.start, body.end) if meal.status == "planned"]
    rows, unresolved = demand([(meal.snapshot, meal.servings) for meal in planned], allow_custom=True)
    totals = stock_totals(db.scalars(select(Lot)))
    history = prices(db, body.store)
    items = []
    already_stocked = []
    for key, row in rows.items():
        recipe_unit = row.pop("recipe_unit")
        display = {"display_unit": recipe_unit} if recipe_unit != row["unit"] else {}
        owned = min(row["required"], totals[key])
        missing = row["required"] - owned
        if not missing:
            if row["required"] > 0:
                already_stocked.append(shopping_item_display({
                    "name": row["name"], "unit": row["unit"], "required": str(row["required"]),
                    "owned": str(totals[key]), **display,
                }))
            continue
        count = estimate = None
        if key in history:
            size, price = history[key]
            count = int((missing / size).to_integral_value(rounding=ROUND_CEILING))
            estimate = int((count * price).to_integral_value(rounding=ROUND_HALF_UP))
        items.append({**row, **display, "required": str(row["required"]), "owned": str(owned),
                      "remaining": str(missing), "packages": count, "estimated_cents": estimate,
                      "checked": False, "source": "plan"})
    if body.save:
        for row in db.scalars(select(ShoppingItem)):
            if row.data["source"] == "plan" and Decimal(row.data["remaining"]) > 0:
                row.data = {**row.data, "remaining": "0", "checked": False}
        db.add_all(ShoppingItem(data=item) for item in items)
        db.commit()
    return {"items": [shopping_item_display(item) for item in items], "unresolved": unresolved,
            "already_stocked": already_stocked,
            "planned_count": len(planned),
            "meals_without_ingredients": list(dict.fromkeys(meal.snapshot["title"] for meal in planned
                                                           if not meal.snapshot["ingredients"])),
            "known_cents": sum(item["estimated_cents"] or 0 for item in items),
            "unknown_count": sum(item["estimated_cents"] is None for item in items)}


@app.post(API + "/shopping-list", status_code=201)
def add_item(body: s.ListItemIn, db=Depends(writer)):
    normalize(body.name)
    unit, amount = canonical(body.amount, body.unit, allow_custom=True)
    display_unit = (body.display_unit or body.unit).strip() or unit
    if unit_info(display_unit, allow_custom=True)[0] != unit:
        raise ValueError("The display unit must match the ingredient quantity.")
    row = ShoppingItem(data={"name": body.name.strip(), "unit": unit, "remaining": str(amount),
                             **({"display_unit": display_unit} if display_unit != unit else {}),
                             "location": body.location.strip() or "Pantry",
                             "checked": False, "source": "manual", "estimated_cents": None})
    db.add(row)
    db.flush()
    result = shopping_item_display(record(row))
    db.commit()
    return result


@app.patch(API + "/shopping-list-items/{identifier}")
def check_item(identifier: int, body: s.Checked, db=Depends(writer)):
    row = find(db, ShoppingItem, identifier)
    row.data = {**row.data, "checked": body.checked}
    result = record(row)
    db.commit()
    return result


@app.post(API + "/shopping-trips", status_code=201)
def checkout(body: s.TripIn, db=Depends(writer)):
    existing = replay(db, Trip, body)
    if existing:
        return record(existing)
    subtotal = sum(item.line_cents for item in body.items)
    if subtotal + body.tax_cents - body.discount_cents != body.total_cents:
        raise ValueError("Line totals plus tax minus discounts must equal the confirmed total.")
    row = Trip(key=body.key, date=body.date, total_cents=body.total_cents,
               data={"request": body.model_dump(mode="json"), "subtotal_cents": subtotal})
    db.add(row)
    db.flush()
    for item in body.items:
        if (item.inventory or item.list_id) and item.package_size is None:
            raise ValueError(f"Confirm the package size for {item.name}.")
        if item.inventory:
            add_lot(db, item.name, item.quantity * item.package_size, item.unit,
                    item.location, body.date, trip_id=row.id)
        if item.list_id:
            matched = find(db, ShoppingItem, item.list_id)
            unit, quantity = canonical(item.quantity * item.package_size, item.unit, allow_custom=True)
            data = matched.data
            if unit != data["unit"] or normalize(item.name) != normalize(data["name"]):
                raise ValueError("Purchase must match the shopping item and unit.")
            balance = max(Decimal(0), Decimal(data["remaining"]) - quantity)
            matched.data = {**data, "remaining": str(balance), "checked": False,
                            "estimated_cents": None, "packages": None}
    result = record(row)
    db.commit()
    return result


@app.post(API + "/shopping-trips/checked", status_code=201)
def checkout_checked(body: s.CheckedTripIn, db=Depends(writer)):
    submission = body.model_dump(mode="json")
    if body.total_cents is None:
        del submission["total_cents"]
    existing = db.scalar(select(Trip).where(Trip.key == body.key))
    if existing:
        if existing.data.get("checked_submission") != submission:
            raise HTTPException(409, "This submission key was already used with different details.")
        return trip_record(existing)

    if len({item.id for item in body.items}) != len(body.items):
        raise ValueError("Each checked item can be purchased once per trip.")
    subtotal = sum(item.line_cents or 0 for item in body.items)
    total = body.total_cents if body.total_cents is not None else subtotal
    request = {"date": body.date.isoformat(), "total_cents": total, "store": "Grocery trip",
               "items": [], "tax_cents": 0, "discount_cents": 0}
    trip = Trip(key=body.key, date=body.date, total_cents=total,
                data={"request": request, "subtotal_cents": subtotal, "checked_submission": submission})
    db.add(trip)
    db.flush()
    priced_items = []
    for item in body.items:
        row = find(db, ShoppingItem, item.id)
        data = row.data
        amount = Decimal(data["remaining"])
        if not data["checked"] or amount <= 0:
            raise HTTPException(409, "The shopping list changed. Refresh it before finishing your trip.")
        location = data.get("location", "Pantry")
        add_lot(db, data["name"], amount, data["unit"], location, body.date,
                expires=item.expires, trip_id=trip.id, preferred_unit=data.get("display_unit"))
        if item.line_cents is not None:
            priced_items.append({
                "name": data["name"], "unit": data["unit"], "quantity": "1",
                "package_size": str(amount), "line_cents": item.line_cents,
                "category": "Other", "inventory": True, "list_id": row.id, "location": location,
            })
        row.data = {**data, "remaining": "0", "checked": False, "estimated_cents": None, "packages": None}
    trip.data = {**trip.data, "request": {**request, "items": priced_items}}
    result = trip_record(trip)
    db.commit()
    return result


def trip_record(row):
    return {"id": row.id, "subtotal_cents": row.data["subtotal_cents"],
            "request": {**row.data["request"], "total_cents": row.total_cents},
            **({"has_receipt": True} if row.data.get("receipt_base64") else {})}


@app.post(API + "/shopping-trips/receipts", status_code=201)
def create_receipt_trip(body: s.ReceiptTripIn, db=Depends(writer)):
    request = {"date": body.date.isoformat(), "total_cents": body.total_cents,
               "store": "Receipt", "items": [], "tax_cents": 0, "discount_cents": 0}
    row = db.scalar(select(Trip).where(Trip.key == body.key))
    if row:
        original_photo = None if row.data.get("receipt_added_later") else row.data.get("receipt_base64")
        if row.data["request"] != request or original_photo != body.receipt_base64:
            raise HTTPException(409, "This submission key was already used with different details.")
        return trip_record(row)
    row = Trip(key=body.key, date=body.date, total_cents=body.total_cents,
               data={"request": request, "subtotal_cents": body.total_cents,
                     "receipt_base64": body.receipt_base64})
    db.add(row)
    db.flush()
    result = trip_record(row)
    db.commit()
    return result


@app.patch(API + "/shopping-trips/{identifier}")
def update_trip(identifier: int, body: s.TripUpdate, db=Depends(writer)):
    trip = find(db, Trip, identifier)
    if body.receipt_base64 is not None:
        existing = trip.data.get("receipt_base64")
        if existing and existing != body.receipt_base64:
            raise HTTPException(409, "This trip already has a receipt photo.")
        if not existing:
            trip.data = {**trip.data, "receipt_base64": body.receipt_base64, "receipt_added_later": True}
    if body.total_cents is not None:
        trip.total_cents = body.total_cents
    result = trip_record(trip)
    db.commit()
    return result


@app.get(API + "/shopping-trips/{identifier}/receipt")
def trip_receipt(identifier: int, db=Depends(session)):
    receipt = find(db, Trip, identifier).data.get("receipt_base64")
    if not receipt:
        raise HTTPException(404, "Receipt photo not found.")
    photo = b64decode(receipt)
    return Response(photo, media_type=s.recipe_photo_type(photo))


@app.get(API + "/shopping-trips")
def trips(start: date = None, end: date = None, limit: int = Query(50, ge=1, le=100),
          offset: int = Query(0, ge=0), db=Depends(session)):
    query = select(Trip)
    if start:
        query = query.where(Trip.date >= start)
    if end:
        query = query.where(Trip.date <= end)
    return [trip_record(row) for row in db.scalars(query.order_by(Trip.date.desc(), Trip.id.desc())
                                             .offset(offset).limit(limit))]


def budget_key(period, day):
    start = week_start(day) if period == "week" else day.replace(day=1)
    return f"{period}:{start}"


@app.post(API + "/budgets")
def set_budget(body: s.BudgetIn, db=Depends(writer)):
    row = db.merge(Budget(id=budget_key(body.period, body.date), cents=body.cents))
    result = serialize(row)
    db.commit()
    return result


@app.get(API + "/analytics/spending")
def spending(start: date, end: date, db=Depends(session)):
    if end < start:
        raise ValueError("End date must follow start date.")
    rows = list(db.scalars(select(Trip).where(Trip.date.between(start, end)).order_by(Trip.date)))
    stores, categories, daily = {}, {}, {}
    total = 0
    for row in rows:
        body = row.data["request"]
        total += row.total_cents
        stores[body["store"]] = stores.get(body["store"], 0) + row.total_cents
        day = row.date.isoformat()
        daily[day] = daily.get(day, 0) + row.total_cents
        item_total = 0
        for item in body["items"]:
            category = item["category"]
            categories[category] = categories.get(category, 0) + item["line_cents"]
            item_total += item["line_cents"]
        adjustment = body["tax_cents"] - body["discount_cents"]
        if adjustment:
            label = "Tax and discounts"
            categories[label] = categories.get(label, 0) + adjustment
        unallocated = row.total_cents - item_total - adjustment
        if unallocated:
            label = "Unallocated trip spending"
            categories[label] = categories.get(label, 0) + unallocated
    budget = None
    if start == week_start(start) and end == start + timedelta(days=6):
        budget = db.get(Budget, budget_key("week", start))
    elif start.day == 1 and end == (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1):
        budget = db.get(Budget, budget_key("month", start))
    return {"total_cents": total, "budget_cents": budget.cents if budget else None,
            "remaining_cents": budget.cents - total if budget else None, "trip_count": len(rows),
            "daily": daily, "stores": stores, "categories": categories}


@app.get(API + "/dashboard")
def dashboard(today: date, db=Depends(session)):
    start = week_start(today)
    return {"spending": spending(start, start + timedelta(days=6), db),
            "meals": [serialize(row) for row in meals_between(db, today, today)],
            "shopping_count": len(shopping_list(db)),
            "use_soon": [serialize(row) for row in db.scalars(select(Lot)
                         .where(Lot.expires <= today + timedelta(days=3)).order_by(Lot.expires))
                         if Decimal(row.remaining) > 0]}


@app.get(API + "/analytics/price-history")
def price_history(name: str, db=Depends(session)):
    ingredient = normalize(name)
    histories = {}
    for trip in db.scalars(select(Trip).order_by(Trip.date.desc(), Trip.id.desc())):
        data = trip.data["request"]
        for item in data["items"]:
            if normalize(item["name"]) != ingredient or not item["package_size"] or not item["inventory"]:
                continue
            unit, size = canonical(item["package_size"], item["unit"], allow_custom=True)
            key = (data["store"], unit, size)
            observations = histories.setdefault(key, [])
            if len(observations) < 30:
                price = Decimal(item["line_cents"]) / Decimal(item["quantity"])
                observations.append({"date": trip.date, "cents_per_package": float(price)})
    return [{"store": store, "unit": unit, "package_size": str(size), "prices": rows,
             "latest_cents": rows[0]["cents_per_package"],
             "average_cents": sum(row["cents_per_package"] for row in rows) / len(rows),
             "minimum_cents": min(row["cents_per_package"] for row in rows)}
            for (store, unit, size), rows in histories.items()]
