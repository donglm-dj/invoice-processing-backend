from datetime import date, datetime
from typing import List, Optional
from uuid import UUID
from pydantic import BaseModel, Field

class EmailMetadata(BaseModel):
    """Email metadata model"""
    email_id: str
    subject: str
    sender: str
    received_at: datetime
    outlook_url: Optional[str] = None
    attachments_link: Optional[str] = None
    
    class Config:
        from_attributes = True

class InvoiceItemBase(BaseModel):
    line_number: int  # FIX: Thêm line_number
    product_code: Optional[str] = None
    product_name: str
    unit_name: Optional[str] = None
    quantity: int
    unit_price: float
    amount_before_vat: Optional[float] = None
    vat_rate: Optional[float] = None
    vat_amount: Optional[float] = None
    amount_after_vat: float
    promotion_flag: Optional[bool] = False

class InvoiceItem(InvoiceItemBase):
    invoice_item_id: UUID
    invoice_id: UUID

    class Config:
        from_attributes = True

class InvoiceBase(BaseModel):
    email_id: Optional[str] = None
    invoice_type: Optional[str] = None
    vendor_tax_code: Optional[str] = None
    vendor_name: str
    vendor_address: Optional[str] = None
    buyer_tax_code: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_address: Optional[str] = None
    invoice_number: str
    template_code: Optional[str] = None
    invoice_series: Optional[str] = None
    issued_date: date
    received_at: Optional[datetime] = None
    currency_code: str
    total_amount_before_vat: Optional[float] = None
    total_vat_amount: Optional[float] = None
    total_amount_after_vat: float
    vat_rate_summary: Optional[dict] = None

class Invoice(InvoiceBase):
    invoice_id: UUID
    items: List[InvoiceItem] = []

    class Config:
        from_attributes = True