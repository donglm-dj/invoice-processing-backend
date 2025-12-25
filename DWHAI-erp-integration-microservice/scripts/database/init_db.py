#!/usr/bin/env python3
"""
Initialize database script
Creates all tables and sets up initial data
"""

import asyncio
import os
import sys

# Add app directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import logging

from sqlalchemy import text

from app.core.config import settings
from app.database.connection import create_database, engine

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def create_extensions():
    """Create PostgreSQL extensions"""
    with engine.connect() as conn:
        try:
            # Create UUID extension for generating UUIDs
            conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp";'))
            # Create pg_stat_statements for query performance monitoring
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_stat_statements;"))
            conn.commit()
            logger.info("Database extensions created successfully")
        except Exception as e:
            logger.error(f"Error creating extensions: {e}")
            conn.rollback()


def create_indexes():
    """Create additional performance indexes"""
    with engine.connect() as conn:
        try:
            # Additional indexes for performance
            indexes = [
                # Staging tables composite indexes
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_po_header_staging_company_date ON po_header_staging(bukrs, aedat);",
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_po_item_staging_material_plant ON po_item_staging(matnr, werks);",
                # Main tables performance indexes
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_po_header_vendor_date ON purchase_order_headers(vendor_code, document_date);",
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_po_item_delivery_status ON purchase_order_items(delivery_status, delivery_complete);",
                # Audit tables indexes
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_pipeline_log_name_status_time ON pipeline_logs(pipeline_name, status, start_time DESC);",
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_dq_log_severity_time ON data_quality_logs(severity, created_at DESC);",
            ]

            for index_sql in indexes:
                conn.execute(text(index_sql))
                logger.info(
                    f"Created index: {index_sql.split('idx_')[1].split(' ')[0]}"
                )

            conn.commit()
            logger.info("Additional indexes created successfully")

        except Exception as e:
            logger.error(f"Error creating indexes: {e}")
            conn.rollback()


def insert_master_data():
    """Insert initial master data"""
    with engine.connect() as conn:
        try:
            # Insert initial pipeline configurations
            master_data_sqls = [
                """
                INSERT INTO pipeline_logs (pipeline_name, execution_id, status, start_time, created_by)
                VALUES ('system_init', uuid_generate_v4()::text, 'SUCCESS', NOW(), 'system')
                ON CONFLICT DO NOTHING;
                """,
            ]

            for sql in master_data_sqls:
                conn.execute(text(sql))

            conn.commit()
            logger.info("Master data inserted successfully")

        except Exception as e:
            logger.error(f"Error inserting master data: {e}")
            conn.rollback()


async def main():
    """Main initialization function"""
    logger.info(f"Initializing database: {settings.DATABASE_URL}")

    try:
        # 1. Create extensions
        logger.info("Creating database extensions...")
        create_extensions()

        # 2. Create all tables
        logger.info("Creating database tables...")
        create_database()

        # 3. Create additional indexes
        logger.info("Creating performance indexes...")
        create_indexes()

        # 4. Insert master data
        logger.info("Inserting master data...")
        insert_master_data()

        logger.info("Database initialization completed successfully!")

    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
