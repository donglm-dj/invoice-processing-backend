#!/usr/bin/env python3
"""
Reset database script - WARNING: This will destroy all data
"""

import asyncio
import os
import sys

# Add app directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import logging
from app.config import settings
from app.database.session import create_database, drop_database

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main():
    """Reset database"""
    response = input("⚠️  WARNING: This will delete ALL data! Continue? (yes/no): ")
    print(settings.DATABASE_SCHEMA)
    if response.lower() != "yes":
        logger.info("Database reset cancelled.")
        return

    try:
        logger.info("Dropping all tables...")
        await drop_database()

        logger.info("Creating fresh tables...")
        await create_database()

        logger.info("Database reset completed successfully!")

    except Exception as e:
        logger.error(f"Database reset failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
