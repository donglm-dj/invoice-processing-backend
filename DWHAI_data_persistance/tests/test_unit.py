from fastapi.encoders import jsonable_encoder
import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock
from uuid import uuid4
from datetime import datetime, date

from DWHAI_data_persistance.main import app
from DWHAI_data_persistance.core.database import get_db
from DWHAI_data_persistance.api.models import EmailMetadata, Invoice, InvoiceItem

# Mock the database dependency
@pytest.fixture
def mock_db_session():
    return MagicMock()

@pytest.fixture
def client(mock_db_session):
    app.dependency_overrides[get_db] = lambda: mock_db_session
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()

# Mock data
EMAIL_ID = uuid4()
INVOICE_ID = uuid4()
ITEM_ID = uuid4()

mock_email = EmailMetadata(
    email_id=EMAIL_ID,
    subject="Test Email",
    sender="test@example.com",
    received_at=datetime.now(),
    outlook_url="http://outlook.com/test",
    attachments_file="/path/to/attachments",
    processed_status="PROCESSED"
)

mock_invoice_item = InvoiceItem(
    item_id=ITEM_ID,
    invoice_id=INVOICE_ID,
    product_name="Test Product",
    quantity=1,
    unit_price=10.0,
    amount_after_vat=10.0
)

mock_invoice = Invoice(
    invoice_id=INVOICE_ID,
    email_id=EMAIL_ID,
    vendor_name="Test Vendor",
    invoice_number="INV-001",
    issued_date=date.today(),
    total_amount_after_vat=10.0,
    currency_code="USD",
    items=[mock_invoice_item]
)

def test_list_emails(client, mock_db_session):
    mock_db_session.query.return_value.offset.return_value.limit.return_value.all.return_value = [mock_email]
    response = client.get("/api/v1/emails")
    assert response.status_code == 200
    response_json = response.json()
    assert response_json[0]["outlook_url"] == "http://outlook.com/test"
    assert response_json == [jsonable_encoder(mock_email)]

def test_get_email_by_id(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.first.return_value = mock_email
    response = client.get(f"/api/v1/emails/{EMAIL_ID}")
    assert response.status_code == 200
    response_json = response.json()
    assert response_json["outlook_url"] == "http://outlook.com/test"
    assert response_json == jsonable_encoder(mock_email)

def test_get_email_by_id_not_found(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.first.return_value = None
    response = client.get(f"/api/v1/emails/{uuid4()}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Email not found"}

def test_list_invoices(client, mock_db_session):
    mock_db_session.query.return_value.offset.return_value.limit.return_value.all.return_value = [mock_invoice]
    response = client.get("/api/v1/invoices")
    assert response.status_code == 200
    assert response.json() == [jsonable_encoder(mock_invoice)]

def test_get_invoice_by_id(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.first.return_value = mock_invoice
    response = client.get(f"/api/v1/invoices/{INVOICE_ID}")
    assert response.status_code == 200
    assert response.json() == jsonable_encoder(mock_invoice)

def test_get_invoice_by_id_not_found(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.first.return_value = None
    response = client.get(f"/api/v1/invoices/{uuid4()}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Invoice not found"}

def test_list_emails_filter_by_sender(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.offset.return_value.limit.return_value.all.return_value = [mock_email]
    response = client.get("/api/v1/emails?sender=test@example.com")
    assert response.status_code == 200
    assert response.json() == [jsonable_encoder(mock_email)]
    mock_db_session.query.return_value.filter.assert_called_once()

def test_list_emails_filter_by_subject(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.offset.return_value.limit.return_value.all.return_value = [mock_email]
    response = client.get("/api/v1/emails?subject=Test Email")
    assert response.status_code == 200
    assert response.json() == [jsonable_encoder(mock_email)]
    mock_db_session.query.return_value.filter.assert_called_once()

def test_list_emails_filter_by_processed_status(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.offset.return_value.limit.return_value.all.return_value = [mock_email]
    response = client.get("/api/v1/emails?processed_status=PROCESSED")
    assert response.status_code == 200
    assert response.json() == [jsonable_encoder(mock_email)]
    mock_db_session.query.return_value.filter.assert_called_once()

def test_list_invoices_filter_by_vendor_name(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.offset.return_value.limit.return_value.all.return_value = [mock_invoice]
    response = client.get("/api/v1/invoices?vendor_name=Test Vendor")
    assert response.status_code == 200
    assert response.json() == [jsonable_encoder(mock_invoice)]
    mock_db_session.query.return_value.filter.assert_called_once()

def test_list_invoices_filter_by_invoice_number(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.offset.return_value.limit.return_value.all.return_value = [mock_invoice]
    response = client.get("/api/v1/invoices?invoice_number=INV-001")
    assert response.status_code == 200
    assert response.json() == [jsonable_encoder(mock_invoice)]
    mock_db_session.query.return_value.filter.assert_called_once()

def test_list_invoices_filter_by_currency_code(client, mock_db_session):
    mock_db_session.query.return_value.filter.return_value.offset.return_value.limit.return_value.all.return_value = [mock_invoice]
    response = client.get("/api/v1/invoices?currency_code=USD")
    assert response.status_code == 200
    assert response.json() == [jsonable_encoder(mock_invoice)]
    mock_db_session.query.return_value.filter.assert_called_once()


