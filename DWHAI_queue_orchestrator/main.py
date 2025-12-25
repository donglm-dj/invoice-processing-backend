import os
import pika
import time
import logging
from dotenv import load_dotenv
from utils.config import RABBITMQ_HOST, RABBITMQ_PORT, RABBITMQ_USERNAME, RABBITMQ_PASSWORD


# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

class QueueOrchestrator:
    def __init__(self):
        self.RABBITMQ_HOST = RABBITMQ_HOST
        self.RABBITMQ_PORT = int(RABBITMQ_PORT)
        self.RABBITMQ_USER = RABBITMQ_USERNAME 
        self.RABBITMQ_PASS = RABBITMQ_PASSWORD 
        self.connection = None
        self.channel = None

    def connect(self):
        """Establishes a connection to RabbitMQ with retry logic."""
        max_retries = 5
        retry_delay = 10
        for attempt in range(max_retries):
            try:
                credentials = pika.PlainCredentials(self.RABBITMQ_USER, self.RABBITMQ_PASS)
                parameters = pika.ConnectionParameters(
                    host=self.RABBITMQ_HOST,
                    port=self.RABBITMQ_PORT,
                    credentials=credentials,
                    heartbeat=600,
                    blocked_connection_timeout=300
                )
                self.connection = pika.BlockingConnection(parameters)
                self.channel = self.connection.channel()
                logging.info("Successfully connected to RabbitMQ.")
                return True
            except pika.exceptions.AMQPConnectionError as e:
                logging.error(f"Failed to connect to RabbitMQ (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    logging.info(f"Retrying in {retry_delay} seconds...")
                    time.sleep(retry_delay)
                else:
                    logging.error("Max retries reached. Could not connect to RabbitMQ.")
                    self.connection = None
                    self.channel = None
                    return False
        return False

    def close(self):
        """Closes the connection to RabbitMQ."""
        if self.connection and self.connection.is_open:
            self.connection.close()
            logging.info("RabbitMQ connection closed.")

    def declare_topology(self):
        """Declares exchanges, queues, and bindings."""
        if not self.channel:
            logging.error("Cannot declare topology: Not connected to RabbitMQ.")
            return False
        
        # AC 3: Declare email_exchange and invoice_exchange
        self.channel.exchange_declare(exchange='email_exchange', exchange_type='topic', durable=True)
        self.channel.exchange_declare(exchange='invoice_exchange', exchange_type='topic', durable=True)
        logging.info("Exchanges 'email_exchange' and 'invoice_exchange' declared.")

        # AC 7: Declare dead-letter queues and bind them as per NFR9
        # NFR9: If an invoice in a batch fails validation or insertion, ms3_data_persistance MUST move it to a dead-letter queue (`dlx_persistence`)
        # This implies a DLX for queue.for_extraction as well for completeness.
        
        # Declare DLX for extraction queue
        self.channel.exchange_declare(exchange='dlx_extraction_exchange', exchange_type='fanout', durable=True)
        self.channel.queue_declare(queue='dlx_extraction_queue', durable=True, auto_delete=False)
        self.channel.queue_bind(exchange='dlx_extraction_exchange', queue='dlx_extraction_queue', routing_key='#')
        logging.info("DLX 'dlx_extraction_exchange' and queue 'dlx_extraction_queue' declared and bound.")

        # Declare DLX for persistence queue
        self.channel.exchange_declare(exchange='dlx_persistence_exchange', exchange_type='fanout', durable=True)
        self.channel.queue_declare(queue='dlx_persistence_queue', durable=True, auto_delete=False)
        self.channel.queue_bind(exchange='dlx_persistence_exchange', queue='dlx_persistence_queue', routing_key='#')
        logging.info("DLX 'dlx_persistence_exchange' and queue 'dlx_persistence_queue' declared and bound.")

        # AC 4: Declare queue.for_extraction and queue.for_persistence with DLX
        # AC 8: All declared queues and exchanges are durable and not auto-delete (NFR2)
        self.channel.queue_declare(
            queue='queue.for_extraction',
            durable=True,
            auto_delete=False,
            arguments={'x-dead-letter-exchange': 'dlx_extraction_exchange'}
        )
        self.channel.queue_declare(
            queue='queue.for_persistence',
            durable=True,
            auto_delete=False,
            arguments={'x-dead-letter-exchange': 'dlx_persistence_exchange'}
        )
        logging.info("Queues 'queue.for_extraction' and 'queue.for_persistence' declared with dead-letter exchange arguments.")

        # AC 5: Bind queue.for_extraction to email_exchange with routing key email.to.extractor
        self.channel.queue_bind(exchange='email_exchange', queue='queue.for_extraction', routing_key='email.to.extractor')
        logging.info("Queue 'queue.for_extraction' bound to 'email_exchange' with routing key 'email.to.extractor'.")

        # AC 6: Bind queue.for_persistence to invoice_exchange with routing key invoice.to.persistence
        self.channel.queue_bind(exchange='invoice_exchange', queue='queue.for_persistence', routing_key='invoice.to.persistence')
        logging.info("Queue 'queue.for_persistence' bound to 'invoice_exchange' with routing key 'invoice.to.persistence'.")
        
        return True

from core.batch_processor import BatchProcessor
from utils import config
from utils.config_watcher import ConfigWatcher, reload_config

        
def create_ready_file(file_path=".orchestrator_ready"):
    try:
        with open(file_path, "w") as f:
            f.write("ready")
        logging.info(f"Readiness file '{file_path}' created.")
    except IOError as e:
        logging.error(f"Failed to create readiness file '{file_path}': {e}")

def process_invoices_callback(messages: list):
    """
    Callback function to process a batch of messages.
    This is a placeholder and should be implemented with the actual processing logic.
    """
    logging.info(f"Processing batch of {len(messages)} messages.")
    for method, body in messages:
        logging.info(f"  - Received message: {body.decode()}")

def main():
    # In a K8s environment, the path would be something like /etc/config
    # For local dev, we watch the project root for changes to .env
    config_file_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    watcher = ConfigWatcher(config_file_path, reload_config)
    watcher.start()

    orchestrator = QueueOrchestrator()
    if orchestrator.connect():
        if orchestrator.declare_topology():
            create_ready_file()
            # Queue Orchestrator's job is ONLY to declare topology
            # It should NOT consume messages - that's the worker's job
            logging.info("✅ Queue topology declared successfully")
            logging.info("📡 Queue Orchestrator is now running in monitor mode...")
            logging.info("   Workers (MS2, MS3) will consume from their respective queues")
            
            try:
                # Keep the process alive to maintain the connection
                # and allow config watcher to work
                import time
                while True:
                    time.sleep(60)
            except KeyboardInterrupt:
                logging.info("Shutting down Queue Orchestrator...")
            finally:
                orchestrator.close()
                watcher.stop()
    else:
        logging.error("Orchestrator could not connect to RabbitMQ. Exiting.")

if __name__ == "__main__":
    main()