# test_worker_integration.py
import json
import time
import unittest
import threading
from unittest.mock import MagicMock, patch, call
from ...worker import Worker

class TestWorkerIntegration(unittest.TestCase):

    def setUp(self):
        # Patch các classes
        self.patcher_rabbitmq_class = patch('DWHAI_data_persistance.worker.RabbitMQConnection')
        self.patcher_session_local_class = patch('DWHAI_data_persistance.worker.SessionLocal')
        self.patcher_invoice_repo_class = patch('DWHAI_data_persistance.worker.InvoiceRepository')

        MockRabbitMQConnection = self.patcher_rabbitmq_class.start()
        MockSessionLocal = self.patcher_session_local_class.start()
        MockInvoiceRepository = self.patcher_invoice_repo_class.start()

        self.mock_rabbitmq_conn = MockRabbitMQConnection.return_value
        self.mock_session = MockSessionLocal.return_value
        self.mock_invoice_repo = MockInvoiceRepository.return_value

        # ✅ FIX: Setup mock channel properly
        self.mock_channel = MagicMock()
        self.mock_rabbitmq_conn.channel = self.mock_channel
        self.mock_rabbitmq_conn.connection = MagicMock()
        self.mock_rabbitmq_conn.consume = MagicMock()

        # Create worker
        self.worker = Worker(batch_size=1, batch_timeout=1)

    def tearDown(self):
        self.patcher_rabbitmq_class.stop()
        self.patcher_session_local_class.stop()
        self.patcher_invoice_repo_class.stop()

    def test_consume_and_persist(self):
        """
        Test that worker processes messages and persists them correctly.
        """
        invoice_data = {
            "invoice_id": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11",
            "email_id": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a10",
            "vendor_name": "Test Vendor",
            "invoice_number": "INV-123",
            "issued_date": "2023-01-01",
            "total_amount_after_vat": 100.00,
            "currency_code": "USD",
            "invoice_type": "standard",
            "items": [
                {
                    "product_name": "Test Product",
                    "quantity": 1,
                    "unit_price": 100,
                    "amount_after_vat": 100.00
                }
            ]
        }
        
        # Mock method and body
        mock_method = MagicMock()
        mock_method.delivery_tag = 1
        mock_body = json.dumps(invoice_data).encode('utf-8')
        
        # ✅ FIX: Initialize worker's rabbitmq_conn properly
        self.worker.rabbitmq_conn = self.mock_rabbitmq_conn
        self.worker.invoice_repo = self.mock_invoice_repo
        
        # Call on_message_callback (which will trigger process_batch since batch_size=1)
        self.worker.on_message_callback(
            self.mock_channel,
            mock_method,
            MagicMock(),
            mock_body
        )
        
        # ✅ FIX: Assert on create() method, not insert_invoices_batch()
        # Worker calls create() for each invoice
        self.mock_invoice_repo.create.assert_called_once()
        
        # Verify the call arguments
        call_args = self.mock_invoice_repo.create.call_args
        invoice_base_arg = call_args[0][0]
        items_arg = call_args[0][1]
        
        # Check invoice data (items should be excluded)
        assert invoice_base_arg.vendor_name == "Test Vendor"
        assert invoice_base_arg.invoice_number == "INV-123"
        
        # Check items data
        assert len(items_arg) == 1
        assert items_arg[0].product_name == "Test Product"
        
        # ✅ Assert ACK was called
        self.mock_channel.basic_ack.assert_called_once_with(
            delivery_tag=1,
            multiple=True
        )
        self.mock_channel.basic_nack.assert_not_called()

    def test_consume_and_fail_persist(self):
        """
        Test that worker NACKs messages when persistence fails.
        """
        invoice_data = {
            "invoice_id": "b0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11",
            "email_id": "b0eebc99-9c0b-4ef8-bb6d-6bb9bd380a10",
            "invoice_type": "standard",
            "vendor_name": "Test Vendor",
            "invoice_number": "INV-124",
            "issued_date": "2023-01-01",
            "total_amount_after_vat": 100.00,
            "currency_code": "USD",
            "items": [
                {
                    "product_name": "Failing Item",
                    "quantity": 1,
                    "unit_price": 100,
                    "amount_after_vat": 100.00
                }
            ]
        }
        
        # ✅ FIX: Configure repo.create() to raise exception
        self.mock_invoice_repo.create.side_effect = Exception("Database error")
        
        # Mock method and body
        mock_method = MagicMock()
        mock_method.delivery_tag = 2
        mock_body = json.dumps(invoice_data).encode('utf-8')
        
        # ✅ FIX: Initialize worker's connections
        self.worker.rabbitmq_conn = self.mock_rabbitmq_conn
        self.worker.invoice_repo = self.mock_invoice_repo
        
        # Call callback (exception will be caught inside process_batch)
        self.worker.on_message_callback(
            self.mock_channel,
            mock_method,
            MagicMock(),
            mock_body
        )
        
        # ✅ Verify create was called (and failed)
        self.mock_invoice_repo.create.assert_called_once()
        
        # ✅ Verify NACK was called for the failed message
        self.mock_channel.basic_nack.assert_called_once_with(
            delivery_tag=2,
            requeue=False
        )
        
        # ✅ Verify ACK was NOT called
        self.mock_channel.basic_ack.assert_not_called()


if __name__ == '__main__':
    unittest.main()