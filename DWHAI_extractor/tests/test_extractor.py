import unittest
from unittest.mock import patch, MagicMock
import json
from ms2_extractor.core.ms2_invoice_extractor import extract_invoice_data, publish_invoice_data

class TestInvoiceExtractor(unittest.TestCase):

    @patch('ms2_extractor.core.ms2_invoice_extractor._load_xml_content')
    @patch('ms2_extractor.core.ms2_invoice_extractor.map_invoice')
    @patch('ms2_extractor.core.ms2_invoice_extractor.publish_invoice_data')
    def test_extract_invoice_data_xml_path(self, mock_publish, mock_map_invoice, mock_load_xml):
        # Arrange
        email_id = "test_email"
        mock_load_xml.return_value = "<xml>some content</xml>"
        mock_map_invoice.return_value = {"invoice": "data"}

        # Act
        extract_invoice_data(email_id)

        # Assert
        mock_load_xml.assert_called_once_with(email_id)
        mock_map_invoice.assert_called_once_with("<xml>some content</xml>")
        mock_publish.assert_called_once_with({"invoice": "data"})

    @patch('ms2_extractor.core.ms2_invoice_extractor.RabbitMQConnection')
    def test_publish_invoice_data(self, mock_rabbitmq_connection):
        # Arrange
        invoice_data = {"invoice": "data"}
        mock_instance = MagicMock()
        mock_rabbitmq_connection.return_value = mock_instance

        # Act
        publish_invoice_data(invoice_data)

        # Assert
        mock_rabbitmq_connection.assert_called_once()
        mock_instance.connect.assert_called_once()
        mock_instance.publish.assert_called_once_with(
            exchange='invoice_exchange',
            routing_key='queue.for_persistence',
            body=json.dumps(invoice_data, ensure_ascii=False)
        )
        mock_instance.close.assert_called_once()

if __name__ == '__main__':
    unittest.main()
