# ms3_data_persistance/worker.py
import json
import logging
import time
import sys
import os
from datetime import datetime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.config import RABBITMQ_CONSUME_QUEUE, BATCH_SIZE, BATCH_TIMEOUT
from utils.rabbitmq import RabbitMQConnection
from core.database import SessionLocal
from core.repositories import InvoiceRepository, EmailMetadataRepository
from api.models import InvoiceBase, InvoiceItemBase, EmailMetadata
from sqlalchemy.exc import SQLAlchemyError

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class Worker:
    def __init__(self, batch_size=BATCH_SIZE, batch_timeout=BATCH_TIMEOUT):
        self.rabbitmq_conn = None
        self.message_buffer = []
        self.last_processed_time = time.time()
        self.batch_size = batch_size or 10
        self.batch_timeout = batch_timeout or 5

    def process_single_message(self, delivery_tag, body):
        """
        Xử lý 1 message với session riêng biệt
        Returns: (success: bool, error_msg: str or None)
        """
        # Tạo session mới cho mỗi message
        db = SessionLocal()
        
        try:
            # Parse JSON
            if isinstance(body, bytes):
                body = body.decode('utf-8')
            
            invoice_data = json.loads(body)
            
            # Log raw received message
            logger.info(f"[MS3_PERSIST] 📥 Processing message {delivery_tag}")
            
            # Handle double-encoded JSON
            if isinstance(invoice_data, str):
                invoice_data = json.loads(invoice_data)

            # Tách items
            items_data = invoice_data.pop("items", [])
            
            # Log invoice info
            logger.info(f"[MS3_PERSIST] 📩 Invoice: {invoice_data.get('invoice_number', 'N/A')}")
            logger.info(f"[MS3_PERSIST]    Email ID: {invoice_data.get('email_id', 'N/A')[:50]}...")
            logger.info(f"[MS3_PERSIST]    Vendor: {invoice_data.get('vendor_name', 'N/A')}")
            logger.info(f"[MS3_PERSIST]    Items: {len(items_data)}")
            
            # Initialize repositories with this message's session
            email_repo = EmailMetadataRepository(db)
            invoice_repo = InvoiceRepository(db)
            
            # 1. Save Email Metadata FIRST
            try:
                email_metadata_data = {
                    "email_id": invoice_data.get("email_id"),
                    "sender": invoice_data.get("sender", "Unknown"),
                    "subject": invoice_data.get("subject", "No Subject"),
                    "received_at": invoice_data.get("received_at") or datetime.now(),
                    "outlook_url": invoice_data.get("outlook_url"),
                    "attachments_link": invoice_data.get("attachments_link"),
                }
                
                email_metadata = EmailMetadata(**email_metadata_data)
                
                # Check if exists
                existing_email = email_repo.get_by_id(email_metadata.email_id)
                if not existing_email:
                    email_repo.create(email_metadata)
                    logger.info(f"[MS3_PERSIST] ✅ Email metadata saved")
                else:
                    logger.info(f"[MS3_PERSIST] ℹ️  Email metadata already exists")
                    
            except Exception as email_error:
                logger.error(f"[MS3_PERSIST] ❌ Error saving email metadata: {email_error}")
                raise  # Re-raise to trigger rollback

            # 2. Check duplicate invoice_number BEFORE saving
            invoice_number = invoice_data.get('invoice_number')
            if invoice_number:
                existing_invoice = invoice_repo.get_by_invoice_number(invoice_number)
                if existing_invoice:
                    logger.warning(
                        f"[MS3_PERSIST] ⚠️ Duplicate invoice_number detected: {invoice_number}"
                    )
                    logger.warning(
                        f"[MS3_PERSIST]    Existing invoice_id: {existing_invoice.invoice_id}, invoice_number: {existing_invoice.invoice_number}"
                    )
                    logger.warning(
                        f"[MS3_PERSIST]    Skipping this message (already processed)"
                    )
                    # Return success to ACK the message (skip saving but don't send to DLQ)
                    return (True, None)
            
            # 3. Validate & Save Invoice
            invoice_base = InvoiceBase(**invoice_data)
            invoice_items_base = [InvoiceItemBase(**item) for item in items_data]
            
            invoice_repo.create(invoice_base, invoice_items_base)
            
            # Commit transaction
            db.commit()
            
            logger.info(f"[MS3_PERSIST] ✅ Message {delivery_tag} saved successfully")
            return (True, None)
            
        except Exception as e:
            # Rollback on any error
            db.rollback()
            error_msg = str(e)
            logger.error(f"[MS3_PERSIST] ❌ Error processing msg {delivery_tag}: {error_msg}")
            return (False, error_msg)
            
        finally:
            # Always close session
            db.close()

    def process_message_batch(self):
        """Xử lý danh sách tin nhắn trong buffer"""
        if not self.message_buffer:
            return

        logger.info(f"[MS3_PERSIST] 📦 Processing batch of {len(self.message_buffer)} messages...")
        
        processed_tags = []
        failed_tags = []

        for msg in self.message_buffer:
            delivery_tag = msg['delivery_tag']
            body = msg['body']
            
            # Process with isolated session
            success, error = self.process_single_message(delivery_tag, body)
            
            if success:
                processed_tags.append(delivery_tag)
            else:
                failed_tags.append(delivery_tag)

        # ACK successful messages
        if processed_tags:
            for tag in processed_tags:
                try:
                    self.rabbitmq_conn.channel.basic_ack(delivery_tag=tag)
                except Exception as e:
                    logger.error(f"Error ACKing tag {tag}: {e}")
            logger.info(f"[MS3_PERSIST] ✅ ACKed {len(processed_tags)} messages.")

        # NACK failed messages (send to DLQ)
        if failed_tags:
            for tag in failed_tags:
                try:
                    self.rabbitmq_conn.channel.basic_nack(delivery_tag=tag, requeue=False)
                except Exception as e:
                    logger.error(f"Error NACKing tag {tag}: {e}")
            logger.warning(f"[MS3_PERSIST] ⚠️  NACKed {len(failed_tags)} messages (sent to DLQ).")
        
        # Reset buffer
        self.message_buffer.clear()
        self.last_processed_time = time.time()

    def on_message_callback(self, ch, method, properties, body):
        """Callback khi nhận tin nhắn"""
        self.message_buffer.append({
            'delivery_tag': method.delivery_tag, 
            'body': body
        })
        
        # Process if batch is full
        if len(self.message_buffer) >= self.batch_size:
            self.process_message_batch()

    def run(self):
        logger.info(f"[MS3_PERSIST] 🚀 Worker starting... Queue: {RABBITMQ_CONSUME_QUEUE}")
        
        try:
            # Connect RabbitMQ
            self.rabbitmq_conn = RabbitMQConnection()
            self.rabbitmq_conn.connect()
            
            # Ensure queue exists
            self.rabbitmq_conn.ensure_queue_exists(RABBITMQ_CONSUME_QUEUE)
            
            # Set QoS
            self.rabbitmq_conn.channel.basic_qos(prefetch_count=self.batch_size)
            
            # Register consumer
            self.rabbitmq_conn.channel.basic_consume(
                queue=RABBITMQ_CONSUME_QUEUE, 
                on_message_callback=self.on_message_callback,
                auto_ack=False
            )
            
            logger.info("[MS3_PERSIST] 👂 Worker is listening for messages...")

            # Main loop
            while True:
                # Process RabbitMQ events
                self.rabbitmq_conn.connection.process_data_events(time_limit=1)
                
                # Check timeout for partial batch
                if self.message_buffer and (time.time() - self.last_processed_time) >= self.batch_timeout:
                    logger.info("[MS3_PERSIST] ⏰ Batch timeout reached. Processing partial batch.")
                    self.process_message_batch()

        except KeyboardInterrupt:
            logger.info("[MS3_PERSIST] 🛑 Worker stopping...")
            self.process_message_batch()  # Process remaining messages
        except Exception as e:
            logger.error(f"[MS3_PERSIST] 💥 Critical worker error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            if self.rabbitmq_conn:
                self.rabbitmq_conn.close()
            logger.info("[MS3_PERSIST] 👋 Worker shutdown complete.")

def main():
    # Wait for services to start
    time.sleep(5)
    worker = Worker()
    worker.run()

if __name__ == "__main__":
    main()