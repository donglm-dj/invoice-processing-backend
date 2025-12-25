import unittest
import pika
import time
import threading
from testcontainers.rabbitmq import RabbitMqContainer

from queue_orchestrator.core.batch_processor import BatchProcessor
from queue_orchestrator.utils import config

class TestBatchProcessingIntegration(unittest.TestCase):

    def test_batch_processing_with_real_rabbitmq(self):
        with RabbitMqContainer("rabbitmq:3.13-management") as rabbitmq_container:
            # Get connection details from the container
            host = rabbitmq_container.get_container_host_ip()
            port = rabbitmq_container.get_exposed_port(5672)
            username = rabbitmq_container.username  # Usually "guest"
            password = rabbitmq_container.password  # Usually "guest"

            # Override config for the test
            config.RABBITMQ_HOST = host
            config.RABBITMQ_PORT = int(port)
            config.RABBITMQ_USERNAME = username
            config.RABBITMQ_PASSWORD = password
            config.QUEUE_BATCH_SIZE = 5
            config.MIN_BATCH_SIZE = 2
            config.BATCH_PROCESSING_TIMEOUT = 3

            processed_messages = []
            processing_complete = threading.Event()
            
            def test_process_callback(messages):
                nonlocal processed_messages
                processed_messages.extend(messages)
                # Signal when we've processed all expected messages
                if len(processed_messages) >= 7:
                    processing_complete.set()

            # Wait for RabbitMQ to be ready
            time.sleep(2)

            credentials = pika.PlainCredentials(username, password)
            connection = pika.BlockingConnection(
                pika.ConnectionParameters(host, int(port), '/', credentials)
            )
            channel = connection.channel()

            queue_name = 'test_integration_queue'
            channel.queue_declare(queue=queue_name, durable=True)

            # Publish some messages
            for i in range(7):
                channel.basic_publish(
                    exchange='',
                    routing_key=queue_name,
                    body=f'message {i}',
                    properties=pika.BasicProperties(delivery_mode=2)  # Make message persistent
                )

            channel.close()

            processor = BatchProcessor(
                connection=connection,
                queue_name=queue_name,
                process_callback=test_process_callback
            )

            # Run the consumer in a thread so we can stop it
            consumer_thread = threading.Thread(target=processor.consume_messages, daemon=True)
            consumer_thread.start()

            # Wait for first batch (5 messages) to be processed
            time.sleep(5)

            # The first batch of 5 should be processed
            self.assertGreaterEqual(len(processed_messages), 5, 
                                   f"Expected at least 5 messages, got {len(processed_messages)}")

            # Wait for the timeout to trigger processing of remaining 2 messages
            # Or wait for the processing_complete event
            processing_complete.wait(timeout=config.BATCH_PROCESSING_TIMEOUT + 3)

            # Stop the processor gracefully
            try:
                processor.stop()  # If your BatchProcessor has a stop method
            except AttributeError:
                connection.close()

            consumer_thread.join(timeout=2)

            # All 7 messages should be processed
            self.assertEqual(len(processed_messages), 7,
                           f"Expected 7 messages, got {len(processed_messages)}: {processed_messages}")


if __name__ == '__main__':
    unittest.main()