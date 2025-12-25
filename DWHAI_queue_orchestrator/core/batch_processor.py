import logging
import time
from typing import List, Callable

import pika.spec

from utils import config

logger = logging.getLogger(__name__)


class BatchProcessor:
    """
    Handles batch processing of messages from a queue.
    """

    def __init__(
        self,
        connection: pika.BlockingConnection,
        queue_name: str,
        process_callback: Callable[[List[pika.spec.Basic.Deliver]], None],
    ):
        """
        Initializes the BatchProcessor.

        :param connection: The Pika blocking connection to RabbitMQ.
        :param queue_name: The name of the queue to consume from.
        :param process_callback: The callback function to process a batch of messages.
        """
        self.connection = connection
        self.channel = self.connection.channel()
        self.queue_name = queue_name
        self.process_callback = process_callback
        self._messages = []
        self._last_message_time = None

    def _add_message(self, method: pika.spec.Basic.Deliver, body: bytes):
        """Adds a message to the internal buffer."""
        self._messages.append((method, body))
        if self._last_message_time is None:
            self._last_message_time = time.time()

    def _process_batch(self):
        """Processes the current batch of messages."""
        if not self._messages:
            return

        try:
            self.process_callback(self._messages)
            # Acknowledge all messages in the batch
            for method, _ in self._messages:
                self.channel.basic_ack(delivery_tag=method.delivery_tag)
        except Exception as e:
            logger.error(f"Error processing batch: {e}", exc_info=True)
            # Reject all messages in the batch
            for method, _ in self._messages:
                self.channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
        finally:
            self._messages = []
            self._last_message_time = None

    def _should_process_batch(self) -> bool:
        """Determines if the current batch should be processed."""
        if not self._messages:
            return False

        batch_size = len(self._messages)
        # Dynamically read config
        if batch_size >= config.QUEUE_BATCH_SIZE:
            return True

        time_since_last_message = time.time() - self._last_message_time
        if batch_size >= config.MIN_BATCH_SIZE and time_since_last_message > config.BATCH_PROCESSING_TIMEOUT / 2:
            return True

        if time_since_last_message > config.BATCH_PROCESSING_TIMEOUT:
            return True

        return False

    def consume_messages(self):
        """Starts consuming messages from the queue and processing them in batches."""
        
        # [FIX] Sử dụng passive=True để không xung đột tham số DLX
        # Vì main.py đã khai báo queue với đầy đủ tham số rồi, ở đây chỉ cần bind vào thôi.
        self.channel.queue_declare(queue=self.queue_name, passive=True)
        
        # QOS can't be changed on the fly without re-creating the channel/consumer
        self.channel.basic_qos(prefetch_count=config.QUEUE_BATCH_SIZE)

        for method, properties, body in self.channel.consume(self.queue_name, inactivity_timeout=1):
            if method:
                self._add_message(method, body)

            if self._should_process_batch():
                self._process_batch()

        # Process any remaining messages after the consumer stops
        self._process_batch()

def example_process_callback(messages: List[pika.spec.Basic.Deliver]):
    """
    Example callback function to process a batch of messages.
    """
    logger.info(f"Processing batch of {len(messages)} messages.")
    for method, body in messages:
        logger.info(f"  - Received message: {body.decode()}")

if __name__ == '__main__':
    # This is an example of how to use the BatchProcessor
    # In the actual application, this would be integrated into the main service entry point.
    from utils.config import RABBITMQ_HOST, RABBITMQ_PORT, RABBITMQ_USERNAME, RABBITMQ_PASSWORD

    logging.basicConfig(level=logging.INFO)

    try:
        credentials = pika.PlainCredentials(RABBITMQ_USERNAME, RABBITMQ_PASSWORD)
        parameters = pika.ConnectionParameters(RABBITMQ_HOST, RABBITMQ_PORT, credentials=credentials)
        connection = pika.BlockingConnection(parameters)

        # Note: When running standalone example, ensure the queue exists first!
        processor = BatchProcessor(
            connection=connection,
            queue_name='queue.for_extraction', # Make sure this queue exists in RabbitMQ
            process_callback=example_process_callback
        )
        processor.consume_messages()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    except Exception as e:
        logger.error(f"An unexpected error occurred: {e}", exc_info=True)