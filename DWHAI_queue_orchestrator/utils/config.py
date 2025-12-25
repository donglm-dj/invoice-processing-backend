import os
from dotenv import load_dotenv


# Load environment variables from .env file
load_dotenv()

RABBITMQ_HOST = os.getenv('RABBITMQ_HOST')
RABBITMQ_PORT = int(os.getenv('RABBITMQ_PORT', 5672))
RABBITMQ_USERNAME = os.getenv('RABBITMQ_USERNAME')
RABBITMQ_PASSWORD = os.getenv('RABBITMQ_PASSWORD')
RABBITMQ_VIRTUAL_HOST = os.getenv('RABBITMQ_VIRTUAL_HOST', '/')

# Batch processing configuration
QUEUE_BATCH_SIZE = int(os.getenv('QUEUE_BATCH_SIZE', 1))
MIN_BATCH_SIZE = int(os.getenv('MIN_BATCH_SIZE', 1))
MAX_BATCH_SIZE = int(os.getenv('MAX_BATCH_SIZE', 1))
BATCH_PROCESSING_TIMEOUT = int(os.getenv('BATCH_PROCESSING_TIMEOUT', 60)) # in seconds