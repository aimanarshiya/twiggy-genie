from sqlalchemy import text

from app.database.connection import get_engine

try:
    with get_engine().connect() as connection:
        result = connection.execute(text("SELECT 1"))
        print("Database connection successful!")
        print("PostgreSQL response:", result.scalar())

except Exception as error:
    print("Database connection failed.")
    # Never print raw driver error details that could include host, user, or DSN.
    print("Error type:", type(error).__name__)
