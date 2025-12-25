import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Dict, Optional

from app.schemas.base import BaseSchema


class SchemaGoodReceiptHeaderCreate(BaseSchema):
    """Schema for creating main GR Header record"""

    material_document_number: str
    fiscal_year: int
    document_date: date
    posting_date: date
    entry_date: date
    entry_time: time
    document_type: Optional[str] = None
    reference: Optional[str] = None
    header_text: Optional[str] = None
    created_by_user: str

    # Calculated fields
    total_quantity: Optional[Decimal] = Decimal("0.000")
    total_amount: Optional[Decimal] = Decimal("0.00")
    items_count: Optional[int] = 0

    class Config:
        from_attributes = True


class SchemaGoodReceiptItemCreate(BaseSchema):
    """Schema for creating main GR Item record"""

    material_document_number: str
    fiscal_year: int
    item_number: str
    movement_type: str
    auto_item_flag: Optional[str] = None
    document_posting_type: Optional[str] = None
    document_is_cancelled: Optional[bool] = None
    material_number: str
    plant: Optional[str] = None
    storage_location: Optional[str] = None
    batch_number: Optional[str] = None
    stock_type: Optional[str] = None
    special_stock_indicator: Optional[str] = None
    debit_credit_indicator: Optional[str] = None
    vendor_code: Optional[str] = None
    customer_code: Optional[str] = None
    sales_order_number: Optional[str] = None
    sales_order_item: Optional[str] = None
    purchase_order_number: Optional[str] = None
    purchase_order_item: Optional[str] = None
    quantity: Optional[Decimal] = Decimal("0.000")
    base_unit: Optional[str] = None
    entry_quantity: Optional[Decimal] = Decimal("0.000")
    entry_unit: Optional[str] = None
    po_price_quantity: Optional[Decimal] = Decimal("0.000")
    po_price_unit: Optional[str] = None
    currency: Optional[str] = None
    amount_local_currency: Optional[Decimal] = Decimal("0.00")

    reference_document_number: Optional[str] = None
    reference_item: Optional[str] = None
    reference_document_fiscal_year: Optional[int] = None

    reversed_material_document: Optional[str] = None
    reversed_material_doc_item: Optional[str] = None
    reversed_document_fiscal_year: Optional[int] = None

    order_number: Optional[str] = None
    receiving_material: Optional[str] = None
    receiving_plant: Optional[str] = None
    receiving_storage_location: Optional[str] = None
    receiving_batch: Optional[str] = None
    movement_indicator: Optional[str] = None

    class Config:
        from_attributes = True


class SchemaGoodReceiptHeaderResponse(BaseSchema):
    """Schema for GR Header response"""

    gr_id: uuid.UUID
    material_document_number: str
    fiscal_year: int
    document_date: date
    posting_date: date
    entry_date: date
    entry_time: time
    document_type: Optional[str] = None
    reference: Optional[str] = None
    header_text: Optional[str] = None
    created_by_user: str

    # Calculated fields
    total_quantity: Decimal
    total_amount: Decimal
    items_count: int

    # Status fields
    overall_status: str
    processing_status: str

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    sync_timestamp: datetime

    class Config:
        from_attributes = True


class SchemaGoodReceiptItemResponse(BaseSchema):
    """Schema for GR Item response"""

    gr_item_id: uuid.UUID
    gr_id: uuid.UUID
    material_document_number: str
    fiscal_year: int
    item_number: str
    movement_type: str
    auto_item_flag: Optional[str] = None
    document_posting_type: Optional[str] = None
    document_is_cancelled: Optional[bool] = None
    material_number: str
    plant: Optional[str] = None
    storage_location: Optional[str] = None
    batch_number: Optional[str] = None
    stock_type: Optional[str] = None
    special_stock_indicator: Optional[str] = None
    debit_credit_indicator: Optional[str] = None
    vendor_code: Optional[str] = None
    customer_code: Optional[str] = None
    sales_order_number: Optional[str] = None
    sales_order_item: Optional[str] = None
    purchase_order_number: Optional[str] = None
    purchase_order_item: Optional[str] = None
    quantity: Decimal
    base_unit: Optional[str] = None
    entry_quantity: Decimal
    entry_unit: Optional[str] = None
    po_price_quantity: Optional[Decimal] = None
    po_price_unit: Optional[str] = None
    currency: Optional[str] = None
    amount_local_currency: Optional[Decimal] = None
    reference_document_number: Optional[str] = None
    reference_item: Optional[str] = None
    reference_document_fiscal_year: Optional[int] = None

    reversed_material_document: Optional[str] = None
    reversed_material_doc_item: Optional[str] = None
    reversed_document_fiscal_year: Optional[int] = None

    order_number: Optional[str] = None
    receiving_material: Optional[str] = None
    receiving_plant: Optional[str] = None
    receiving_storage_location: Optional[str] = None
    receiving_batch: Optional[str] = None
    movement_indicator: Optional[str] = None

    # Status fields
    item_status: str
    posting_status: str

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    sync_timestamp: datetime

    class Config:
        from_attributes = True


class SchemaGoodReceiptDocumentCreate(BaseSchema):
    """Schema for creating complete GR document"""

    header: SchemaGoodReceiptHeaderCreate
    items: list[SchemaGoodReceiptItemCreate]

    class Config:
        from_attributes = True


class SchemaGoodReceiptDocumentResponse(BaseSchema):
    """Schema for complete GR document response"""

    header: SchemaGoodReceiptHeaderResponse
    items: list[SchemaGoodReceiptItemResponse]

    class Config:
        from_attributes = True


class SchemaGRBatchProcessResponse(BaseSchema):
    """Schema for GR batch processing response"""

    batch_id: str
    documents_processed: int
    headers_created: int
    items_created: int
    success: bool
    errors: list[str] = []
    processing_time: Optional[float] = None

    class Config:
        from_attributes = True


class SchemaGoodReceiptHeaderSummary(BaseSchema):
    """Schema for GR Header summary (without items)"""

    gr_id: uuid.UUID
    material_document_number: str
    fiscal_year: int
    document_date: date
    posting_date: date
    entry_date: date
    document_type: Optional[str] = None
    reference: Optional[str] = None
    header_text: Optional[str] = None
    created_by_user: str

    # Calculated fields
    total_quantity: Decimal
    total_amount: Decimal
    items_count: int

    # Status fields
    overall_status: str
    processing_status: str

    class Config:
        from_attributes = True


class SchemaGRValueSummary(BaseSchema):
    """Schema for GR value summary"""

    material_document_number: str
    fiscal_year: int
    document_date: date
    posting_date: date
    total_quantity: Decimal
    total_amount: Decimal
    items_count: int
    document_type: Optional[str] = None

    class Config:
        from_attributes = True


class SchemaGRStatistics(BaseSchema):
    """Schema for GR summary statistics"""

    total_grs: int
    total_quantity: float
    doc_type_distribution: Dict[str, int]

    class Config:
        from_attributes = True
