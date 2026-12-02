from base64 import b64decode
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app import db, main
from app.services.quantities import canonical, parse_amount


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = db.make_engine(f"sqlite:///{tmp_path / 'test.sqlite3'}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(main, "engine", engine)
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(main.app) as test_client:
        yield test_client
    engine.dispose()


def post(client, path, data, status=201):
    response = client.post("/api/v1" + path, json=data)
    assert response.status_code == status, response.text
    return response.json()


def get(client, path):
    response = client.get("/api/v1" + path)
    assert response.status_code == 200, response.text
    return response.json()


def test_quantities():
    assert parse_amount("1 1/2") == Decimal("1.5")
    assert parse_amount("1/0") is None
    assert parse_amount("3–4") is None
    assert canonical("1", "oz") == ("g", Decimal("28.349523125"))
    assert canonical("1", "fl oz") == ("mL", Decimal("29.5735295625"))


def test_recipe_sources(client):
    draft = {"title": "Pancakes", "servings": "2", "ingredients": []}
    link = "https://example.com/pancakes"
    post(client, "/recipes", draft, 422)
    post(client, "/recipes", {**draft, "source_url": "file:///pancakes"}, 422)
    linked = post(client, "/recipes", {**draft, "source_url": link})
    assert linked["source_url"] == link

    photo = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a2ZkAAAAASUVORK5CYII="
    post(client, "/recipes", {**draft, "photo_base64": "AAAA"}, 422)
    attached = post(client, "/recipes", {**draft, "photo_base64": photo})
    path = f"/api/v1/recipes/{attached['id']}"
    assert attached["has_photo"]
    assert "photo_base64" not in get(client, "/recipes")[0]
    assert client.put(path, json={**attached, "favorite": True}).json()["has_photo"]
    response = client.get(path + "/photo")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == b64decode(photo)

    removed = client.put(path, json={**attached, "source_url": link, "photo_base64": None})
    assert removed.status_code == 200
    assert not removed.json()["has_photo"]
    assert client.get(path + "/photo").status_code == 404


def test_build_groceries_with_custom_units_and_title_only_meals(client):
    recipe = post(client, "/recipes", {"title": "Buffalo chicken dip", "servings": "2", "ingredients": [
        {"name": "Cream cheese", "amount": "2", "unit": "block"},
        {"name": "Hot sauce", "amount": "to taste", "unit": ""},
    ]})
    day = "2026-12-02"
    post(client, "/planned-meals", {"date": day, "slot": "Snack", "servings": "2", "recipe_id": recipe["id"]})
    post(client, "/planned-meals", {"date": day, "slot": "Dinner", "servings": "2", "title": "Takeout"})
    post(client, "/inventory", {"name": "Cream cheese", "amount": "1", "unit": "block", "purchased": day})
    result = post(client, "/shopping-lists/generate", {"start": "2026-11-29", "end": "2026-12-05", "save": True}, 200)
    assert result["planned_count"] == 2
    assert result["meals_without_ingredients"] == ["Takeout"]
    assert result["items"][0]["unit"] == "block"
    assert result["items"][0]["remaining"] == "1"
    assert result["unresolved"][0]["name"] == "Hot sauce"
    post(client, "/inventory", {"name": "Cream cheese", "amount": "2", "unit": "block", "purchased": day})
    result = post(client, "/shopping-lists/generate", {"start": "2026-11-29", "end": "2026-12-05", "save": True}, 200)
    assert result["items"] == []
    stocked = result["already_stocked"][0]
    assert stocked == {"name": "Cream cheese", "unit": "block", "required": "2", "owned": "3"}
    assert get(client, "/shopping-list") == []
    added = post(client, "/shopping-list", {"name": stocked["name"], "unit": stocked["unit"], "amount": stocked["required"]})
    assert added["remaining"] == "2"


def test_weekly_groceries_display_recipe_units(client):
    day = "2026-12-02"
    recipe = post(client, "/recipes", {"title": "Burgers", "servings": "2", "ingredients": [
        {"name": "Ground beef", "amount": "1", "unit": "lbs"},
    ]})
    post(client, "/planned-meals", {"date": day, "slot": "Dinner", "servings": "2", "recipe_id": recipe["id"]})
    week = {"start": "2026-11-29", "end": "2026-12-05", "save": True}
    post(client, "/inventory", {"name": "Ground beef", "amount": "8", "unit": "oz", "purchased": day})
    row = post(client, "/shopping-lists/generate", week, 200)["items"][0]
    assert row["unit"] == "g"
    assert row["display_unit"] == "lbs"
    assert Decimal(row["display_remaining"]) == Decimal("0.5")
    assert get(client, "/shopping-list")[0]["display_remaining"] == row["display_remaining"]

    post(client, "/inventory", {"name": "Ground beef", "amount": "1", "unit": "lb", "purchased": day})
    covered = post(client, "/shopping-lists/generate", week, 200)["already_stocked"][0]
    assert Decimal(covered["display_required"]) == 1
    assert Decimal(covered["display_owned"]) == Decimal("1.5")
    added = post(client, "/shopping-list", {"name": covered["name"], "unit": covered["unit"],
                 "amount": covered["required"], "display_unit": covered["display_unit"]})
    assert added["display_unit"] == "lbs"
    assert Decimal(added["display_remaining"]) == 1


def test_checked_shopping_trip_moves_items_to_inventory(client):
    milk, eggs, apples = [
        post(client, "/shopping-list", {"name": name, "amount": "2", "unit": unit, "location": location})
        for name, unit, location in [("Milk", "cup", "Fridge"), ("Eggs", "carton", ""), ("Apples", "", "Counter")]
    ]
    for item in (milk, eggs):
        response = client.patch(f"/api/v1/shopping-list-items/{item['id']}", json={"checked": True})
        assert response.status_code == 200
    draft = {"key": "checked", "date": "2026-12-01",
             "items": [{"id": milk["id"], "expires": "2026-12-05"}, {"id": eggs["id"], "line_cents": 325}]}
    post(client, "/shopping-trips/checked", {**draft, "items": draft["items"] + [{"id": apples["id"]}]}, 409)
    assert get(client, "/inventory") == []
    trip = post(client, "/shopping-trips/checked", draft)
    assert post(client, "/shopping-trips/checked", draft) == trip
    assert trip["request"]["total_cents"] == 325
    assert [item["name"] for item in trip["request"]["items"]] == ["Eggs"]
    assert get(client, "/shopping-list") == [apples]
    assert apples["unit"] == "each"
    lots = {lot["name"]: lot for lot in get(client, "/inventory")}
    assert lots["Milk"]["expires"] == "2026-12-05"
    assert lots["Milk"]["location"] == "Fridge"
    assert lots["Milk"]["unit"] == "cup"
    assert Decimal(lots["Milk"]["remaining"]) == 2
    assert lots["Eggs"]["expires"] is None
    assert lots["Eggs"]["location"] == "Pantry"
    assert lots["Eggs"]["unit"] == "carton"
    assert get(client, "/analytics/price-history?name=Eggs")[0]["unit"] == "carton"


def test_checkout_reuses_inventory_units_for_later_purchases(client):
    day = "2026-12-02"
    for key, amount, unit in [("first", "1", "lb"), ("second", "8", "oz")]:
        item = post(client, "/shopping-list", {"name": "Ground beef", "amount": amount, "unit": unit})
        assert item["display_unit"] == unit
        checked = client.patch(f"/api/v1/shopping-list-items/{item['id']}", json={"checked": True})
        assert checked.status_code == 200
        post(client, "/shopping-trips/checked", {"key": key, "date": day, "items": [{"id": item["id"]}]})
    lots = get(client, "/inventory")
    assert [(lot["unit"], Decimal(lot["remaining"])) for lot in lots] == [
        ("lb", Decimal("1")), ("lb", Decimal("0.5")),
    ]

    recipe = post(client, "/recipes", {"title": "Burgers", "servings": "2", "ingredients": [
        {"name": "Ground beef", "amount": "24", "unit": "oz"},
    ]})
    meal = post(client, "/planned-meals", {"date": day, "slot": "Dinner", "servings": "2", "recipe_id": recipe["id"]})
    result = post(client, "/shopping-lists/generate", {"start": day, "end": day}, 200)
    assert result["items"] == []
    assert Decimal(result["already_stocked"][0]["display_owned"]) == 24
    cooked = post(client, "/cooking-events", {"key": "cook", "meal_id": meal["id"], "servings": "2",
                  "deductions": [{"name": "Ground beef", "amount": "24", "unit": "oz"}]})
    assert get(client, "/inventory") == []
    post(client, f"/cooking-events/{cooked['id']}/reverse", None, 200)
    assert get(client, "/inventory") == lots


def test_receipt_trip_counts_toward_spending(client):
    photo = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a2ZkAAAAASUVORK5CYII="
    draft = {"key": "receipt", "date": "2026-12-01", "total_cents": 2345, "receipt_base64": photo}
    trip = post(client, "/shopping-trips/receipts", draft)
    assert post(client, "/shopping-trips/receipts", draft) == trip
    post(client, "/shopping-trips/receipts", {**draft, "total_cents": 2100}, 409)
    post(client, "/shopping-trips/receipts", {**draft, "receipt_base64": "bad photo"}, 422)
    assert trip["has_receipt"]
    assert "receipt_base64" not in trip
    assert get(client, "/shopping-trips?start=2026-12-01&end=2026-12-01") == [trip]
    image = client.get(f"/api/v1/shopping-trips/{trip['id']}/receipt")
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content == b64decode(photo)
    spending = get(client, "/analytics/spending?start=2026-11-30&end=2026-12-06")
    assert spending["daily"] == {"2026-12-01": 2345}
    assert spending["total_cents"] == 2345
    assert get(client, "/inventory") == []


def test_sunday_first_meal_plan(client):
    recipe = post(client, "/recipes", {"title": "Toast", "servings": "1",
                  "ingredients": [{"name": "Bread", "amount": "1", "unit": "each"}]})
    dates = ["2026-11-28", "2026-11-29", "2026-12-05", "2026-12-06"]
    for day in dates:
        post(client, "/planned-meals", {"date": day, "slot": "Breakfast", "servings": "1",
             **({"recipe_id": recipe["id"]} if day == dates[1] else {"title": "Oatmeal"})})

    calendar = get(client, "/meal-plans?week=2026-11-29&sunday_first=true")
    assert [meal["date"] for meal in calendar] == dates[1:3]
    assert [meal["snapshot"]["title"] for meal in calendar] == ["Toast", "Oatmeal"]
    assert get(client, "/meal-plans?week=2026-12-01&sunday_first=true") == calendar
    monday_first = get(client, "/meal-plans?week=2026-12-01")
    assert [meal["date"] for meal in monday_first] == dates[2:]


def test_weekly_workflow(client):
    day = "2026-12-01"
    first = post(client, "/inventory", {"name": "spinach", "amount": "8", "unit": "oz",
                   "purchased": day, "expires": "2026-12-03"})
    ids = []
    for title, amount in [("Pasta", "12"), ("Salad", "8")]:
        data = {"title": title, "servings": "2",
                "ingredients": [{"name": "Spinach", "amount": amount, "unit": "oz"}]}
        recipe = post(client, "/recipes", data)
        meal = post(client, "/planned-meals", {"date": day, "slot": "Dinner", "recipe_id": recipe["id"], "servings": "2"})
        ids.append(meal["id"])
        response = client.put(f"/api/v1/recipes/{recipe['id']}", json={**data, "title": title + " edited"})
        assert response.status_code == 200
    window = {"start": "2026-11-30", "end": "2026-12-06", "save": True}
    generated = post(client, "/shopping-lists/generate", window, 200)
    row = generated["items"][0]
    assert row["recipes"] == ["Pasta", "Salad"]
    assert Decimal(row["remaining"]) == canonical("12", "oz")[1]
    assert generated["unknown_count"] == 1
    listed = get(client, "/shopping-list")[0]

    purchase = {"name": "spinach", "line_cents": 600, "quantity": "3", "package_size": "5",
                "unit": "oz", "inventory": True, "list_id": listed["id"], "category": "Produce"}
    trip = {"key": "trip", "store": "Trader Joe's", "date": day, "items": [purchase],
            "tax_cents": 30, "discount_cents": 10, "total_cents": 620}
    post(client, "/shopping-trips", {**trip, "items": [{**purchase, "list_id": 999}]}, 404)
    assert len(get(client, "/inventory")) == 1
    assert not get(client, "/shopping-trips")
    post(client, "/shopping-trips", {**trip, "total_cents": 600}, 422)
    saved = post(client, "/shopping-trips", trip)
    assert post(client, "/shopping-trips", trip) == saved
    assert len(get(client, "/inventory")) == 2
    assert get(client, "/shopping-list") == []
    assert get(client, "/analytics/price-history?name=spinach")[0]["latest_cents"] == 200

    use = get(client, f"/planned-meals/{ids[0]}/deductions?servings=2")
    action = {"key": "cook", "meal_id": ids[0], "servings": "2", "deductions": use["items"]}
    failed = {**action, "deductions": use["items"] + [{"name": "missing", "amount": "1", "unit": "each"}]}
    post(client, "/cooking-events", failed, 409)
    assert Decimal(get(client, "/inventory")[0]["remaining"]) == Decimal(first["remaining"])
    event = post(client, "/cooking-events", action)
    assert post(client, "/cooking-events", action) == event
    assert event["deductions"][0]["lot_id"] == first["id"]
    assert len(get(client, "/inventory")) == 1
    assert post(client, "/shopping-lists/generate", {**window, "save": False}, 200)["items"] == []
    post(client, f"/cooking-events/{event['id']}/reverse", None, 200)
    assert get(client, "/inventory") == [first, get(client, "/inventory")[1]]
    assert get(client, f"/meal-plans?week={day}")[0]["snapshot"]["title"] == "Pasta"
    assert get(client, "/meal-plans?week=2026-12-08") == []
    post(client, "/budgets", {"period": "week", "date": day, "cents": 1000}, 200)
    analytics = get(client, "/analytics/spending?start=2026-11-30&end=2026-12-06")
    assert analytics["remaining_cents"] == 380
    assert sum(analytics["categories"].values()) == analytics["total_cents"] == 620


def test_suggestions(client):
    for title in ("Zucchini bowl", "A bowl"):
        post(client, "/recipes", {"title": title, "servings": "1", "minutes": 10,
             "ingredients": [{"name": "egg", "amount": "1", "unit": "each"}]})
    params = {"today": "2026-12-01", "start": "2026-11-30", "end": "2026-12-06"}
    ranked = post(client, "/recommendations/recipes", params, 200)
    assert [item["title"] for item in ranked] == ["A bowl", "Zucchini bowl"]
    assert post(client, "/recommendations/recipes", {**params, "excluded": ["eggs"]}, 200) == []
    assert post(client, "/recommendations/recipes", {**params, "max_minutes": 5}, 200) == []
