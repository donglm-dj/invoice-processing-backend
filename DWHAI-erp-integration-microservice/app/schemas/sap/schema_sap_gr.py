from datetime import date, time
from decimal import Decimal
from typing import Optional

from pydantic import Field, validator

from app.schemas.base import BaseSchema


class SchemaSAPGRHeaderResponse(BaseSchema):
    """SAP API Response Schema cho GR Header với field aliases"""

    # Primary Keys
    material_document_number: str = Field(..., alias="MaterialDocument", max_length=10)
    fiscal_year: int = Field(..., alias="MaterialDocumentYear")

    # Document Type & Category
    transaction_event_type: Optional[str] = Field(
        None, alias="TransactionEventType", max_length=2
    )
    document_type: Optional[str] = Field(None, alias="DocumentType", max_length=2)

    # Dates & Time
    document_date: date = Field(..., alias="DocumentDate")
    posting_date: date = Field(..., alias="PostingDate")
    entry_date: date = Field(..., alias="CreationDate")
    entry_time: time = Field(..., alias="CreationTime")

    # User Information
    created_by_user: str = Field(..., alias="CreatedByUser", max_length=12)

    # Reference & Text Fields
    reference: Optional[str] = Field(None, alias="ReferenceDocument", max_length=16)
    header_text: Optional[str] = Field(
        None, alias="MaterialDocumentHeaderText", max_length=25
    )

    @validator("fiscal_year", pre=True)
    def parse_year(cls, v):
        if v is None or v == "":
            return None
        try:
            return Decimal(str(v))
        except:  # noqa: E722
            return None

    @validator("entry_time", pre=True)
    def parse_time(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, str):
            # Handle SAP time format (HHMMSS or HH:MM:SS)
            try:
                if len(v) == 6:  # HHMMSS
                    return time(int(v[:2]), int(v[2:4]), int(v[4:6]))
                elif len(v) == 8 and ":" in v:  # HH:MM:SS
                    parts = v.split(":")
                    return time(int(parts[0]), int(parts[1]), int(parts[2]))
            except (ValueError, IndexError):
                pass
        return v

    class Config:
        populate_by_name = True
        str_strip_whitespace = True


class SchemaSAPGRItemResponse(BaseSchema):
    """SAP API Response Schema cho GR Item với field aliases"""

    # Primary Keys
    material_document_number: str = Field(..., alias="MaterialDocument", max_length=10)
    fiscal_year: int = Field(..., alias="MaterialDocumentYear")
    item_number: str = Field(..., alias="MaterialDocumentItem")

    # Material Information
    material_number: Optional[str] = Field(None, alias="Material", max_length=18)
    plant: Optional[str] = Field(None, alias="Plant", max_length=4)
    storage_location: Optional[str] = Field(None, alias="StorageLocation", max_length=4)
    batch_number: Optional[str] = Field(None, alias="Batch", max_length=10)

    # Movement Type & Quantity
    movement_type: str = Field(..., alias="GoodsMovementType", max_length=3)
    auto_item_flag: Optional[str] = Field(
        None, alias="IsAutomaticallyCreated", max_length=1
    )

    document_posting_type: Optional[str] = Field(
        None, alias="MaterialDocumentPostingType", max_length=1
    )
    document_is_cancelled: Optional[bool] = Field(
        None, alias="GoodsMovementIsCancelled"
    )

    quantity: Optional[Decimal] = Field(None, alias="QuantityInBaseUnit")
    base_unit: Optional[str] = Field(None, alias="MaterialBaseUnit", max_length=3)

    entry_quantity: Decimal = Field(..., alias="QuantityInEntryUnit")
    entry_unit: str = Field(..., alias="EntryUnit", max_length=3)

    # Valuation & Pricing
    amount_local_currency: Optional[Decimal] = Field(
        None, alias="AmountInLocalCurrency"
    )
    po_price_unit: Optional[str] = Field(None, alias="OrderPriceUnit", max_length=3)

    # Purchase Order Reference
    purchase_order_number: Optional[str] = Field(
        None, alias="PurchaseOrder", max_length=10
    )
    purchase_order_item: Optional[str] = Field(None, alias="PurchaseOrderItem")
    sales_order_number: Optional[str] = Field(None, alias="SalesOrder", max_length=10)
    sales_order_item: Optional[str] = Field(None, alias="SalesOrderItem")

    # Vendor Information
    vendor_code: Optional[str] = Field(None, alias="Supplier", max_length=10)
    customer_code: Optional[str] = Field(None, alias="Customer", max_length=10)

    # Account Assignment
    order_number: Optional[str] = Field(None, alias="OrderNumber", max_length=12)

    # Transaction Control
    debit_credit_indicator: Optional[str] = Field(
        None, alias="DebitCreditIndicator", max_length=1
    )
    special_stock_indicator: Optional[str] = Field(
        None, alias="InventorySpecialStockType", max_length=1
    )
    stock_type: Optional[str] = Field(None, alias="InventoryStockType", max_length=2)

    # Reference Document
    reference_document_number: Optional[str] = Field(
        None, alias="InvtryMgmtReferenceDocument", max_length=10
    )
    reference_item: Optional[str] = Field(None, alias="InvtryMgmtRefDocumentItem")

    reference_document_fiscal_year: Optional[int] = Field(
        None, alias="ReferenceDocumentFiscalYear"
    )

    # Reversed Document
    reversed_material_document: Optional[str] = Field(
        None, alias="ReversedMaterialDocument", max_length=10
    )
    reversed_material_doc_item: Optional[str] = Field(
        None, alias="ReversedMaterialDocumentItem"
    )

    reversed_document_fiscal_year: Optional[int] = Field(
        None, alias="ReversedMaterialDocumentYear"
    )

    # Receiving Information (for transfer postings)
    receiving_material: Optional[str] = Field(
        None, alias="IssgOrRcvgMaterial", max_length=40
    )
    receiving_plant: Optional[str] = Field(
        None, alias="IssuingOrReceivingPlant", max_length=4
    )
    receiving_storage_location: Optional[str] = Field(
        None, alias="IssuingOrReceivingStorageLoc", max_length=4
    )
    receiving_batch: Optional[str] = Field(None, alias="IssgOrRcvgBatch", max_length=10)

    # Movement Control
    movement_indicator: Optional[str] = Field(
        None, alias="MovementIndicator", max_length=1
    )

    @validator("fiscal_year", "quantity", "entry_quantity", pre=True)
    def parse_decimal(cls, v):
        if v is None or v == "":
            return None
        try:
            return Decimal(str(v))
        except:  # noqa: E722
            return None

    class Config:
        populate_by_name = True
        str_strip_whitespace = True


class SchemaSAPGRResponse(BaseSchema):
    """SAP API Response Schema cho complete GR document"""

    header: SchemaSAPGRHeaderResponse
    items: list[SchemaSAPGRItemResponse] = Field(default_factory=list)

    class Config:
        populate_by_name = True


class SchemaSAPGRBatchResponse(BaseSchema):
    """SAP API Response Schema cho batch GR data"""

    documents: list[SchemaSAPGRResponse] = Field(default_factory=list)
    total_count: int = Field(0, alias="TotalCount")
    batch_id: Optional[str] = Field(None, alias="BatchId")

    class Config:
        populate_by_name = True
