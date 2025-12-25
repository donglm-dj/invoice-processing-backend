from datetime import date, time
from decimal import Decimal
from typing import Optional

from app.schemas.base import BaseSchema


class SchemaGRHeaderStagingCreate(BaseSchema):
    """Schema for creating GR Header staging record"""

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

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str = "SAP"

    class Config:
        from_attributes = True


class SchemaGRItemStagingCreate(BaseSchema):
    """Schema for creating GR Item staging record"""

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

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str = "SAP"

    class Config:
        from_attributes = True


class SchemaGRHeaderStagingResponse(BaseSchema):
    """Schema for GR Header staging response"""

    id: int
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

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str
    is_active: str
    created_at: date
    updated_at: date
    sync_timestamp: date

    class Config:
        from_attributes = True


class SchemaGRItemStagingResponse(BaseSchema):
    """Schema for GR Item staging response"""

    id: int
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
    sales_order_item: Optional[Decimal] = None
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

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str
    is_active: str
    created_at: date
    updated_at: date
    sync_timestamp: date

    class Config:
        from_attributes = True


class SchemaGRStagingBatchCreate(BaseSchema):
    """Schema for creating batch GR staging records"""

    headers: list[SchemaGRHeaderStagingCreate]
    items: list[SchemaGRItemStagingCreate]
    batch_id: str

    class Config:
        from_attributes = True


class SchemaGRStagingBatchResponse(BaseSchema):
    """Schema for GR staging batch response"""

    batch_id: str
    headers_created: int
    items_created: int
    success: bool
    errors: list[str] = []

    class Config:
        from_attributes = True
