import unittest
from unittest.mock import MagicMock, patch
import json
from ms2_extractor.core.ms2_invoice_extractor import publish_invoice_data

class TestExtractorIntegration(unittest.TestCase):

    @patch('ms2_extractor.core.ms2_invoice_extractor.RabbitMQConnection')
    def test_publish_with_mock_connection(self, mock_rabbitmq_connection):
        # Arrange
        invoice_data = {"invoice_id": "12345", "amount": 99.99, "vendor": "Test Vendor"}
        
        # Create a mock instance of the RabbitMQConnection
        mock_rmq_instance = MagicMock()
        mock_rabbitmq_connection.return_value = mock_rmq_instance

        # Act
        publish_invoice_data(invoice_data)

        # Assert
        # Verify that the RabbitMQConnection was initialized
        mock_rabbitmq_connection.assert_called_once()
        
        # Verify that connect was called
        mock_rmq_instance.connect.assert_called_once()
        
        # Verify that publish was called with the correct arguments
        mock_rmq_instance.publish.assert_called_once_with(
            exchange='invoice_exchange',
            routing_key='queue.for_persistence',
            body=json.dumps(invoice_data, ensure_ascii=False)
        )
        
        # Verify that close was called
        mock_rmq_instance.close.assert_called_once()

if __name__ == '__main__':
    unittest.main()