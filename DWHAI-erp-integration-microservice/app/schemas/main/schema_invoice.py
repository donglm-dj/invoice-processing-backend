"""
Invoice Schemas Module

Pydantic schemas for invoice data validation and serialization
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, validator


# Base schemas
class InvoiceBase(BaseModel):
    """Base invoice schema with common configuration"""

    model_config = ConfigDict(
        from_attributes=True, arbitrary_types_allowed=True, json_encoders={Decimal: str}
    )


# Invoice Header schemas
class InvoiceHeaderBase(InvoiceBase):
    """Base schema for invoice header"""

    company_code: Optional[str] = Field(None, max_length=20, description="Company code")
    branch_code: Optional[str] = Field(None, max_length=20, description="Branch code")
    department_code: Optional[str] = Field(
        None, max_length=20, description="Department code"
    )
    team_code: Optional[str] = Field(None, max_length=20, description="Team code")
    invoice_type: str = Field(
        ..., max_length=20, description="Invoice type (e.g., VAT, service)"
    )
    vendor_tax_code: str = Field(
        ..., max_length=20, description="Vendor tax identification code"
    )
    vendor_name: str = Field(..., max_length=255, description="Vendor business name")
    vendor_address: Optional[str] = Field(
        None, max_length=255, description="Vendor address"
    )
    buyer_tax_code: str = Field(
        ..., max_length=20, description="Buyer tax identification code"
    )
    buyer_name: Optional[str] = Field(
        None, max_length=255, description="Buyer business name"
    )
    buyer_address: Optional[str] = Field(
        None, max_length=255, description="Buyer address"
    )
    invoice_number: str = Field(
        ..., max_length=50, description="Invoice number from vendor"
    )
    template_code: str = Field(..., max_length=20, description="Invoice template code")
    invoice_series: str = Field(..., max_length=20, description="Invoice series code")
    issued_date: date = Field(..., description="Date when invoice was issued")
    received_at: Optional[datetime] = Field(
        None, description="When invoice was received/imported"
    )
    currency_code: str = Field(
        default="VND", max_length=10, description="Currency code"
    )
    reference_code: Optional[str] = Field(
        None, max_length=50, description="Reference code for matching"
    )


class InvoiceHeaderCreate(InvoiceHeaderBase):
    """Schema for creating invoice header"""

    total_amount_before_vat: Optional[Decimal] = Field(
        None, description="Total amount before VAT"
    )
    total_vat_amount: Optional[Decimal] = Field(None, description="Total VAT amount")
    total_amount_after_vat: Optional[Decimal] = Field(
        None, description="Total amount including VAT"
    )
    vat_rate_summary: Optional[Dict[str, Any]] = Field(
        None, description="VAT rate breakdown"
    )
    signature_valid: bool = Field(
        default=True, description="Digital signature validation status"
    )
    verified_by_gdt: bool = Field(
        default=False, description="Verified by General Department of Taxation"
    )
    created_by: str = Field(
        ..., max_length=50, description="User who created the record"
    )

    @validator(
        "total_amount_before_vat",
        "total_vat_amount",
        "total_amount_after_vat",
        pre=True,
    )
    def validate_amounts(cls, v):
        if v is not None and v < 0:
            raise ValueError("Amount cannot be negative")
        return v


class InvoiceHeaderUpdate(BaseModel):
    """Schema for updating invoice header"""

    model_config = ConfigDict(from_attributes=True)

    company_code: str | None = Field(default=None, max_length=20)
    branch_code: str | None = Field(default=None, max_length=20)
    department_code: str | None = Field(default=None, max_length=20)
    team_code: str | None = Field(default=None, max_length=20)
    vendor_name: str | None = Field(default=None, max_length=255)
    vendor_address: str | None = Field(default=None, max_length=255)
    buyer_name: str | None = Field(default=None, max_length=255)
    buyer_address: str | None = Field(default=None, max_length=255)
    received_at: datetime | None = None
    total_amount_before_vat: Decimal | None = None
    total_vat_amount: Decimal | None = None
    total_amount_after_vat: Decimal | None = None
    vat_rate_summary: dict[str, Any] | None = None
    signature_valid: bool | None = None
    verified_by_gdt: bool | None = None
    approval_status: str | None = Field(default=None, max_length=20)
    matching_status: str | None = Field(default=None, max_length=20)
    matching_type: str | None = Field(default=None, max_length=20)
    matching_rule_id: uuid.UUID | None = None
    matching_score: Decimal | None = None
    matching_completed_at: datetime | None = None
    matching_completed_by: str | None = Field(default=None, max_length=50)
    approval_completed_at: datetime | None = None
    approval_completed_by: str | None = Field(default=None, max_length=50)
    approval_type: str | None = Field(default=None, max_length=20)
    posting_status: str | None = Field(default=None, max_length=20)
    posted_at: datetime | None = None
    posted_by: str | None = Field(default=None, max_length=50)
    sap_document_number: str | None = Field(default=None, max_length=20)
    updated_by: str = Field(
        ..., max_length=50, description="User who updated the record"
    )
    updated_at: datetime | None = None


class InvoiceHeader(InvoiceHeaderBase):
    """Complete invoice header schema for response"""

    invoice_id: uuid.UUID
    total_amount_before_vat: Optional[Decimal]
    total_vat_amount: Optional[Decimal]
    total_amount_after_vat: Optional[Decimal]
    vat_rate_summary: Optional[Dict[str, Any]]
    signature_valid: bool
    verified_by_gdt: bool
    approval_status: str
    matching_status: str
    matching_rule_id: Optional[uuid.UUID]
    matching_score: Optional[Decimal]
    matching_completed_at: Optional[datetime]
    matching_completed_by: Optional[str]
    posting_status: str
    posted_at: Optional[datetime]
    posted_by: Optional[str]
    posted_document_number: Optional[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime | None = None
    created_by: str
    updated_by: str | None = None


# Invoice Item schemas
class InvoiceItemBase(InvoiceBase):
    """Base schema for invoice item"""

    line_number: Optional[int] = Field(None, description="Line item sequence number")
    product_code: Optional[str] = Field(
        None, max_length=50, description="Product/material code"
    )
    product_name: str = Field(
        ..., max_length=255, description="Product/service description"
    )
    unit_name: Optional[str] = Field(
        None, max_length=50, description="Unit of measurement"
    )
    quantity: Decimal = Field(default=Decimal("0"), description="Quantity of items")
    unit_price: Decimal = Field(default=Decimal("0"), description="Price per unit")
    promotion_flag: bool = Field(default=False, description="Is promotional item")
    line_type: str = Field(
        default="goods", max_length=20, description="Line type: goods, service"
    )
    barcode: Optional[str] = Field(None, max_length=50, description="Product barcode")

    @validator("quantity", "unit_price", pre=True)
    def validate_positive_numbers(cls, v):
        if v is not None and v < 0:
            raise ValueError("Value cannot be negative")
        return v


class InvoiceItemCreate(InvoiceItemBase):
    """Schema for creating invoice item"""

    invoice_id: uuid.UUID = Field(..., description="Parent invoice ID")
    amount_before_vat: Optional[Decimal] = Field(
        None, description="Line amount before VAT"
    )
    vat_rate: Optional[Decimal] = Field(None, description="VAT rate percentage")
    vat_amount: Optional[Decimal] = Field(None, description="VAT amount for this line")
    amount_after_vat: Optional[Decimal] = Field(
        None, description="Line amount including VAT"
    )
    created_by: str = Field(
        ..., max_length=50, description="User who created the record"
    )


class InvoiceItemUpdate(BaseModel):
    """Schema for updating invoice item"""

    model_config = ConfigDict(from_attributes=True)

    line_number: Optional[int] = None
    product_code: Optional[str] = Field(default=None, max_length=50)
    product_name: Optional[str] = Field(default=None, max_length=255)
    unit_name: Optional[str] = Field(default=None, max_length=50)
    quantity: Optional[Decimal] = Field(default=None)
    unit_price: Optional[Decimal] = Field(default=None)
    amount_before_vat: Optional[Decimal] = Field(default=None)
    vat_rate: Optional[Decimal] = Field(default=None)
    vat_amount: Optional[Decimal] = Field(default=None)
    amount_after_vat: Optional[Decimal] = Field(default=None)
    promotion_flag: Optional[bool] = Field(default=None)
    line_type: Optional[str] = Field(default=None, max_length=20)
    barcode: Optional[str] = Field(default=None, max_length=50)
    matching_status: Optional[str] = Field(default=None, max_length=20)
    line_matching_score: Optional[Decimal] = Field(default=None)
    matching_count: Optional[int] = Field(default=None)
    best_match_score: Optional[Decimal] = Field(default=None)
    variance_amount: Optional[Decimal] = Field(default=None)
    variance_percentage: Optional[Decimal] = Field(default=None)
    tolerance_status: Optional[str] = Field(default=None, max_length=20)
    auto_matching_session_id: Optional[uuid.UUID] = Field(default=None)
    auto_matched_at: Optional[datetime] = Field(default=None)
    auto_matched_by: Optional[str] = Field(default=None, max_length=50)
    updated_at: Optional[datetime] = Field(default=None)
    updated_by: str = Field(
        ..., max_length=50, description="User who updated the record"
    )


class InvoiceItem(InvoiceItemBase):
    """Complete invoice item schema for response"""

    invoice_item_id: uuid.UUID
    invoice_id: uuid.UUID
    amount_before_vat: Optional[Decimal]
    vat_rate: Optional[Decimal]
    vat_amount: Optional[Decimal]
    amount_after_vat: Optional[Decimal]
    matching_status: str
    line_matching_score: Optional[Decimal]
    matching_count: int
    best_match_score: Optional[Decimal]
    variance_amount: Optional[Decimal]
    variance_percentage: Optional[Decimal]
    tolerance_status: str
    is_active: bool
    created_at: datetime
    updated_at: datetime | None = None
    created_by: str
    updated_by: str | None = None


# Composite schemas
class InvoiceHeaderWithItems(InvoiceHeader):
    """Invoice header with all line items"""

    items: List[InvoiceItem] = []


class InvoiceItemWithHeader(InvoiceItem):
    """Invoice item with header information"""

    header: InvoiceHeader


# Create request schemas
class InvoiceCreateRequest(BaseModel):
    """Complete invoice creation request"""

    model_config = ConfigDict(from_attributes=True)

    header: InvoiceHeaderCreate
    items: List[InvoiceItemCreate] = []

    @validator("items")
    def validate_items(cls, v):
        if not v:
            raise ValueError("Invoice must have at least one line item")
        return v


class InvoiceBulkCreateRequest(BaseModel):
    """Bulk invoice creation request"""

    model_config = ConfigDict(from_attributes=True)

    invoices: List[InvoiceCreateRequest]
    batch_id: Optional[str] = Field(None, description="Batch identifier for tracking")


# List response schemas
class InvoiceHeaderList(BaseModel):
    """Schema for invoice header list response"""

    model_config = ConfigDict(from_attributes=True)

    items: List[InvoiceHeader]
    total: int
    page: int
    size: int
    pages: int


class InvoiceItemList(BaseModel):
    """Schema for invoice item list response"""

    model_config = ConfigDict(from_attributes=True)

    items: List[InvoiceItem]
    total: int
    page: int
    size: int
    pages: int


# Search and filter schemas
class InvoiceSearchFilter(BaseModel):
    """Schema for invoice search and filtering"""

    model_config = ConfigDict(from_attributes=True, extra="ignore")

    # Basic filters
    company_code: Optional[str] = Field(None, description="Filter by company code")
    branch_code: Optional[str] = Field(None, description="Filter by branch code")
    vendor_tax_code: Optional[str] = Field(
        None, description="Filter by vendor tax code"
    )
    vendor_name: Optional[str] = Field(None, description="Search vendor name (fuzzy)")
    invoice_number: Optional[str] = Field(None, description="Search invoice number")
    invoice_type: Optional[str] = Field(None, description="Filter by invoice type")

    # Date filters
    issued_date_from: Optional[date] = Field(None, description="Issued date from")
    issued_date_to: Optional[date] = Field(None, description="Issued date to")
    received_at_from: Optional[datetime] = Field(None, description="Received date from")
    received_at_to: Optional[datetime] = Field(None, description="Received date to")

    # Amount filters
    total_amount_from: Optional[Decimal] = Field(
        None, description="Minimum total amount"
    )
    total_amount_to: Optional[Decimal] = Field(None, description="Maximum total amount")

    # Status filters
    approval_status: Optional[str] = Field(
        None, description="Filter by approval status"
    )
    matching_status: Optional[str] = Field(
        None, description="Filter by matching status"
    )
    posting_status: Optional[str] = Field(None, description="Filter by posting status")
    signature_valid: Optional[bool] = Field(
        None, description="Filter by signature validity"
    )
    verified_by_gdt: Optional[bool] = Field(
        None, description="Filter by GDT verification"
    )
    auto_approved: Optional[bool] = Field(None, description="Filter by auto approval")
    requires_manual_review: Optional[bool] = Field(
        None, description="Filter by manual review requirement"
    )

    # Reference filters
    reference_code: Optional[str] = Field(None, description="Filter by reference code")
    sap_document_number: Optional[str] = Field(
        None, description="Filter by SAP document number"
    )

    # Activity filter
    is_active: Optional[bool] = Field(
        default=True, description="Filter by active status"
    )


class InvoiceItemSearchFilter(BaseModel):
    """Schema for invoice item search and filtering"""

    model_config = ConfigDict(from_attributes=True)

    # Basic filters
    invoice_id: Optional[uuid.UUID] = Field(None, description="Filter by invoice ID")
    product_code: Optional[str] = Field(None, description="Filter by product code")
    product_name: Optional[str] = Field(None, description="Search product name (fuzzy)")
    line_type: Optional[str] = Field(None, description="Filter by line type")

    # Amount filters
    quantity_from: Optional[Decimal] = Field(None, description="Minimum quantity")
    quantity_to: Optional[Decimal] = Field(None, description="Maximum quantity")
    unit_price_from: Optional[Decimal] = Field(None, description="Minimum unit price")
    unit_price_to: Optional[Decimal] = Field(None, description="Maximum unit price")
    amount_from: Optional[Decimal] = Field(None, description="Minimum line amount")
    amount_to: Optional[Decimal] = Field(None, description="Maximum line amount")

    # Status filters
    approval_status: Optional[str] = Field(
        None, description="Filter by approval status"
    )
    matching_status: Optional[str] = Field(
        None, description="Filter by matching status"
    )
    tolerance_status: Optional[str] = Field(
        None, description="Filter by tolerance status"
    )
    promotion_flag: Optional[bool] = Field(None, description="Filter by promotion flag")

    # Activity filter
    is_active: Optional[bool] = Field(
        default=True, description="Filter by active status"
    )


# Summary/Statistics schemas
class InvoiceSummary(BaseModel):
    """Schema for invoice summary statistics"""

    model_config = ConfigDict(from_attributes=True)

    total_invoices: int
    total_amount: Decimal
    pending_approval: int
    matched: int
    not_matched: int
    posted: int
    not_posted: int
    by_status: Dict[str, int]
    by_vendor: Dict[str, Dict[str, Any]]


class InvoiceMatchingStatus(BaseModel):
    """Schema for invoice matching status update"""

    model_config = ConfigDict(from_attributes=True)

    matching_status: str = Field(..., description="New matching status")
    matching_rule_id: Optional[uuid.UUID] = Field(
        None, description="Applied matching rule ID"
    )
    matching_score: Optional[Decimal] = Field(
        None, description="Matching confidence score"
    )
    auto_approved: Optional[bool] = Field(None, description="Auto approval flag")

    updated_by: str = Field(
        ..., max_length=50, description="User who updated the status"
    )


class InvoicePostingStatus(BaseModel):
    """Schema for invoice posting status update"""

    model_config = ConfigDict(from_attributes=True)

    posting_status: str = Field(..., description="New posting status")
    sap_document_number: Optional[str] = Field(
        None, max_length=20, description="SAP document number"
    )
    posted_by: str = Field(
        ..., max_length=50, description="User who posted the invoice"
    )


class SchemaInvoiceHeaderSummary(BaseModel):
    """Schema for Invoice Header summary (without items)"""

    invoice_id: uuid.UUID
    invoice_number: str
    company_code: Optional[str] = None
    branch_code: Optional[str] = None
    vendor_tax_code: str
    vendor_name: str
    buyer_tax_code: str
    invoice_type: str
    template_code: str
    invoice_series: str
    issued_date: date
    received_at: Optional[datetime] = None
    currency_code: str
    total_amount_before_vat: Optional[Decimal] = None
    total_vat_amount: Optional[Decimal] = None
    total_amount_after_vat: Optional[Decimal] = None
    matching_status: str
    approval_status: str
    posting_status: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True