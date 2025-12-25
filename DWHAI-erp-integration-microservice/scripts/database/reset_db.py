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

from app.database.connection import create_database, drop_database

# Configure logging to show SQL statements
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
logging.getLogger('sqlalchemy.engine').setLevel(logging.DEBUG)

async def main():
    """Reset database"""
    response = input("⚠️  WARNING: This will delete ALL data! Continue? (yes/no): ")

    if response.lower() != "yes":
        logger.info("Database reset cancelled.")
        return

    try:
        logger.info("Dropping all tables...")
        drop_database()

        logger.info("Creating fresh tables...")
        create_database()

        logger.info("Database reset completed successfully!")

    except Exception as e:
        logger.error(f"Database reset failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
