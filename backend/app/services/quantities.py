import re
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation

ALIASES = {"eggs": "egg", "tomatoes": "tomato", "potatoes": "potato",
           "scallions": "green onion", "green onions": "green onion"}
UNITS = {
    "g": ("g", "1"), "kg": ("g", "1000"), "oz": ("g", "28.349523125"), "lb": ("g", "453.59237"),
    "ml": ("mL", "1"), "l": ("mL", "1000"), "cup": ("mL", "236.5882365"),
    "tbsp": ("mL", "14.78676478125"), "tsp": ("mL", "4.92892159375"),
    "fl oz": ("mL", "29.5735295625"), "each": ("each", "1"),
}
UNIT_ALIASES = {"cups": "cup", "count": "each", "ea": "each", "piece": "each",
                "pieces": "each", "grams": "g", "lbs": "lb"}
PRECISION = Decimal("0.000000000001")


def normalize(name):
    label = unicodedata.normalize("NFKC", name).casefold()
    label = " ".join(re.findall(r"[^\W_]+", label, flags=re.UNICODE))
    if not label:
        raise ValueError("Enter an ingredient name.")
    return ALIASES.get(label, label)


def unit_info(unit):
    label = unit.strip().lower()
    try:
        dimension, factor = UNITS[UNIT_ALIASES.get(label, label)]
    except KeyError:
        raise ValueError(f"Unsupported unit: {unit or '(empty)'}.")
    return dimension, Decimal(factor)


def canonical(amount, unit, *, allow_custom=False):
    if allow_custom:
        unit = unit.strip() or "each"
    try:
        dimension, factor = unit_info(unit)
    except ValueError:
        if not allow_custom:
            raise
        dimension, factor = unit, Decimal(1)
    return dimension, (Decimal(amount) * factor).quantize(PRECISION).normalize()


def parse_amount(raw):
    if not raw:
        return None
    value = raw.strip()
    try:
        if "/" in value:
            match = re.fullmatch(r"(?:(\d+)\s+)?(\d+)\s*/\s*(\d+)", value)
            if not match:
                return None
            whole, numerator, denominator = match.groups()
            amount = Decimal(whole or 0) + Decimal(numerator) / Decimal(denominator)
        else:
            if not re.fullmatch(r"(?:\d{1,9}(?:\.\d{1,12})?|\.\d{1,12})", value):
                return None
            amount = Decimal(value)
        return amount if 0 < amount < Decimal("1000000000") else None
    except (InvalidOperation, ZeroDivisionError):
        return None


def demand(meals, *, allow_custom=False):
    rows = {}
    unresolved = []
    for recipe, servings in meals:
        scale = Decimal(servings) / Decimal(recipe["servings"])
        for item in recipe["ingredients"]:
            if item["optional"]:
                continue
            amount = parse_amount(item["amount"])
            try:
                if amount is None:
                    raise ValueError("Quantity needs review.")
                unit, needed = canonical(amount * scale, item["unit"], allow_custom=allow_custom)
            except ValueError:
                unresolved.append({"name": item["name"], "recipe": recipe["title"],
                                   "amount": item["amount"], "unit": item["unit"]})
                continue
            key = normalize(item["name"]), unit
            row = rows.setdefault(key, {"name": item["name"], "unit": unit,
                                        "required": Decimal(0), "recipes": []})
            if allow_custom:
                row.setdefault("recipe_unit", item["unit"].strip() or "each")
            row["required"] += needed
            if recipe["title"] not in row["recipes"]:
                row["recipes"].append(recipe["title"])
    return rows, unresolved


def stock_totals(lots):
    totals = defaultdict(Decimal)
    for lot in lots:
        totals[lot.ingredient, lot.unit] += Decimal(lot.remaining)
    return totals
