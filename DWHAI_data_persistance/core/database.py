from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# Import DATABASE_URL from centralized config
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.config import DATABASE_URL, DATABASE_SCHEMA

# Create the SQLAlchemy engine with schema configuration
engine = create_engine(
    DATABASE_URL,
    connect_args={
        "options": f"-c search_path={DATABASE_SCHEMA}"
    }
)

# Create a SessionLocal class
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Create a declarative base for our models
Base = declarative_base()

# Dependency to get the database session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
