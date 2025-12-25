from sqlalchemy import Column, String, DateTime, Date, Integer, Numeric, Boolean, ForeignKey, ForeignKeyConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from core.database import Base
import uuid

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.config import DATABASE_SCHEMA

class EmailMetadataDB(Base):
    __tablename__ = "email_metadata"
    __table_args__ = {'schema': DATABASE_SCHEMA}
    
    email_id = Column(String(500), primary_key=True)
    subject = Column(String(500), nullable=False)
    sender = Column(String(255), nullable=False)
    received_at = Column(DateTime(timezone=False), nullable=False)
    outlook_url = Column(String(1000))
    attachments_link = Column(String(1000))
    
    invoices = relationship("InvoiceDB", back_populates="email")

class InvoiceDB(Base):
    __tablename__ = "fact_invoice_header"
    
    invoice_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email_id = Column(String(500), nullable=False)
    invoice_type = Column(String(100))
    vendor_tax_code = Column(String(50))
    vendor_name = Column(String(255), nullable=False)
    vendor_address = Column(String)
    buyer_tax_code = Column(String(50))
    buyer_name = Column(String(255))
    buyer_address = Column(String)
    invoice_number = Column(String(100), nullable=False)
    template_code = Column(String(50))
    invoice_series = Column(String(50))
    issued_date = Column(Date, nullable=False)
    received_at = Column(DateTime(timezone=False))
    currency_code = Column(String(10), nullable=False)
    total_amount_before_vat = Column(Numeric(19, 4))
    total_vat_amount = Column(Numeric(19, 4))
    total_amount_after_vat = Column(Numeric(19, 4), nullable=False)
    vat_rate_summary = Column(JSONB)
    
    __table_args__ = (
        ForeignKeyConstraint(
            ['email_id'],
            [f'{DATABASE_SCHEMA}.email_metadata.email_id'],
            name='fk_fact_invoice_email_metadata'
        ),
        {'schema': DATABASE_SCHEMA}
    )
    
    email = relationship("EmailMetadataDB", back_populates="invoices")
    items = relationship("InvoiceItemDB", back_populates="invoice", cascade="all, delete-orphan")

class InvoiceItemDB(Base):
    __tablename__ = "fact_invoice_items"
    
    invoice_item_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_id = Column(UUID(as_uuid=True), nullable=False)
    line_number = Column(Integer, nullable=False)
    product_code = Column(String(100))
    product_name = Column(String(500), nullable=False)
    unit_name = Column(String(50))
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Numeric(19, 4), nullable=False)
    amount_before_vat = Column(Numeric(19, 4))
    vat_rate = Column(Numeric(5, 2))
    vat_amount = Column(Numeric(19, 4))
    amount_after_vat = Column(Numeric(19, 4), nullable=False)
    promotion_flag = Column(Boolean, default=False)
    
    __table_args__ = (
        ForeignKeyConstraint(
            ['invoice_id'],
            [f'{DATABASE_SCHEMA}.fact_invoice_header.invoice_id'],
            name='fk_item_invoice'
        ),
        {'schema': DATABASE_SCHEMA}
    )
    
    invoice = relationship("InvoiceDB", back_populates="items")