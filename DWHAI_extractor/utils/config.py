import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# ============= Paths =============
BASE_DIR = Path(__file__).resolve().parent.parent

# ⚠️ CRITICAL: Use SHARED storage directory for all microservices
# MS1 saves attachments here, MS2/MS3 read from here
SHARED_STORAGE_DIR = Path(__file__).resolve().parent.parent.parent / "shared_storage"
ATTACH_DIR = SHARED_STORAGE_DIR / "attachments"

# Local log directory (microservice-specific)
LOG_DIR = BASE_DIR / "logs"

# Create directories if they don't exist
for directory in [ATTACH_DIR, LOG_DIR]:
    directory.mkdir(parents=True, exist_ok=True)

# Convert to string for backward compatibility
ATTACH_DIR = str(ATTACH_DIR)
LOG_DIR = str(LOG_DIR)

# ============= RabbitMQ Settings =============
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USERNAME = os.getenv("RABBITMQ_USERNAME", "guest")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
RABBITMQ_VIRTUAL_HOST = os.getenv("RABBITMQ_VIRTUAL_HOST", "/")

def load_extraction_prompt():
    # This is a placeholder. In a real application, this would load from a file or a database.
    return "Extract the invoice data from the following text."

def get_model():
    # This is a placeholder for a real model loading mechanism.
    class MockModel:
        def generate_content(self, prompt, generation_config):
            class MockResponse:
                def __init__(self, text):
                    self.text = text
            return MockResponse('{"invoice": "data"}')
    return MockModel()

# ============= Batch processing settings =============
BATCH_SIZE = int(os.getenv('BATCH_SIZE', 1)) # Default to 1 for immediate processing if not specified
BATCH_TIMEOUT = int(os.getenv('BATCH_TIMEOUT', 5)) # seconds, applies if batch_size > 1