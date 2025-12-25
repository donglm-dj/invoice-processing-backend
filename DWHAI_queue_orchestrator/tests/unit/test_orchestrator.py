import pytest
from unittest.mock import MagicMock, patch
import os
import pika
from queue_orchestrator.main import QueueOrchestrator

@pytest.fixture
def mock_pika_connection():
    """Mocks pika.BlockingConnection and its channel."""
    with patch('queue_orchestrator.main.pika.BlockingConnection') as mock_blocking_connection_class:
        mock_connection_instance = MagicMock()
        mock_blocking_connection_class.return_value = mock_connection_instance
        mock_connection_instance.channel.return_value = MagicMock()
        yield mock_blocking_connection_class

@pytest.fixture
def orchestrator(mock_pika_connection):
    """Provides a QueueOrchestrator instance with mocked pika."""
    return QueueOrchestrator()

def test_orchestrator_init_env_vars():
    """Test that orchestrator initializes with environment variables."""
    # Explicitly set environment variables
    os.environ['RABBITMQ_HOST'] = 'test_host'
    os.environ['RABBITMQ_PORT'] = '1234'
    os.environ['RABBITMQ_USER'] = 'test_user'
    os.environ['RABBITMQ_PASS'] = 'test_pass'
    
    orchestrator = QueueOrchestrator()
    assert orchestrator.RABBITMQ_HOST == 'test_host'
    assert orchestrator.RABBITMQ_PORT == 1234
    assert orchestrator.RABBITMQ_USER == 'test_user'
    assert orchestrator.RABBITMQ_PASS == 'test_pass'

    # Clean up environment variables
    del os.environ['RABBITMQ_HOST']
    del os.environ['RABBITMQ_PORT']
    del os.environ['RABBITMQ_USER']
    del os.environ['RABBITMQ_PASS']

def test_orchestrator_init_defaults():
    """Test that orchestrator initializes with default values if no env vars."""
    # Ensure env vars are not set for this test
    # Use a context manager to temporarily clear and restore os.environ
    with patch.dict(os.environ, {}, clear=True):
        orchestrator = QueueOrchestrator()
        assert orchestrator.RABBITMQ_HOST == 'localhost'
        assert orchestrator.RABBITMQ_PORT == 5672
        assert orchestrator.RABBITMQ_USER == 'guest'
        assert orchestrator.RABBITMQ_PASS == 'guest'

def test_connect_failure(orchestrator, mock_pika_connection):
    """Test connection failure to RabbitMQ."""
    mock_pika_connection.side_effect = pika.exceptions.AMQPConnectionError("Connection refused")
    
    assert orchestrator.connect() is False
    assert mock_pika_connection.call_count == 5
    assert orchestrator.connection is None
    assert orchestrator.channel is None

def test_close_connection(orchestrator, mock_pika_connection):
    """Test closing the RabbitMQ connection."""
    orchestrator.connection = mock_pika_connection.return_value
    orchestrator.connection.is_open = True
    orchestrator.close()
    orchestrator.connection.close.assert_called_once()

def test_declare_topology_not_connected(orchestrator):
    """Test declare_topology when not connected."""
    orchestrator.channel = None
    assert orchestrator.declare_topology() is False

def test_declare_topology_success(orchestrator, mock_pika_connection):
    """Test successful declaration of topology."""
    orchestrator.channel = mock_pika_connection.return_value.channel.return_value
    
    assert orchestrator.declare_topology() is True
    
    channel = orchestrator.channel
    
    # Verify exchange declarations
    channel.exchange_declare.assert_any_call(exchange='email_exchange', exchange_type='topic', durable=True)
    channel.exchange_declare.assert_any_call(exchange='invoice_exchange', exchange_type='topic', durable=True)
    channel.exchange_declare.assert_any_call(exchange='dlx_extraction_exchange', exchange_type='fanout', durable=True)
    channel.exchange_declare.assert_any_call(exchange='dlx_persistence_exchange', exchange_type='fanout', durable=True)
    assert channel.exchange_declare.call_count == 4

    # Verify queue declarations
    channel.queue_declare.assert_any_call(queue='dlx_extraction_queue', durable=True, auto_delete=False)
    channel.queue_declare.assert_any_call(queue='dlx_persistence_queue', durable=True, auto_delete=False)
    channel.queue_declare.assert_any_call(
        queue='queue.for_extraction',
        durable=True,
        auto_delete=False,
        arguments={'x-dead-letter-exchange': 'dlx_extraction_exchange'}
    )
    channel.queue_declare.assert_any_call(
        queue='queue.for_persistence',
        durable=True,
        auto_delete=False,
        arguments={'x-dead-letter-exchange': 'dlx_persistence_exchange'}
    )
    assert channel.queue_declare.call_count == 4

    # Verify queue bindings
    channel.queue_bind.assert_any_call(exchange='email_exchange', queue='queue.for_extraction', routing_key='email.to.extractor')
    channel.queue_bind.assert_any_call(exchange='invoice_exchange', queue='queue.for_persistence', routing_key='invoice.to.persistence')
    channel.queue_bind.assert_any_call(exchange='dlx_extraction_exchange', queue='dlx_extraction_queue', routing_key='#')
    channel.queue_bind.assert_any_call(exchange='dlx_persistence_exchange', queue='dlx_persistence_queue', routing_key='#')
    assert channel.queue_bind.call_count == 4