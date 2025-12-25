import os
import pytest
from sqlalchemy import text
from DWHAI_data_persistance.core.database import get_db, engine, Base

# Define a test database URL for testing purposes
# In a real scenario, this would typically be managed by a test runner
# or a separate test configuration.
TEST_DATABASE_URL = "postgresql://test_user:test_password@localhost:5432/test_invoice_db"

@pytest.fixture(scope="module")
def setup_test_database():
    """
    Fixture to set up and tear down a test database.
    This is a placeholder and would require a running PostgreSQL instance
    with the specified credentials and database for actual integration testing.
    """
    # Temporarily override the DATABASE_URL for testing
    original_database_url = os.getenv("DATABASE_URL")
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL

    # In a real integration test, you would:
    # 1. Ensure a test PostgreSQL database is running.
    # 2. Create the test database if it doesn't exist.
    # 3. Apply migrations or create tables based on Base.metadata.create_all(engine).
    # For this example, we'll just try to connect.
    
    # Attempt to create tables (if Base has defined models)
    # This will only work if the database and user exist and have permissions
    try:
        Base.metadata.create_all(engine)
        print(f"Attempted to create tables in {TEST_DATABASE_URL}")
    except Exception as e:
        print(f"Could not create tables in test database: {e}")
        print("Please ensure a PostgreSQL database is running at "
              f"'{TEST_DATABASE_URL}' with appropriate user/password and database.")
        pytest.skip(f"Test database not accessible: {e}")

    yield

    # Teardown: In a real scenario, you might drop tables or the test database
    # Base.metadata.drop_all(engine)
    
    # Restore original DATABASE_URL
    if original_database_url is not None:
        os.environ["DATABASE_URL"] = original_database_url
    else:
        del os.environ["DATABASE_URL"]

def test_database_connection(setup_test_database):
    """
    Tests if a connection to the PostgreSQL database can be established
    and a simple query can be executed.
    """
    try:
        db = next(get_db())
        # Execute a simple query to verify the connection
        result = db.execute(text("SELECT 1")).scalar()
        assert result == 1
        print("Successfully connected to the database and executed a query.")
    except Exception as e:
        pytest.fail(f"Database connection failed: {e}")
    finally:
        if 'db' in locals() and db:
            db.close()
