# app/schemas/sap/schema_sap_invoice_posting.py

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, validator


class SchemaSAPInvoiceItemRequest(BaseModel):
    """Schema for SAP invoice item posting request"""

    po_number: str = Field(..., max_length=10, description="Purchase Order Number")
    po_item: str = Field(..., max_length=5, description="Purchase Order Item")
    tax_code: str = Field(..., max_length=2, description="Tax Code")
    item_amount: Decimal = Field(..., ge=0, decimal_places=2, description="Item Amount")
    quantity: Decimal = Field(..., ge=0, decimal_places=4, description="Quantity")
    po_unit: str = Field(..., max_length=3, description="Unit of Measure")
    ref_doc: Optional[str] = Field(
        None, max_length=10, description="Reference Document"
    )
    ref_doc_it: Optional[str] = Field(
        None, max_length=4, description="Reference Document Item"
    )

    # Additional fields for material info
    material_code: Optional[str] = Field(
        None, max_length=40, description="Material Code"
    )
    plant: Optional[str] = Field(None, max_length=4, description="Plant")
    storage_location: str | None = Field(
        default=None, max_length=4, description="Storage Location"
    )

    @validator("po_number")
    def validate_po_number(cls, v):
        if not v or not v.strip():
            raise ValueError("PO Number cannot be empty")
        return v.strip()

    @validator("po_item")
    def validate_po_item(cls, v):
        if not v or not v.strip():
            raise ValueError("PO Item cannot be empty")
        return v.strip().zfill(5)

    @validator("tax_code")
    def validate_tax_code(cls, v):
        if not v or not v.strip():
            raise ValueError("Tax Code cannot be empty")
        return v.strip().upper()


class SchemaSAPInvoicePostingRequest(BaseModel):
    """Schema for SAP invoice posting request (MIRO BAPI format)"""

    # Header fields
    invoice_id: UUID = Field(..., description="Invoice ID")

    comp_code: str = Field(..., max_length=4, description="Company Code")
    diff_inv: str = Field(
        ..., max_length=16, description="Different Vendor Invoice Number"
    )

    # Serial + Template Code + Invoice number
    ref_doc_no: str = Field(..., max_length=16, description="Reference Document Number")

    gross_amount: Decimal = Field(
        ..., ge=0, decimal_places=2, description="Gross Amount"
    )
    tax_amount: Decimal = Field(
        default=Decimal("0"), ge=0, decimal_places=2, description="Tax Amount"
    )
    currency: str = Field(..., max_length=3, description="Currency Code")
    doc_date: date = Field(..., description="Document Date")
    pstng_date: date = Field(..., description="Posting Date")
    bline_date: Optional[date] = Field(None, description="Baseline Date for Payment")
    header_txt: Optional[str] = Field(None, max_length=25, description="Header Text")
    invoice_ind: str = Field(default="X", max_length=1, description="Invoice Indicator")
    de_cre_ind: Optional[str] = Field(
        None, max_length=1, description="Debit/Credit Indicator"
    )

    # Additional header fields
    payment_terms: str | None = Field(
        default=None, max_length=4, description="Payment Terms"
    )
    payment_method: str | None = Field(
        default=None, max_length=1, description="Payment Method"
    )
    payment_block: str | None = Field(
        default=None, max_length=1, description="Payment Block"
    )

    # Items
    items: Annotated[
        list[SchemaSAPInvoiceItemRequest],
        Field(min_length=1, description="Invoice Items"),
    ]

    @validator("comp_code")
    def validate_comp_code(cls, v):
        if not v or not v.strip():
            raise ValueError("Company Code cannot be empty")
        return v.strip()

    @validator("currency")
    def validate_currency(cls, v):
        if not v or len(v.strip()) != 3:
            raise ValueError("Currency must be a 3-character code")
        return v.strip().upper()

    @validator("invoice_ind")
    def validate_invoice_ind(cls, v):
        if v not in ["X", ""]:
            raise ValueError("Invoice Indicator must be 'X' or empty")
        return v

    @validator("de_cre_ind")
    def validate_de_cre_ind(cls, v):
        if v is not None and v not in ["", "X"]:
            raise ValueError("Debit/Credit Indicator must be 'X' or empty")
        return v

    @validator("items")
    def validate_items_total(cls, v, values):
        """Validate that item amounts sum to gross amount"""
        if not v:
            return v

        total_amount = sum(item.item_amount for item in v)
        gross_amount = values.get("gross_amount", Decimal("0"))
        tax_amount = values.get("tax_amount", Decimal("0"))

        # Calculate expected net amount
        expected_net_amount = gross_amount - tax_amount

        # Allow small tolerance for rounding differences
        tolerance = Decimal("0.01")
        if abs(total_amount - expected_net_amount) > tolerance:
            raise ValueError(
                f"Sum of item amounts ({total_amount}) must equal net amount "
                f"(gross {gross_amount} - tax {tax_amount} = {expected_net_amount})"
            )

        return v


