
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.models import Restaurant, Dish


with Session(engine) as session:

    restaurant_count = session.scalar(
        select(func.count()).select_from(Restaurant)
    )

    dish_count = session.scalar(
        select(func.count()).select_from(Dish)
    )

    print("\n===== TWIGGY GENIE DATABASE AUDIT =====")

    print("Restaurants:", restaurant_count)
    print("Dishes:", dish_count)

    restaurant = session.get(Restaurant, "R001")

    if restaurant:
        print("\nSample restaurant:")
        print("ID:", restaurant.id)
        print("Name:", restaurant.name)
        print("City:", restaurant.city)

        print("\nSample menu:")

        for dish in restaurant.dishes[:5]:
            print(
                dish.id,
                dish.name,
                "₹" + str(dish.price)
            )

    print("\n=======================================")

    assert restaurant_count == 120
    assert dish_count == 3000

    print("DATABASE VERIFICATION PASSED!")
