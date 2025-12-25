#!/usr/bin/env python3
"""
Reset database script - WARNING: This will destroy all data
"""
from app.database.models.model_match_rule import ModelMatchRule
from app.config.settings import settings
from app.config.database import DatabaseManager

import asyncio
import os
import sys

# Add app directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import logging

# ===== KIỂM TRA .ENV =====
print("="*80)

print("\nSettings from config:")
print(f"database_url: {settings.database_url}")
print(f"database_schema: {settings.database_schema}")

print("\n🔍 DEBUG INFO:")
print(f"Model schema: {ModelMatchRule.__table__.schema}")
# print(f"Model table args: {ModelMatchRule.__table_args__}")
print()
print("="*80)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main():
    """Reset database"""
    response = input("⚠️  WARNING: This will delete ALL data! Continue? (yes/no): ")

    if response.lower() != "yes":
        logger.info("Database reset cancelled.")
        return

    try:
        logger.info("Dropping all tables...")
        db_manager = DatabaseManager()

        # ===== ENABLE ECHO ĐỂ THẤY SQL =====
        db_manager.config.sync_engine.echo = True
        # ===================================

        db_manager.drop_tables()

        logger.info("Creating fresh tables...")
        db_manager.create_tables()

        logger.info("Database reset completed successfully!")

    except Exception as e:
        logger.error(f"Database reset failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())