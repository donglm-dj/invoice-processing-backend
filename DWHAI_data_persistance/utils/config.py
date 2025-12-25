import psycopg2
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# ============= Database Settings =============
# SQLAlchemy Database URL (for ORM usage)
DATABASE_URL = os.getenv('DATABASE_URL')
DATABASE_SCHEMA = os.getenv('DATABASE_SCHEMA', 'public')

def connect_pg():
    """Connect to the PostgreSQL database server."""
    conn = None
    try:
        conn = psycopg2.connect(
            host=os.environ.get("DB_HOST"),
            database=os.environ.get("DB_NAME"),
            user=os.environ.get("DB_USER"),
            password=os.environ.get("DB_PASSWORD"),
            port=os.environ.get("DB_PORT")
        )
    except (Exception, psycopg2.DatabaseError) as error:
        print(error)
    return conn

# ============= RabbitMQ Settings =============
# RabbitMQ Connection Configuration
RABBITMQ_HOST = os.getenv('RABBITMQ_HOST', 'localhost')
RABBITMQ_PORT = int(os.getenv('RABBITMQ_PORT', 5672))
RABBITMQ_USERNAME = os.getenv('RABBITMQ_USERNAME', 'guest')
RABBITMQ_PASSWORD = os.getenv('RABBITMQ_PASSWORD', 'guest')
RABBITMQ_VIRTUAL_HOST = os.getenv('RABBITMQ_VIRTUAL_HOST', '/')

# MS3 Queue Topology (Consumer only)
RABBITMQ_CONSUME_QUEUE = os.getenv('RABBITMQ_CONSUME_QUEUE', 'queue.for_persistence')

# ============= Service Settings =============
SERVICE_NAME = os.getenv('SERVICE_NAME', 'ms3_data_persistance')
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')

# Batch processing settings
BATCH_SIZE = int(os.getenv('BATCH_SIZE'))
BATCH_TIMEOUT = int(os.getenv('BATCH_TIMEOUT')) # seconds

# ============= Validation =============
def validate_config():
    """Validate configuration"""
    errors = []
    
    if not RABBITMQ_HOST:
        errors.append("RABBITMQ_HOST is required")
    
    if not RABBITMQ_USERNAME:
        errors.append("RABBITMQ_USERNAME is required")
        
    if not RABBITMQ_PASSWORD:
        errors.append("RABBITMQ_PASSWORD is required")

    if errors:
        raise ValueError("Configuration errors:\n" + "\n".join(f"  - {e}" for e in errors))

# Validate on import
validate_config()