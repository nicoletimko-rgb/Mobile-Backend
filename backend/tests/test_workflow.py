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

# Verifies quantity parsing and unit conversion.
def test_quantities():
    assert parse_amount("1 1/2") == Decimal("1.5")
    assert parse_amount("1/0") is None
    assert parse_amount("3–4") is None
    assert canonical("1", "oz") == ("g", Decimal("28.349523125"))
    assert canonical("1", "fl oz") == ("mL", Decimal("29.5735295625"))

# saves a recipe with a link or photo, rejects invalid sources, verifies that favoriting
# preserves the photo, and checks that removing the photo makes it unavailable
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


# If a recipe needs 2 blocks of cream cheese and you have one, Shop add 1 to grocery list.
# If you have 3 blocks, the Shop will report that there is enough in stock and let you add 2 anyway or choose to not add to list
# Identifies title-only meals as having no ingredients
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


# A recipe needs 1lb of ground beef and you have 8oz. The list displayes 0.5lbs to buy (units preserved/ converted)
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

# "Back from store" moves checked items into inventory with the expected quantities, units, and stored details
# Unchecked items stay on the list
# A rejected checkout leaves inventory unchanged, and retrying a successful checkout creates no duplicates
def test_checked_shopping_trip_moves_items_to_inventory(client):
    milk, eggs, apples = [
        post(client, "/shopping-list", {"name": name, "amount": "2", "unit": unit})
        for name, unit in [("Milk", "cup"), ("Eggs", "carton"), ("Apples", "")]
    ]
    for item in (milk, eggs):
        response = client.patch(f"/api/v1/shopping-list-items/{item['id']}", json={"checked": True})
        assert response.status_code == 200
    draft = {"key": "checked", "date": "2026-12-01",
             "items": [{"id": milk["id"], "expires": "2026-12-05"}, {"id": eggs["id"]}]}
    post(client, "/shopping-trips/checked", {**draft, "items": draft["items"] + [{"id": apples["id"]}]}, 409)
    assert get(client, "/inventory") == []
    trip = post(client, "/shopping-trips/checked", draft)
    assert post(client, "/shopping-trips/checked", draft) == trip
    assert get(client, "/shopping-list") == [apples]
    assert apples["unit"] == "each"
    lots = {lot["name"]: lot for lot in get(client, "/inventory")}
    assert lots["Milk"]["expires"] == "2026-12-05"
    assert lots["Milk"]["unit"] == "cup"
    assert Decimal(lots["Milk"]["remaining"]) == 2
    assert lots["Eggs"]["expires"] is None
    assert lots["Eggs"]["unit"] == "carton"
    assert len(get(client, "/inventory")) == 2

# Once ground beef is stored in pounds, a later 8 oz purchase becomes a 0.5 lb lot
# Grocery planning sees the combined stock.
@pytest.mark.parametrize(("prices", "total", "expected"), [
    ({}, {}, 0),
    ({"line_cents": 325}, {}, 325),
    ({}, {"total_cents": 500}, 500),
    ({"line_cents": 325}, {"total_cents": 500}, 500),
])
def test_checked_trip_optional_prices_and_total(client, prices, total, expected):
    item = post(client, "/shopping-list", {"name": "Eggs", "amount": "2", "unit": "carton"})
    response = client.patch(f"/api/v1/shopping-list-items/{item['id']}", json={"checked": True})
    assert response.status_code == 200
    draft = {"key": "trip", "date": "2026-12-01", "items": [{"id": item["id"], **prices}], **total}
    trip = post(client, "/shopping-trips/checked", draft)
    assert post(client, "/shopping-trips/checked", draft) == trip
    assert trip["request"]["total_cents"] == expected
    assert trip["subtotal_cents"] == prices.get("line_cents", 0)
    assert len(get(client, "/inventory")) == 1
    assert get(client, "/analytics/spending?start=2026-12-01&end=2026-12-01")["total_cents"] == expected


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
    post(client, "/planned-meals", {"date": day, "slot": "Dinner", "servings": "2", "recipe_id": recipe["id"]})
    result = post(client, "/shopping-lists/generate", {"start": day, "end": day}, 200)
    assert result["items"] == []
    assert Decimal(result["already_stocked"][0]["display_owned"]) == 24