class SchemaSAPInvoicePostingResponse(BaseModel):
    """Schema for SAP invoice posting response"""

    invoice_id: UUID = Field(..., description="Invoice ID")
    sap_document_number: str | None = Field(
        default=None, description="SAP Document Number if successful"
    )

    posting_status: str = Field(
        ..., description="Posting Status: posted, failed, unknown"
    )

    sap_message_type: str | None = Field(default=None, description="SAP message type")
    sap_response_message: str | None = Field(
        default=None, description="SAP Response Message"
    )
    sap_error_code: str | None = Field(
        default=None, description="SAP Error message class"
    )
    sap_error_number: str | None = Field(
        default=None, description="SAP Error message number"
    )

    @validator("posting_status")
    def validate_posting_status(cls, v):
        valid_statuses = ["posted", "success", "failed", "unknown", "retry"]
        if v not in valid_statuses:
            raise ValueError(
                f"Invalid posting status: {v}. Must be one of {valid_statuses}"
            )
        return v


# Schemas for queue data transformation
class SchemaPostQueueInvoiceData(BaseModel):
    """Schema for transforming invoice data to post queue format"""

    queue_id: UUID
    invoice_id: UUID
    session_id: UUID

    # Header transformation
    sap_company_code: str
    sap_document_type: str = Field(default="RE", description="Invoice Document Type")
    sap_posting_date: date
    sap_reference: str
    gross_amount: Decimal
    tax_amount: Decimal = Field(default=Decimal("0"), description="Tax Amount")
    currency: str
    header_text: Optional[str] = None

    # Items transformation
    items: List["SchemaPostQueueItemInvoiceData"]

    def to_sap_request(self) -> SchemaSAPInvoicePostingRequest:
        """Convert to SAP posting request format"""
        return SchemaSAPInvoicePostingRequest(
            invoice_id=self.invoice_id,
            comp_code=self.sap_company_code,
            diff_inv=self.sap_reference,
            ref_doc_no=self.sap_reference,
            gross_amount=self.gross_amount,
            tax_amount=self.tax_amount,
            currency=self.currency,
            doc_date=self.sap_posting_date,
            pstng_date=self.sap_posting_date,
            bline_date=self.sap_posting_date,
            header_txt=self.header_text,
            invoice_ind="X",
            de_cre_ind="",
            items=[item.to_sap_item() for item in self.items],
        )


class SchemaPostQueueItemInvoiceData(BaseModel):
    """Schema for post queue item invoice data"""

    queue_item_id: UUID
    invoice_item_id: UUID
    result_id: UUID
    line_number: int

    # SAP posting fields
    sap_po_number: str
    sap_po_item: str
    sap_tax_code: str
    sap_item_amount: Decimal
    sap_quantity: Decimal
    sap_po_unit: str
    sap_ref_doc: Optional[str] = None
    sap_ref_doc_item: Optional[str] = None
    sap_material_code: Optional[str] = None
    sap_plant: Optional[str] = None

    def to_sap_item(self) -> SchemaSAPInvoiceItemRequest:
        """Convert to SAP item request format"""
        return SchemaSAPInvoiceItemRequest(
            po_number=self.sap_po_number,
            po_item=self.sap_po_item,
            tax_code=self.sap_tax_code,
            item_amount=self.sap_item_amount,
            quantity=self.sap_quantity,
            po_unit=self.sap_po_unit,
            ref_doc=self.sap_ref_doc,
            ref_doc_it=self.sap_ref_doc_item,
            material_code=self.sap_material_code,
            plant=self.sap_plant,
        )


# Update forward references
SchemaPostQueueInvoiceData.model_rebuild()


# Batch processing schemas
class SchemaBatchInvoicePostingRequest(BaseModel):
    """Schema for batch invoice posting"""

    batch_id: str = Field(..., description="Batch ID for tracking")
    invoices: Annotated[
        List[UUID], Field(..., description="Invoice IDs to post", min_items=1)  # type: ignore
    ]
    posting_priority: int = Field(
        default=5, ge=1, le=10, description="Posting Priority"
    )
    sap_client: str = Field(default="120", description="SAP Client")
    batch_size: int = Field(
        default=10, ge=1, le=50, description="Processing batch size"
    )

    # Retry configuration
    max_retry: int = Field(default=3, ge=1, description="Maximum retry attempts")
    retry_delay_minutes: int = Field(
        default=5, ge=1, description="Delay between retries"
    )


