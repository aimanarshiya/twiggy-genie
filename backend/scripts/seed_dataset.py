
import json
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.base import Base
from app.models import Restaurant, Dish


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = PROJECT_ROOT / "dataset"


def load_json(filename: str):
    file_path = DATASET_DIR / filename

    if not file_path.exists():
        raise FileNotFoundError(
            f"Dataset file not found: {file_path}"
        )

    with file_path.open("r", encoding="utf-8") as file:
        return json.load(file)


def upsert_records(session: Session, model, records):
    if not records:
        return

    table = model.__table__

    for start in range(0, len(records), 500):
        batch = records[start:start + 500]

        statement = insert(table).values(batch)

        update_fields = {
            column.name: getattr(statement.excluded, column.name)
            for column in table.columns
            if column.name != "id"
        }

        statement = statement.on_conflict_do_update(
            index_elements=["id"],
            set_=update_fields
        )

        session.execute(statement)


def seed_database():

    print("Loading Twiggy Genie dataset...")

    restaurants = load_json("restaurants.json")
    dishes = load_json("dishes.json")

    print(f"Restaurants found: {len(restaurants)}")
    print(f"Dishes found: {len(dishes)}")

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
        raise ValueError(
            f"Unknown restaurant references: {invalid_restaurants}"
        )

    Base.metadata.create_all(bind=engine)

    with Session(engine) as session:
        try:
            upsert_records(session, Restaurant, restaurants)
            session.flush()

            upsert_records(session, Dish, dishes)

            session.commit()

            print("Dataset imported successfully!")
            print(f"Restaurants imported: {len(restaurants)}")
            print(f"Dishes imported: {len(dishes)}")

        except Exception:
            session.rollback()
            raise


if __name__ == "__main__":
    seed_database()
