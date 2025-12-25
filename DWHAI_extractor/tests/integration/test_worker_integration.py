import json
from unittest.mock import patch, MagicMock
from ms2_extractor.worker import callback

MOCK_INVOICE_DATA = {
    "invoice_id": "mock_id_123",
    "vendor_name": "Mock Vendor",
    "total_amount_after_vat": 1150.0
}

@patch('ms2_extractor.core.ms2_invoice_extractor.publish_invoice_data')
@patch('ms2_extractor.core.ms2_invoice_extractor._load_xml_content')
def test_callback_integration(mock_load_xml_content, mock_publish_invoice_data):
    """
    Integration test for the worker callback.
    - Mocks file loading to simulate finding an invoice.
    - Mocks the final publish function to verify it's called correctly.
    - Calls the real `callback` and `extract_invoice_data` to test their interaction.
    """
    # Arrange
    mock_channel = MagicMock()
    mock_method = MagicMock(delivery_tag=123)
    email_id = "test_email_123"
    message_body = json.dumps({"email_id": email_id})

    # Simulate finding a valid XML file
    mock_load_xml_content.return_value = "<HDon></HDon>" 

    # Mock the mapping function to return our test data
    with patch('ms2_extractor.core.ms2_invoice_extractor.map_invoice') as mock_map_invoice:
        mock_map_invoice.return_value = MOCK_INVOICE_DATA

        # Act
        # Call the real callback function
        callback(mock_channel, mock_method, None, message_body)

        # Assert
        # 1. Verify that the message was acknowledged
        mock_channel.basic_ack.assert_called_once_with(delivery_tag=mock_method.delivery_tag)

        # 2. Verify that the file content was loaded
        mock_load_xml_content.assert_called_once_with(email_id)
        
        # 3. Verify that the data was mapped
        mock_map_invoice.assert_called_once()

        # 4. Verify that the publish function was called with the correct data
        mock_publish_invoice_data.assert_called_once_with(MOCK_INVOICE_DATA)

@patch('ms2_extractor.core.ms2_invoice_extractor.RabbitMQConnection')
def test_publish_function_uses_rabbitmq(mock_rabbitmq_connection):
    """
    Tests the `publish_invoice_data` function itself.
    - Verifies it initializes a RabbitMQ connection.
    - Verifies it calls the `publish` method on that connection with correct args.
    """
    from ms2_extractor.core.ms2_invoice_extractor import publish_invoice_data

    # Arrange
    mock_channel = MagicMock()
    mock_connection_instance = mock_rabbitmq_connection.return_value
    mock_connection_instance.channel = mock_channel
    
    # Act
    publish_invoice_data(MOCK_INVOICE_DATA)

    # Assert
    mock_rabbitmq_connection.assert_called_once()
    mock_connection_instance.connect.assert_called_once()
    
    expected_body = json.dumps(MOCK_INVOICE_DATA, ensure_ascii=False)
    mock_connection_instance.publish.assert_called_once_with(
        exchange='invoice_exchange',
        routing_key='queue.for_persistence',
        body=expected_body
    )
    mock_connection_instance.close.assert_called_once()
