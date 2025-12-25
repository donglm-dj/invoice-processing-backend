#!/usr/bin/env python3
"""
Migration script: Convert email_id from UUID to String(500)
This allows storing Outlook Message IDs directly instead of UUIDs
"""
import sys
import os

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from core.database import engine, Base
from core.db_models import EmailMetadataDB, InvoiceDB, InvoiceItemDB
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def migrate():
    """
    Drop and recreate all tables with new schema.
    WARNING: This will delete all existing data!
    """
    try:
        logger.info("🔄 Starting migration: email_id UUID -> String(500)")
        
        # Drop all tables
        logger.info("⚠️  Dropping all existing tables...")
        Base.metadata.drop_all(bind=engine)
        logger.info("✅ All tables dropped")
        
        # Create new tables with updated schema
        logger.info("📝 Creating tables with new schema...")
        Base.metadata.create_all(bind=engine)
        logger.info("✅ All tables created successfully")
        
        logger.info("🎉 Migration completed successfully!")
        logger.info("   - email_metadata.email_id: UUID -> String(500)")
        logger.info("   - invoices.email_id: UUID -> String(500)")
        
    except Exception as e:
        logger.error(f"❌ Migration failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    logger.warning("⚠️  WARNING: This migration will DELETE ALL DATA in the database!")
    response = input("Do you want to continue? (yes/no): ")
    
    if response.lower() == "yes":
        migrate()
    else:
        logger.info("Migration cancelled by user")
        sys.exit(0)
