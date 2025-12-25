import unittest
from unittest.mock import MagicMock, patch
import time

from queue_orchestrator.core.batch_processor import BatchProcessor

class TestBatchProcessor(unittest.TestCase):

    def setUp(self):
        self.mock_connection = MagicMock()
        self.mock_channel = MagicMock()
        self.mock_connection.channel.return_value = self.mock_channel
        self.mock_process_callback = MagicMock()

    def create_message(self, delivery_tag, body):
        method = MagicMock()
        method.delivery_tag = delivery_tag
        return (method, None, body.encode())

    @patch('queue_orchestrator.core.batch_processor.config')
    def test_full_batch_processing(self, mock_config):
        mock_config.QUEUE_BATCH_SIZE = 3
        mock_config.MIN_BATCH_SIZE = 2
        mock_config.BATCH_PROCESSING_TIMEOUT = 10

        messages = [
            self.create_message(1, 'msg1'),
            self.create_message(2, 'msg2'),
            self.create_message(3, 'msg3'),
        ]
        self.mock_channel.consume.return_value = iter(messages)

        processor = BatchProcessor(self.mock_connection, 'test_queue', self.mock_process_callback)
        processor.consume_messages()

        self.mock_process_callback.assert_called_once()
        self.assertEqual(len(self.mock_process_callback.call_args[0][0]), 3)
        self.mock_channel.basic_ack.assert_any_call(delivery_tag=1)
        self.mock_channel.basic_ack.assert_any_call(delivery_tag=2)
        self.mock_channel.basic_ack.assert_any_call(delivery_tag=3)

    @patch('queue_orchestrator.core.batch_processor.config')
    @patch('time.time')
    def test_partial_batch_processing_on_timeout(self, mock_time, mock_config):
        mock_config.QUEUE_BATCH_SIZE = 5
        mock_config.MIN_BATCH_SIZE = 2
        mock_config.BATCH_PROCESSING_TIMEOUT = 5

        # Simulate time passing
        mock_time.side_effect = [10, 10, 16] # First message at t=10, timeout check at t=16

        messages = [
            self.create_message(1, 'msg1'),
            self.create_message(2, 'msg2'),
        ]
        # Add a (None, None, None) to simulate inactivity timeout from pika
        self.mock_channel.consume.return_value = iter(messages + [(None, None, None)])

        processor = BatchProcessor(self.mock_connection, 'test_queue', self.mock_process_callback)
        processor.consume_messages()

        self.mock_process_callback.assert_called_once()
        self.assertEqual(len(self.mock_process_callback.call_args[0][0]), 2)
        self.mock_channel.basic_ack.assert_any_call(delivery_tag=1)
        self.mock_channel.basic_ack.assert_any_call(delivery_tag=2)

    @patch('queue_orchestrator.core.batch_processor.config')
    @patch('time.time')
    def test_min_batch_size_processing(self, mock_time, mock_config):
        mock_config.QUEUE_BATCH_SIZE = 5
        mock_config.MIN_BATCH_SIZE = 2
        mock_config.BATCH_PROCESSING_TIMEOUT = 10

        # First message at t=10, second at t=10, check at t=16 (timeout/2 is 5)
        mock_time.side_effect = [10, 10, 16] 

        messages = [
            self.create_message(1, 'msg1'),
            self.create_message(2, 'msg2'),
        ]
        self.mock_channel.consume.return_value = iter(messages + [(None, None, None)])

        processor = BatchProcessor(self.mock_connection, 'test_queue', self.mock_process_callback)
        processor.consume_messages()

        self.mock_process_callback.assert_called_once()
        self.assertEqual(len(self.mock_process_callback.call_args[0][0]), 2)

    @patch('queue_orchestrator.core.batch_processor.config')
    def test_processing_failure(self, mock_config):
        mock_config.QUEUE_BATCH_SIZE = 3
        mock_config.MIN_BATCH_SIZE = 2
        mock_config.BATCH_PROCESSING_TIMEOUT = 10
        self.mock_process_callback.side_effect = Exception("Processing failed")

        messages = [
            self.create_message(1, 'msg1'),
            self.create_message(2, 'msg2'),
        ]
        self.mock_channel.consume.return_value = iter(messages + [(None, None, None)])

        processor = BatchProcessor(self.mock_connection, 'test_queue', self.mock_process_callback)
        processor.consume_messages()

        self.mock_process_callback.assert_called_once()
        self.mock_channel.basic_nack.assert_any_call(delivery_tag=1, requeue=True)
        self.mock_channel.basic_nack.assert_any_call(delivery_tag=2, requeue=True)
        self.mock_channel.basic_ack.assert_not_called()

if __name__ == '__main__':
    unittest.main()
