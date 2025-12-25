import os
import sys
from sqlalchemy import create_engine, text
# Add current directory to path
sys.path.append(os.getcwd())

def migrate_db():
    from core.database import DATABASE_URL
    print("Starting migration: Rename attachments_file to attachments_link...")
    
    engine = create_engine(DATABASE_URL)
    
    with engine.connect() as connection:
        try:
            # Check if column exists
            result = connection.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name='email_metadata' AND column_name='attachments_file'"))
            if result.fetchone():
                print("Column 'attachments_file' found. Renaming to 'attachments_link'...")
                connection.execute(text("ALTER TABLE email_metadata RENAME COLUMN attachments_file TO attachments_link"))
                print("✅ Column renamed successfully.")
            else:
                print("Column 'attachments_file' not found. Checking for 'attachments_link'...")
                result = connection.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name='email_metadata' AND column_name='attachments_link'"))
                if result.fetchone():
                    print("✅ Column 'attachments_link' already exists.")
                else:
                    print("⚠️ Neither column found. Adding 'attachments_link'...")
                    connection.execute(text("ALTER TABLE email_metadata ADD COLUMN attachments_link VARCHAR(1000)"))
                    print("✅ Column added successfully.")
            
            # Check outlook_url length (optional, ensure it matches new definition)
            # connection.execute(text("ALTER TABLE email_metadata ALTER COLUMN outlook_url TYPE VARCHAR(1000)"))
            
            connection.commit()
            print("Migration completed.")
            
        except Exception as e:
            print(f"❌ Migration failed: {e}")

if __name__ == "__main__":
    migrate_db()
