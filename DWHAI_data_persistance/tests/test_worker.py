# ms3_data_persistance/tests/test_worker.py
import json
import time
import unittest
from unittest.mock import MagicMock, patch
from DWHAI_data_persistance.worker import Worker, BATCH_SIZE, BATCH_TIMEOUT

class TestWorker(unittest.TestCase):

    def setUp(self):
        """Set up a new worker instance for each test."""
        # Patch the classes that Worker instantiates
        self.patcher_rabbitmq = patch('DWHAI_data_persistance.worker.RabbitMQConnection')
        self.patcher_invoice_repo = patch('DWHAI_data_persistance.worker.InvoiceRepository')
        self.patcher_session_local = patch('DWHAI_data_persistance.worker.SessionLocal')


        self.MockRabbitMQConnection = self.patcher_rabbitmq.start()
        self.MockInvoiceRepository = self.patcher_invoice_repo.start()
        self.MockSessionLocal = self.patcher_session_local.start()

        self.mock_rabbitmq_conn_instance = self.MockRabbitMQConnection.return_value
        self.mock_invoice_repo_instance = self.MockInvoiceRepository.return_value
        self.mock_db_session = self.MockSessionLocal.return_value

        self.worker = Worker(batch_size=BATCH_SIZE, batch_timeout=BATCH_TIMEOUT)
        
        # Ensure the worker's internal attributes point to our mock instances
        self.worker.rabbitmq_conn = self.mock_rabbitmq_conn_instance
        self.worker.invoice_repo = self.mock_invoice_repo_instance

        # Mock the channel and its methods
        self.mock_rabbitmq_conn_instance.channel = MagicMock()
        self.mock_rabbitmq_conn_instance.channel.basic_ack = MagicMock()
        self.mock_rabbitmq_conn_instance.channel.basic_nack = MagicMock()

    def tearDown(self):
        self.patcher_rabbitmq.stop()
        self.patcher_invoice_repo.stop()
        self.patcher_session_local.stop()

    def test_batch_processing_by_size(self):
        """
        Test that the worker processes a batch when BATCH_SIZE is reached.
        """
        for i in range(BATCH_SIZE):
            method = MagicMock()
            method.delivery_tag = i
            invoice_data = {
                'invoice_number': f'INV-{i}',
                'email_id': 'c8c3c3e6-8a4a-4a6c-8229-84e3163b5c33',
                'vendor_name': 'Test Vendor',
                'issued_date': '2025-11-18',
                'currency_code': 'USD',
                'total_amount_after_vat': 100.0,
                'items': []
            }
            body = json.dumps(invoice_data).encode('utf-8')
            self.worker.on_message_callback(self.mock_rabbitmq_conn_instance.channel, method, MagicMock(), body)

        # process_batch should be called automatically when the batch size is reached
        self.assertEqual(self.mock_invoice_repo_instance.create.call_count, BATCH_SIZE)
        self.mock_rabbitmq_conn_instance.channel.basic_ack.assert_called_once_with(delivery_tag=BATCH_SIZE - 1, multiple=True)
        self.assertEqual(len(self.worker.message_buffer), 0)

    def test_batch_processing_by_timeout(self):
        """Test that the worker processes a partial batch when BATCH_TIMEOUT is reached."""
        method = MagicMock()
        method.delivery_tag = 0
        invoice_data = {
            'invoice_number': 'INV-0',
            'email_id': 'c8c3c3e6-8a4a-4a6c-8229-84e3163b5c33',
            'vendor_name': 'Test Vendor',
            'issued_date': '2025-11-18',
            'currency_code': 'USD',
            'total_amount_after_vat': 100.0,
            'items': []
        }
        body = json.dumps(invoice_data).encode('utf-8')
        self.worker.on_message_callback(self.mock_rabbitmq_conn_instance.channel, method, MagicMock(), body)

        # Simulate time passing to trigger timeout
        self.worker.last_processed_time = time.time() - (BATCH_TIMEOUT + 1)

        # Manually call process_batch to simulate timeout processing in the run loop
        self.worker.process_batch()

        self.mock_invoice_repo_instance.create.assert_called_once()
        self.mock_rabbitmq_conn_instance.channel.basic_ack.assert_called_once_with(delivery_tag=0, multiple=True)
        self.assertEqual(len(self.worker.message_buffer), 0)

    def test_batch_processing_failure(self):
        """Test that the worker NACKs messages when processing fails."""
        self.mock_invoice_repo_instance.create.side_effect = Exception("Simulated DB error")

        for i in range(BATCH_SIZE):
            method = MagicMock()
            method.delivery_tag = i
            invoice_data = {
                'invoice_number': f'INV-{i}',
                'email_id': 'c8c3c3e6-8a4a-4a6c-8229-84e3163b5c33',
                'vendor_name': 'Test Vendor',
                'issued_date': '2025-11-18',
                'currency_code': 'USD',
                'total_amount_after_vat': 100.0,
                'items': []
            }
            body = json.dumps(invoice_data).encode('utf-8')
            self.worker.on_message_callback(self.mock_rabbitmq_conn_instance.channel, method, MagicMock(), body)

        # process_batch should be called automatically when the batch size is reached
        self.assertEqual(self.mock_invoice_repo_instance.create.call_count, BATCH_SIZE)
        self.assertEqual(self.mock_rabbitmq_conn_instance.channel.basic_nack.call_count, BATCH_SIZE)
        self.mock_rabbitmq_conn_instance.channel.basic_ack.assert_not_called()
        self.assertEqual(len(self.worker.message_buffer), 0)

if __name__ == '__main__':
    unittest.main()
