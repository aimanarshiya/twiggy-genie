from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, inspect
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.database.connection import get_engine
from app.models import Dish, Restaurant

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = PROJECT_ROOT / "dataset"
BATCH_SIZE = 500
REQUIRED_TABLES: tuple[str, ...] = ("restaurants", "dishes")


def load_json(filename: str, dataset_dir: Path | None = None) -> list[dict[str, Any]]:
    base_dir = dataset_dir or DATASET_DIR
    file_path = base_dir / filename

    if not file_path.exists():
        raise FileNotFoundError(f"Dataset file not found: {file_path}")

    with file_path.open("r", encoding="utf-8") as file:
        return json.load(file)


def verify_required_tables(target_engine: Engine, required_tables: tuple[str, ...] = REQUIRED_TABLES) -> None:
    """Require schema tables created by Supabase SQL migrations before seeding."""
    schema = "public" if target_engine.dialect.name == "postgresql" else None
    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names(schema=schema))
    missing = sorted(set(required_tables) - existing_tables)
    if missing:
        raise RuntimeError(
            "Required database tables are missing: "
            + ", ".join(missing)
            + ". Apply Supabase SQL migrations first; seed_dataset.py never creates schema objects."
        )


def upsert_records(
    session: Session,
    model: type[Restaurant] | type[Dish],
    records: list[dict[str, Any]],
    *,
    batch_size: int = BATCH_SIZE,
) -> None:
    if not records:
        return

    table = model.__table__
    dialect_name = session.bind.dialect.name if session.bind is not None else "postgresql"

    if dialect_name == "postgresql":
        insert_fn = pg_insert
    elif dialect_name == "sqlite":
        insert_fn = sqlite_insert
    else:
        raise ValueError(f"Unsupported database dialect for idempotent upsert: '{dialect_name}'.")

    for start in range(0, len(records), batch_size):
        batch = records[start : start + batch_size]
        statement = insert_fn(table).values(batch)

        update_fields = {
            column.name: getattr(statement.excluded, column.name)
            for column in table.columns
            if column.name != "id"
        }

        statement = statement.on_conflict_do_update(
            index_elements=["id"],
            set_=update_fields,
        )

        session.execute(statement)


def validate_dataset(restaurants: list[dict[str, Any]], dishes: list[dict[str, Any]]) -> None:
    if len(restaurants) != 120:
        raise ValueError("Expected exactly 120 restaurants")

    if len(dishes) != 3000:
        raise ValueError("Expected exactly 3000 dishes")

    restaurant_ids = {r["id"] for r in restaurants}
    if len(restaurant_ids) != 120:
        raise ValueError("Duplicate restaurant IDs found")

    dish_ids = {d["id"] for d in dishes}
    if len(dish_ids) != 3000:
        raise ValueError("Duplicate dish IDs found")

    invalid_restaurants = {
        dish["restaurant_id"]
        for dish in dishes
        if dish["restaurant_id"] not in restaurant_ids
    }
    if invalid_restaurants:
        raise ValueError(f"Unknown restaurant references: {invalid_restaurants}")


def seed_database(
    *,
    target_engine: Engine | None = None,
    dataset_dir: Path | None = None,
) -> tuple[int, int]:
    """Validate and idempotently upsert dataset records into an already-migrated database."""
    print("Loading Twiggy Genie dataset...")

    restaurants = load_json("restaurants.json", dataset_dir=dataset_dir)
    dishes = load_json("dishes.json", dataset_dir=dataset_dir)

    print(f"Restaurants found: {len(restaurants)}")
    print(f"Dishes found: {len(dishes)}")

    validate_dataset(restaurants, dishes)

    eng = target_engine or get_engine()
    # Supabase SQL migrations are the single source of truth — never call Base.metadata.create_all().
    verify_required_tables(eng)

    with Session(eng) as session:
        try:
            upsert_records(session, Restaurant, restaurants, batch_size=BATCH_SIZE)
            session.flush()

            upsert_records(session, Dish, dishes, batch_size=BATCH_SIZE)

            session.commit()

            print("Dataset imported successfully!")
            print(f"Restaurants imported: {len(restaurants)}")
            print(f"Dishes imported: {len(dishes)}")
            return len(restaurants), len(dishes)

        except Exception:
            session.rollback()
            raise


if __name__ == "__main__":
    seed_database()
