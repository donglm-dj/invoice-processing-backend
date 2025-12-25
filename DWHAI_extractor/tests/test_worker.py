import json
from unittest.mock import MagicMock, patch
import pytest
from ms2_extractor.worker import callback

@pytest.fixture
def mock_channel():
    """Fixture for a mocked pika channel."""
    return MagicMock()

@pytest.fixture
def mock_method():
    """Fixture for a mocked pika method frame."""
    return MagicMock(delivery_tag=123)

@patch('ms2_extractor.worker.extract_invoice_data')
def test_callback_success(mock_extract_invoice_data, mock_channel, mock_method):
    """
    Tests the callback function with a valid message.
    Verifies that extract_invoice_data is called and the message is acknowledged.
    """
    # Arrange
    email_id = "test_email_123"
    message_body = json.dumps({"email_id": email_id})
    
    # Act
    callback(mock_channel, mock_method, None, message_body)

    # Assert
    mock_extract_invoice_data.assert_called_once_with(email_id)
    mock_channel.basic_ack.assert_called_once_with(delivery_tag=mock_method.delivery_tag)
    mock_channel.basic_nack.assert_not_called()

@patch('ms2_extractor.worker.extract_invoice_data')
def test_callback_missing_email_id(mock_extract_invoice_data, mock_channel, mock_method):
    """
    Tests the callback function with a message missing the 'email_id'.
    Verifies that the message is negatively acknowledged and extract_invoice_data is not called.
    """
    # Arrange
    message_body = json.dumps({"other_key": "some_value"})

    # Act
    callback(mock_channel, mock_method, None, message_body)

    # Assert
    mock_extract_invoice_data.assert_not_called()
    mock_channel.basic_ack.assert_not_called()
    mock_channel.basic_nack.assert_called_once_with(delivery_tag=mock_method.delivery_tag, requeue=False)

@patch('ms2_extractor.worker.extract_invoice_data')
def test_callback_invalid_json(mock_extract_invoice_data, mock_channel, mock_method):
    """
    Tests the callback function with an invalid JSON message.
    Verifies that the message is negatively acknowledged.
    """
    # Arrange
    message_body = "this is not json"

    # Act
    callback(mock_channel, mock_method, None, message_body)

    # Assert
    mock_extract_invoice_data.assert_not_called()
    mock_channel.basic_ack.assert_not_called()
    mock_channel.basic_nack.assert_called_once_with(delivery_tag=mock_method.delivery_tag, requeue=False)

@patch('ms2_extractor.worker.extract_invoice_data')
def test_callback_extraction_fails(mock_extract_invoice_data, mock_channel, mock_method):
    """
    Tests the callback function when the extraction logic raises an exception.
    Verifies that the message is negatively acknowledged.
    """
    # Arrange
    email_id = "test_email_456"
    message_body = json.dumps({"email_id": email_id})
    mock_extract_invoice_data.side_effect = Exception("Extraction failed!")

    # Act
    callback(mock_channel, mock_method, None, message_body)

    # Assert
    mock_extract_invoice_data.assert_called_once_with(email_id)
    mock_channel.basic_ack.assert_not_called()
    mock_channel.basic_nack.assert_called_once_with(delivery_tag=mock_method.delivery_tag, requeue=False)
