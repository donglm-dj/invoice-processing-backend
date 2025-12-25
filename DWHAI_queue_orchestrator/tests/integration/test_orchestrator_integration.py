import pytest
import pika
import time
from testcontainers.rabbitmq import RabbitMqContainer
from queue_orchestrator.main import QueueOrchestrator
import os

@pytest.fixture(scope="module")
def rabbitmq_container():
    with RabbitMqContainer("rabbitmq:3.12-management") as rabbitmq:
        # Đợi container khởi động hoàn toàn
        time.sleep(3)
        yield rabbitmq

def test_orchestrator_integration(rabbitmq_container):
    """
    Tests that the orchestrator can connect to a real RabbitMQ instance
    and declare the expected topology.
    """
    # Get connection details from the test container
    host = rabbitmq_container.get_container_host_ip()
    port = rabbitmq_container.get_exposed_port(5672)
    
    # FIX: Sử dụng credentials mặc định hoặc thuộc tính đúng
    user = "guest"
    password = "guest"

    # Set environment variables for the orchestrator
    os.environ['RABBITMQ_HOST'] = host
    os.environ['RABBITMQ_PORT'] = str(port)  # Đảm bảo là string
    os.environ['RABBITMQ_USER'] = user
    os.environ['RABBITMQ_PASS'] = password

    # Run the orchestrator
    orchestrator = QueueOrchestrator()
    assert orchestrator.connect() is True
    assert orchestrator.declare_topology() is True
    orchestrator.close()

    # Verify the topology was created correctly
    credentials = pika.PlainCredentials(user, password)
    connection = pika.BlockingConnection(
        pika.ConnectionParameters(host=host, port=int(port), credentials=credentials)
    )
    channel = connection.channel()

    # Verify exchanges
    try:
        channel.exchange_declare(exchange='email_exchange', passive=True)
        channel.exchange_declare(exchange='invoice_exchange', passive=True)
        channel.exchange_declare(exchange='dlx_extraction_exchange', passive=True)
        channel.exchange_declare(exchange='dlx_persistence_exchange', passive=True)
    except pika.exceptions.ChannelClosedByBroker:
        pytest.fail("One or more exchanges were not declared.")

    # Verify queues and their bindings
    try:
        res = channel.queue_declare(queue='queue.for_extraction', passive=True)
        assert res.method.message_count == 0
        
        res = channel.queue_declare(queue='queue.for_persistence', passive=True)
        assert res.method.message_count == 0
        
        res = channel.queue_declare(queue='dlx_extraction_queue', passive=True)
        assert res.method.message_count == 0
        
        res = channel.queue_declare(queue='dlx_persistence_queue', passive=True)
        assert res.method.message_count == 0
    except pika.exceptions.ChannelClosedByBroker:
        pytest.fail("One or more queues were not declared.")

    connection.close()