class SchemaBatchInvoicePostingResponse(BaseModel):
    """Schema for batch invoice posting response"""

    batch_id: str
    total_invoices: int
    posted_count: int
    failed_count: int
    retry_count: int
    processing_started_at: datetime
    processing_completed_at: Optional[datetime] = None

    # Detailed results
    posted_invoices: List[UUID] = Field(default_factory=list)
    failed_invoices: List[UUID] = Field(default_factory=list)
    retry_invoices: List[UUID] = Field(default_factory=list)

    # Summary stats
    success_rate: Optional[float] = Field(None, description="Success rate percentage")
    errors: List[str] = Field(default_factory=list, description="Batch-level errors")


# Queue status schemas
class SchemaQueueStatusUpdate(BaseModel):
    """Schema for updating queue status after posting"""

    queue_id: UUID
    posting_status: str
    sap_document_number: Optional[str] = None
    sap_fiscal_year: Optional[int] = None
    sap_message_type: Optional[str] = None
    sap_response_message: Optional[str] = None
    sap_error_code: Optional[str] = None
    sap_error_number: Optional[str] = None
    completed_at: Optional[datetime] = None

    @validator("posting_status")
    def validate_status(cls, v):
        valid_statuses = [
            "queued",
            "processing",
            "posted",
            "failed",
            "cancelled",
            "retry",
        ]
        if v not in valid_statuses:
            raise ValueError(f"Invalid posting status: {v}")
        return v


class SchemaQueueItemStatusUpdate(BaseModel):
    """Schema for updating queue item status"""

    queue_item_id: UUID
    line_posting_status: str
    sap_line_item: Optional[int] = None
    sap_line_response: Optional[str] = None

    @validator("line_posting_status")
    def validate_status(cls, v):
        valid_statuses = ["pending", "processing", "posted", "failed", "cancelled"]
        if v not in valid_statuses:
            raise ValueError(f"Invalid line posting status: {v}")
        return v


# Configuration schemas
class SchemaInvoicePostingConfig(BaseModel):
    """Schema for invoice posting configuration"""

    sap_client: str = Field(default="120", description="SAP Client")
    company_code: str = Field(..., description="Default Company Code")
    document_type: str = Field(default="RE", description="Invoice Document Type")
    batch_size: int = Field(
        default=10, ge=1, le=50, description="Batch processing size"
    )
    max_concurrent: int = Field(
        default=5, ge=1, le=20, description="Max concurrent posts"
    )
    timeout_seconds: int = Field(
        default=30, ge=10, le=300, description="Request timeout"
    )

    # Retry configuration
    max_retry_attempts: int = Field(default=3, ge=1, description="Max retry attempts")
    retry_delay_minutes: int = Field(default=5, ge=1, description="Retry delay")
    exponential_backoff: bool = Field(
        default=True, description="Use exponential backoff"
    )

    # Validation settings
    validate_before_post: bool = Field(
        default=True, description="Validate before posting"
    )
    strict_amount_validation: bool = Field(
        default=True, description="Strict amount validation"
    )

    # Logging and monitoring
    log_level: str = Field(default="INFO", description="Logging level")
    enable_detailed_logging: bool = Field(
        default=True, description="Enable detailed logs"
    )
    notification_emails: List[str] = Field(
        default_factory=list, description="Notification emails"
    )


# Error handling schemas
class SchemaPostingError(BaseModel):
    """Schema for posting error details"""

    error_type: str = Field(..., description="Type of error")
    error_code: str = Field(..., description="Error code")
    error_message: str = Field(..., description="Error message")
    queue_id: Optional[UUID] = Field(None, description="Associated queue ID")
    invoice_id: Optional[UUID] = Field(None, description="Associated invoice ID")
    occurred_at: datetime = Field(
        default_factory=datetime.utcnow, description="Error timestamp"
    )

    # Context information
    sap_client: Optional[str] = Field(None, description="SAP client")
    ref_doc_no: Optional[str] = Field(None, description="Reference document")
    retry_count: int = Field(default=0, description="Current retry count")
    is_retryable: bool = Field(default=True, description="Can this error be retried")

    # Additional context
    context_data: Optional[Dict[str, Any]] = Field(
        None, description="Additional context"
    )


class SchemaPostingMetrics(BaseModel):
    """Schema for posting performance metrics"""

    period_start: datetime
    period_end: datetime

    # Volume metrics
    total_posted: int = 0
    total_failed: int = 0
    total_retried: int = 0

    # Performance metrics
    avg_posting_time_seconds: Optional[float] = None
    min_posting_time_seconds: Optional[float] = None
    max_posting_time_seconds: Optional[float] = None
    success_rate_percentage: Optional[float] = None

    # Error analysis
    top_error_codes: List[Dict[str, int]] = Field(default_factory=list)
    error_rate_by_hour: List[Dict[str, Any]] = Field(default_factory=list)

    # System health
    avg_queue_wait_time_minutes: Optional[float] = None
    max_queue_depth: Optional[int] = None
    current_queue_depth: Optional[int] = None