# A budget trip with a photo saves and returns the image
# invalid image data is rejected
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

# A $50 trip saves without a photo, appears in trip history, and counts once toward spending
def test_trip_without_receipt_photo_counts_toward_spending(client):
    draft = {"key": "manual-total", "date": "2026-12-01", "total_cents": 5000}
    trip = post(client, "/shopping-trips/receipts", draft)
    assert not trip.get("has_receipt")
    assert post(client, "/shopping-trips/receipts", draft) == trip
    assert get(client, "/shopping-trips") == [trip]
    spending = get(client, "/analytics/spending?start=2026-11-30&end=2026-12-06")
    assert spending["daily"] == {"2026-12-01": 5000}
    assert spending["total_cents"] == 5000
    assert spending["trip_count"] == 1


def test_update_trip_total_and_attach_missing_photo(client):
    draft = {"key": "trip-to-edit", "date": "2026-12-01", "total_cents": 5000}
    trip = post(client, "/shopping-trips/receipts", draft)
    trip_path = f"/api/v1/shopping-trips/{trip['id']}"
    photo = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a2ZkAAAAASUVORK5CYII="
    assert client.patch(trip_path, json={"receipt_base64": "bad photo"}).status_code == 422

    response = client.patch(trip_path, json={"receipt_base64": photo})
    assert response.status_code == 200
    assert response.json()["has_receipt"]
    assert response.json()["request"]["total_cents"] == 5000
    assert client.get(trip_path + "/receipt").content == b64decode(photo)

    response = client.patch(trip_path, json={"total_cents": 6300})
    assert response.status_code == 200
    assert response.json()["has_receipt"]
    assert post(client, "/shopping-trips/receipts", draft) == response.json()
    assert get(client, "/shopping-trips") == [response.json()]
    assert response.json()["request"]["total_cents"] == 6300
    spending = get(client, "/analytics/spending?start=2026-11-30&end=2026-12-06")
    assert spending["total_cents"] == 6300
    assert spending["trip_count"] == 1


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


def test_weekly_workflow(client):
    day = "2026-12-01"
    post(client, "/inventory", {"name": "spinach", "amount": "8", "unit": "oz", "purchased": day})
    for title, amount in [("Pasta", "12"), ("Salad", "8")]:
        data = {"title": title, "servings": "2",
                "ingredients": [{"name": "Spinach", "amount": amount, "unit": "oz"}]}
        recipe = post(client, "/recipes", data)
        post(client, "/planned-meals", {"date": day, "slot": "Dinner", "recipe_id": recipe["id"], "servings": "2"})
        response = client.put(f"/api/v1/recipes/{recipe['id']}", json={**data, "title": title + " edited"})
        assert response.status_code == 200

    week = {"start": "2026-11-29", "end": "2026-12-05", "save": True}
    generated = post(client, "/shopping-lists/generate", week, 200)
    assert len(generated["items"]) == 1
    listed = get(client, "/shopping-list")[0]
    assert listed["display_unit"] == "oz"
    assert Decimal(listed["display_remaining"]) == 12
    plan = get(client, f"/meal-plans?week={day}&sunday_first=true")
    assert [meal["snapshot"]["title"] for meal in plan] == ["Pasta", "Salad"]

    checked = client.patch(f"/api/v1/shopping-list-items/{listed['id']}", json={"checked": True})
    assert checked.status_code == 200
    post(client, "/shopping-trips/checked", {"key": "shopping", "date": day, "items": [{"id": listed["id"]}]})
    assert get(client, "/shopping-list") == []
    lots = get(client, "/inventory")
    assert len(lots) == 2
    assert sum(canonical(lot["remaining"], lot["unit"])[1] for lot in lots) == canonical("20", "oz")[1]
    assert post(client, "/shopping-lists/generate", week, 200)["items"] == []

    post(client, "/budgets", {"period": "week", "date": day, "cents": 1000}, 200)
    post(client, "/shopping-trips/receipts", {"key": "spinach-total", "date": day, "total_cents": 620})
    analytics = get(client, "/analytics/spending?start=2026-11-30&end=2026-12-06")
    assert analytics["total_cents"] == 620
    assert analytics["remaining_cents"] == 380
