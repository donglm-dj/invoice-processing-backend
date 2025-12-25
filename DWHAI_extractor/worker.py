import json
import pika
import time
import logging
from utils.rabbitmq import RabbitMQConnection
from core.ms2_invoice_extractor import extract_invoice_data
from utils.config import BATCH_SIZE, BATCH_TIMEOUT

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class Worker:
    def __init__(self, batch_size=BATCH_SIZE, batch_timeout=BATCH_TIMEOUT):
        self.rabbitmq_conn = None
        self.message_buffer = []
        self.last_processed_time = time.time()
        self.batch_size = batch_size
        self.batch_timeout = batch_timeout

    def process_batch(self):
        if not self.message_buffer:
            return

        logger.info(f"Processing batch of {len(self.message_buffer)} messages.")
        
        processed_delivery_tags = []
        for msg in self.message_buffer:
            try:
                message = json.loads(msg['body'])
                email_id = message.get("email_id")

                if not email_id:
                    logger.warning(f"[MS2_EXTRACT] ❌ Error: 'email_id' not found in message (delivery tag: {msg['delivery_tag']}). NACKing message.")
                    self.rabbitmq_conn.channel.basic_nack(delivery_tag=msg['delivery_tag'], requeue=False)
                    continue

                # Log received message from MS1
                message_json = json.dumps(message, indent=2, ensure_ascii=False)
                logger.info(f"[MS2_EXTRACT] 📥 Received from queue.for_extraction:")
                logger.info(f"[MS2_EXTRACT] {message_json}")

                logger.info(f"[MS2_EXTRACT] 📄 Extracting Email ID: {email_id[:8]}...")
                logger.info(f"[MS2_EXTRACT]    Subject: {message.get('subject', 'N/A')}")
                # Call the extraction logic with full email metadata
                extracted_invoices = extract_invoice_data(email_id, email_metadata=message)
                
                if extracted_invoices:
                    invoice_count = len(extracted_invoices)
                    logger.info(f"[MS2_EXTRACT] ✅ Email {email_id[:8]}... extracted {invoice_count} invoice(s) & sent to queue.for_persistence")
                else:
                    logger.warning(f"[MS2_EXTRACT] ⚠️ Email {email_id[:8]}... no invoices extracted")

                processed_delivery_tags.append(msg['delivery_tag'])
                
            except json.JSONDecodeError:
                logger.error(f"[MS2_EXTRACT] ❌ Failed to decode message body as JSON (delivery tag: {msg['delivery_tag']}). NACKing message.")
                self.rabbitmq_conn.channel.basic_nack(delivery_tag=msg['delivery_tag'], requeue=False)
            except Exception as e:
                logger.error(f"[MS2_EXTRACT] ❌ Error processing message (delivery tag: {msg['delivery_tag']}): {e}. NACKing message.")
                self.rabbitmq_conn.channel.basic_nack(delivery_tag=msg['delivery_tag'], requeue=False)

        if processed_delivery_tags:
            # Acknowledge all successfully processed messages in the batch
            last_delivery_tag = processed_delivery_tags[-1]
            self.rabbitmq_conn.channel.basic_ack(delivery_tag=last_delivery_tag, multiple=True)
            logger.info(f"Successfully processed and ACKed batch up to delivery tag {last_delivery_tag}.")
        
        self.message_buffer.clear()
        self.last_processed_time = time.time()

    def on_message_callback(self, ch, method, properties, body):
        self.message_buffer.append({'delivery_tag': method.delivery_tag, 'body': body})
        if len(self.message_buffer) >= self.batch_size:
            try:
                self.process_batch()
            except Exception as e:
                logger.error(f"Error during batch processing in on_message_callback: {e}")
                if self.message_buffer:
                    last_delivery_tag = self.message_buffer[-1]['delivery_tag']
                    self.rabbitmq_conn.channel.basic_nack(delivery_tag=last_delivery_tag, multiple=True, requeue=False)
                self.message_buffer.clear()

    def run(self):
        try:
            self.rabbitmq_conn = RabbitMQConnection()
            self.rabbitmq_conn.connect()

            queue_name = 'queue.for_extraction'
            
            logger.info(f"[*] Waiting for messages on queue '{queue_name}'. To exit press CTRL+C")
            
            self.rabbitmq_conn.consume(queue_name, self.on_message_callback, prefetch_count=self.batch_size)

            # Main loop to handle timeouts
            while True:
                self.rabbitmq_conn.connection.process_data_events(time_limit=1)
                if self.message_buffer and (time.time() - self.last_processed_time) >= self.batch_timeout:
                    logger.info("Batch timeout reached. Processing partial batch.")
                    self.process_batch()

        except pika.exceptions.AMQPConnectionError as e:
            logger.error(f"Error: Could not connect to RabbitMQ: {e}")
        except KeyboardInterrupt:
            logger.info("Interrupted by user. Shutting down.")
            self.process_batch() # Process any remaining messages before exiting
        finally:
            if self.rabbitmq_conn:
                self.rabbitmq_conn.close()
            logger.info("Connection closed. Exiting.")

def main():
    """Main function to start the worker."""
    worker = Worker()
    worker.run()

if __name__ == "__main__":
    main()
