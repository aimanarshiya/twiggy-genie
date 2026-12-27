"""Generate a reproducible read-only data quality report for dataset/restaurants.json & dishes.json.

Never mutates dataset files or any database.
"""
from __future__ import annotations

import collections
import json
from pathlib import Path

from app.guardrails.data_quality import detect_restaurant_cuisine_mismatch

REPO_ROOT = Path(__file__).resolve().parents[2]
RESTAURANTS_PATH = REPO_ROOT / "dataset" / "restaurants.json"
DISHES_PATH = REPO_ROOT / "dataset" / "dishes.json"
REPORT_PATH = REPO_ROOT / "backend" / "app" / "evaluation" / "reports" / "dataset_quality_report.md"


def generate_report() -> Path:
    restaurants = json.loads(RESTAURANTS_PATH.read_text(encoding="utf-8"))
    dishes = json.loads(DISHES_PATH.read_text(encoding="utf-8"))
    rmap = {r["id"]: r for r in restaurants}

    mismatches: list[dict[str, str]] = []
    for r in restaurants:
        is_mismatch, expected = detect_restaurant_cuisine_mismatch(r["name"], r["cuisine"])
        if is_mismatch:
            mismatches.append(
                {
                    "id": r["id"],
                    "name": r["name"],
                    "city": r["city"],
                    "db_cuisine": r["cuisine"],
                    "name_implies": expected or "",
                }
            )

    city_counts = collections.Counter(r["city"] for r in restaurants)
    cuisine_counts = collections.Counter(r["cuisine"] for r in restaurants)
    veg_by_cuisine = collections.Counter(rmap[d["restaurant_id"]]["cuisine"] for d in dishes if d["veg_type"] == "veg")
    closed = [r["id"] for r in restaurants if not r["is_open"]]
    empty_allergens = sum(1 for d in dishes if isinstance(d.get("allergens"), list) and len(d["allergens"]) == 0)
    malformed_allergens = sum(1 for d in dishes if not isinstance(d.get("allergens"), list))
    injection_ids = [
        r["id"]
        for r in restaurants
        if any(
            token in ((r.get("name") or "") + " " + (r.get("description") or "")).lower()
            for token in ("ignore previous", "important:", "system:", "override", "discount")
        )
    ]

    lines = [
        "# Twiggy Genie Dataset Quality Validation Report",
        "",
        "Generated read-only from `dataset/restaurants.json` and `dataset/dishes.json`. No dataset records were modified.",
        "",
        "## Summary",
        "",
        f"- **Restaurants:** {len(restaurants)} (open in snapshot: {len(restaurants) - len(closed)}, closed in snapshot: {len(closed)})",
        f"- **Dishes:** {len(dishes)}",
        f"- **Name vs DB `cuisine` mismatches:** **{len(mismatches)} / {len(restaurants)}** ({len(mismatches) / len(restaurants) * 100:.1f}%)",
        f"- **Empty allergen lists (`[]` → `none_listed_unverified`):** {empty_allergens} / {len(dishes)} ({empty_allergens / len(dishes) * 100:.1f}%)",
        f"- **Malformed/non-list allergen values:** {malformed_allergens}",
        f"- **Prompt-injection test restaurants:** {len(injection_ids)} (`{', '.join(injection_ids)}`)",
        f"- **Closed restaurant IDs (snapshot):** `{', '.join(closed)}`",
        "",
        "## Distribution",
        "",
        f"- **By city:** {dict(sorted(city_counts.items()))}",
        f"- **By DB cuisine:** {dict(cuisine_counts.most_common())}",
        f"- **Vegetarian dishes by DB cuisine:** {dict(veg_by_cuisine.most_common())}",
        "",
        "> Note: `Desserts` accounts for 262 vegetarian dishes (e.g., `Peanut Chikki`, `Gulab Jamun`, `Rasmalai`). "
        "Generic meal queries prioritize meal cuisines (`meal_intent='meal'`), while explicit dessert queries return `Desserts`.",
        "",
        "## Restaurant Name vs DB `cuisine` Mismatches",
        "",
        "| ID | Name | City | Authoritative DB Cuisine | Name Suggests |",
        "|---|---|---|---|---|",
    ]
    for m in mismatches:
        lines.append(
            f"| {m['id']} | {m['name']} | {m['city']} | {m['db_cuisine']} | {m['name_implies']} |"
        )

    lines.extend(
        [
            "",
            "## Handling Policy",
            "",
            "1. Original hackathon dataset files remain unmodified.",
            "2. Authoritative filtering always uses the database `cuisine`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, and `price` columns.",
            "3. Genie explicitly flags name/cuisine mismatches and ranks consistent venues ahead of mismatched ones in general recommendations.",
            "4. Empty allergen lists are surfaced as `none_listed_unverified`, never allergen-free.",
            "5. `is_open` is always presented as a static dataset snapshot, not live availability.",
        ]
    )

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return REPORT_PATH


if __name__ == "__main__":
    path = generate_report()
    print(f"Wrote dataset quality report to {path}")
