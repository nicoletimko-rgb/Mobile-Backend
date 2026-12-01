from datetime import timedelta
from decimal import Decimal

from .quantities import demand, normalize, stock_totals

WEIGHTS = {"coverage": .40, "overlap": .25, "use_soon": .15, "rating": .10, "time": .10}


def rank(recipes, lots, meals, today, excluded, max_minutes):
    planned, _ = demand(meals)
    stock = stock_totals(lots)
    use_soon = stock_totals(lot for lot in lots if lot.expires and today <= lot.expires <= today + timedelta(days=3))
    exclusions = {normalize(name) for name in excluded}
    scores = []
    for recipe in recipes:
        if any(normalize(item["name"]) in exclusions for item in recipe["ingredients"]):
            continue
        minutes = recipe["minutes"]
        if max_minutes is not None and (not minutes or minutes > max_minutes):
            continue
        rows, unresolved = demand([(recipe, recipe["servings"])])
        count = len(rows) + len(unresolved)
        if not count:
            continue
        coverage = overlap = expiring = Decimal(0)
        shared, soon = [], []
        for key, row in rows.items():
            required = row["required"]
            if not required:
                continue
            coverage += min(Decimal(1), stock[key] / required)
            if key in planned:
                overlap += min(Decimal(1), planned[key]["required"] / required)
                shared.append(row["name"])
            if use_soon[key] > 0:
                expiring += min(Decimal(1), use_soon[key] / required)
                soon.append(row["name"])
        components = {"coverage": float(coverage / count), "overlap": float(overlap / count),
                      "use_soon": float(expiring / count),
                      "rating": (recipe.get("rating") or 3) / 5,
                      "time": max(0, 1 - minutes / 90) if minutes else .5}
        explanation = [f"{components['coverage']:.0%} ingredient coverage at base servings"]
        if shared:
            explanation.append("Shares " + ", ".join(shared))
        if soon:
            explanation.append("Uses soon-dated " + ", ".join(soon))
        if unresolved:
            explanation.append(f"{len(unresolved)} ingredient amounts need review")
        scores.append({"id": recipe["id"], "title": recipe["title"],
                       "score": round(sum(WEIGHTS[key] * value for key, value in components.items()), 6),
                       "components": components, "explanation": explanation})
    return sorted(scores, key=lambda row: (-row["score"], row["title"].casefold(), row["id"]))
