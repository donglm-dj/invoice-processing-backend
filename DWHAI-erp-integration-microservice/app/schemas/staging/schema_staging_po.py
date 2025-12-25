from datetime import date
from decimal import Decimal
from typing import Optional

from app.schemas.base import BaseSchema


class SchemaPOHeaderStagingCreate(BaseSchema):
    """Schema for creating PO Header staging record"""

    po_number: str
    company_code: Optional[str] = None
    purchasing_org: Optional[str] = None
    purchasing_group: Optional[str] = None
    document_type_category: Optional[str] = None
    document_type: Optional[str] = None
    control_indicator: Optional[str] = None
    deletion_flag: Optional[str] = None
    creation_date: Optional[date] = None
    document_date: Optional[date] = None
    created_by_user: Optional[str] = None
    vendor_code: Optional[str] = None
    payment_terms: Optional[str] = None
    currency_code: Optional[str] = None
    your_reference: Optional[str] = None
    our_reference: Optional[str] = None
    collective_number: Optional[str] = None
    issuing_plant: Optional[str] = None

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str = "SAP"

    class Config:
        from_attributes = True


class SchemaPOItemStagingCreate(BaseSchema):
    """Schema for creating PO Item staging record"""

    po_number: str
    item_number: str
    deletion_flag: Optional[str] = None
    item_category: Optional[str] = None
    short_text: Optional[str] = None
    material_number: Optional[str] = None
    plant: Optional[str] = None
    storage_location: Optional[str] = None
    material_group: Optional[str] = None
    info_record: Optional[str] = None
    supplier_material: Optional[str] = None
    order_quantity: Optional[Decimal] = None
    order_unit: Optional[str] = None
    price_unit: Optional[str] = None
    net_price: Optional[Decimal] = None
    price_per_unit: Optional[Decimal] = None
    net_value: Optional[Decimal] = None
    gross_value: Optional[Decimal] = None
    tax_code: Optional[str] = None
    overdelivery_tolerance: Optional[Decimal] = None
    unlimited_overdelivery: Optional[bool] = None
    underdelivery_tolerance: Optional[Decimal] = None
    delivery_complete: Optional[bool] = None
    final_invoice: Optional[bool] = None
    account_assignment_category: Optional[str] = None
    partial_invoice_flag: Optional[bool] = None
    goods_receipt_indicator: Optional[bool] = None
    goods_receipt_non_valuated: Optional[bool] = None
    invoice_receipt_indicator: Optional[bool] = None
    gr_based_invoice_verification: Optional[bool] = None
    requisition_number: Optional[str] = None
    requisition_item: Optional[str] = None

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str = "SAP"

    class Config:
        from_attributes = True
