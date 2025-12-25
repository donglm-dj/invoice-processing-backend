# app/schemas/main/schema_post_queue.py

"""
Posting Schemas Module

Pydantic schemas for posting queue and SAP integration data validation and serialization
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, validator


# Base schemas
class PostQueueItemBase(BaseModel):
    """Base schema for post queue items"""

    # queue_id: UUID
    line_number: Optional[int] = None
    sap_line_item: Optional[int] = None
    line_posting_status: str = Field(default="pending", max_length=20)
    sap_line_response: Optional[str] = None

    # FI Invoice specific fields
    sap_gl_account: Optional[str] = Field(None, max_length=10)
    sap_cost_center: Optional[str] = Field(None, max_length=10)
    sap_internal_order: Optional[str] = Field(None, max_length=12)

    # MM Invoice specific fields (MIRO BAPI structure)
    sap_po_number: Optional[str] = Field(None, max_length=10)
    sap_po_item: Optional[str] = Field(None, max_length=5)
    sap_tax_code: Optional[str] = Field(None, max_length=2)
    sap_item_amount: Optional[Decimal] = Field(None, decimal_places=2)
    sap_quantity: Optional[Decimal] = Field(None, decimal_places=4)
    sap_po_unit: Optional[str] = Field(None, max_length=3)
    sap_ref_doc: Optional[str] = Field(None, max_length=10)
    sap_ref_doc_item: Optional[str] = Field(None, max_length=4)

    # Material and plant info
    sap_material_code: Optional[str] = Field(None, max_length=40)
    sap_plant: Optional[str] = Field(None, max_length=4)
    sap_storage_location: Optional[str] = Field(None, max_length=4)

    @validator("line_posting_status")
    def validate_posting_status(cls, v):
        valid_statuses = ["pending", "processing", "posted", "failed", "cancelled"]
        if v not in valid_statuses:
            raise ValueError(f"Invalid line posting status: {v}")
        return v

    @field_validator(
        "sap_gl_account", "sap_cost_center", "sap_internal_order", mode="before"
    )
    def empty_str_to_none(cls, v):
        if v == "":
            return None
        return v


class PostQueueBase(BaseModel):
    """Base schema for post queue"""

    posting_priority: int = Field(default=5, ge=1, le=10)
    posting_status: str = Field(default="queued", max_length=20)
    posting_type: str = Field(default="MIRO", max_length=10)
    retry_count: int = Field(default=0, ge=0)
    max_retry: int = Field(default=3, ge=1)

    # SAP fields
    sap_company_code: Optional[str] = Field(None, max_length=4)
    sap_document_type: Optional[str] = Field(None, max_length=4)
    sap_posting_date: Optional[date] = None
    sap_reference: Optional[str] = Field(None, max_length=16)
    sap_vendor_code: Optional[str] = Field(None, max_length=20)

    sap_net_amount: Optional[Decimal] = Field(None, decimal_places=2)
    sap_tax_amount: Optional[Decimal] = Field(None, decimal_places=2)
    sap_gross_amount: Optional[Decimal] = Field(None, decimal_places=2)

    sap_document_number: str | None = None
    sap_fiscal_year: Optional[int] = None
    sap_response_message: Optional[str] = None
    sap_error_code: str | None = None

    # Timing fields
    processing_started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    next_retry_at: Optional[datetime] = None

    @validator("posting_status")
    def validate_posting_status(cls, v):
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

    @validator("posting_type")
    def validate_posting_type(cls, v):
        valid_types = ["MIRO", "FB01", "FB60", "CUSTOM"]
        if v not in valid_types:
            raise ValueError(f"Invalid posting type: {v}")
        return v


# Create schemas
class PostQueueItemCreate(PostQueueItemBase):
    """Schema for creating post queue items"""

    # queue_id: UUID
    invoice_item_id: UUID
    result_id: UUID


class PostQueueCreate(PostQueueBase):
    """Schema for creating post queue entries"""

    invoice_id: UUID
    session_id: UUID

    sap_document_number: str | None = None
    sap_error_code: str | None = None
    sap_vendor_code: str | None = None


# Update schemas
class PostQueueItemUpdate(BaseModel):
    """Schema for updating post queue items"""

    line_number: Optional[int] = None
    sap_line_item: Optional[int] = None
    line_posting_status: Optional[str] = Field(None, max_length=20)
    sap_line_response: Optional[str] = None

    # FI Invoice specific fields
    sap_gl_account: Optional[str] = Field(None, max_length=10)
    sap_cost_center: Optional[str] = Field(None, max_length=10)
    sap_internal_order: Optional[str] = Field(None, max_length=12)

    # MM Invoice specific fields
    sap_po_number: Optional[str] = Field(None, max_length=10)
    sap_po_item: Optional[str] = Field(None, max_length=5)
    sap_tax_code: Optional[str] = Field(None, max_length=2)
    sap_item_amount: Optional[Decimal] = Field(None, decimal_places=2)
    sap_quantity: Optional[Decimal] = Field(None, decimal_places=4)
    sap_po_unit: Optional[str] = Field(None, max_length=3)
    sap_ref_doc: Optional[str] = Field(None, max_length=10)
    sap_ref_doc_item: Optional[str] = Field(None, max_length=4)

    # Material and plant info
    sap_material_code: Optional[str] = Field(None, max_length=40)
    sap_plant: Optional[str] = Field(None, max_length=4)
    sap_storage_location: Optional[str] = Field(None, max_length=4)

    updated_by: str = Field(..., max_length=50)

    @validator("line_posting_status")
    def validate_posting_status(cls, v):
        if v is not None:
            valid_statuses = ["pending", "processing", "posted", "failed", "cancelled"]
            if v not in valid_statuses:
                raise ValueError(f"Invalid line posting status: {v}")
        return v


class PostQueueUpdate(BaseModel):
    """Schema for updating post queue entries"""

    posting_priority: Optional[int] = Field(None, ge=1, le=10)
    posting_status: Optional[str] = Field(None, max_length=20)
    posting_type: Optional[str] = Field(None, max_length=10)
    retry_count: Optional[int] = Field(None, ge=0)
    max_retry: Optional[int] = Field(None, ge=1)

    # SAP fields
    sap_company_code: Optional[str] = Field(None, max_length=4)
    sap_document_type: Optional[str] = Field(None, max_length=4)
    sap_posting_date: Optional[date] = None
    sap_reference: Optional[str] = Field(None, max_length=16)
    sap_vendor_code: Optional[str] = Field(None, max_length=20)
    sap_net_amount: Optional[Decimal] = Field(None, decimal_places=2)
    sap_tax_amount: Optional[Decimal] = Field(None, decimal_places=2)
    sap_gross_amount: Optional[Decimal] = Field(None, decimal_places=2)
    sap_document_number: str | None = None
    sap_fiscal_year: Optional[int] = None
    sap_response_message: Optional[str] = None
    sap_error_code: Optional[str] = Field(None, max_length=10)

    # Timing fields
    processing_started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    next_retry_at: Optional[datetime] = None

    updated_by: str = Field(..., max_length=50)

    @validator("posting_status")
    def validate_posting_status(cls, v):
        if v is not None:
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

    @validator("posting_type")
    def validate_posting_type(cls, v):
        if v is not None:
            valid_types = ["MIRO", "FB01", "FB60", "CUSTOM"]
            if v not in valid_types:
                raise ValueError(f"Invalid posting type: {v}")
        return v


# Response schemas
class PostQueueItemResponse(PostQueueItemBase):
    """Schema for post queue item responses"""

    queue_item_id: UUID
    queue_id: UUID
    invoice_item_id: UUID
    result_id: UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by: str
    updated_by: Optional[str] = None

    class Config:
        from_attributes = True


# Summary schemas
class PostQueueSummary(BaseModel):
    """Schema for post queue summary"""

    queue_id: UUID
    invoice_id: UUID
    session_id: UUID
    posting_status: str
    posting_type: str
    posting_priority: int
    retry_count: int
    max_retry: int
    sap_document_number: Optional[str] = None
    item_count: int = 0
    queued_at: datetime
    processing_started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PostingStatistics(BaseModel):
    """Schema for posting statistics"""

    total_queued: int = 0
    total_processing: int = 0
    total_posted: int = 0
    total_failed: int = 0
    total_cancelled: int = 0
    total_retry: int = 0
    avg_processing_time_minutes: Optional[float] = None
    success_rate_percentage: Optional[float] = None


# Filter schemas
class PostQueueFilter(BaseModel):
    """Schema for filtering post queues"""

    posting_status: Optional[str] = None
    posting_type: Optional[str] = None
    invoice_id: Optional[UUID] = None
    session_id: Optional[UUID] = None
    sap_company_code: Optional[str] = None
    sap_document_type: Optional[str] = None
    sap_vendor_code: Optional[str] = None
    priority_min: Optional[int] = Field(None, ge=1, le=10)
    priority_max: Optional[int] = Field(None, ge=1, le=10)
    queued_date_from: Optional[date] = None
    queued_date_to: Optional[date] = None
    is_active: Optional[bool] = None
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=1000)

    @validator("priority_max")
    def validate_priority_range(cls, v, values):
        if (
            v is not None
            and "priority_min" in values
            and values["priority_min"] is not None
        ):
            if v < values["priority_min"]:
                raise ValueError(
                    "priority_max must be greater than or equal to priority_min"
                )
        return v

    @validator("queued_date_to")
    def validate_date_range(cls, v, values):
        if (
            v is not None
            and "queued_date_from" in values
            and values["queued_date_from"] is not None
        ):
            if v < values["queued_date_from"]:
                raise ValueError(
                    "queued_date_to must be greater than or equal to queued_date_from"
                )
        return v


class CreatePostQueueRequest(BaseModel):
    """Request model for creating post queue"""

    queue_data: PostQueueCreate
    items_data: list[PostQueueItemCreate]


class PostQueueAttemptBase(BaseModel):
    """Base schema for post queue attempts"""

    attempt_no: int = Field(..., ge=1)
    attempt_at: Optional[datetime] = None
    request_payload: Optional[Dict[str, Any]] = None
    response_payload: Optional[Dict[str, Any]] = None
    status: str = Field(..., max_length=20)
    error_message: Optional[str] = None

    @validator("status")
    def validate_status(cls, v):
        valid_statuses = ["success", "failed", "timeout", "cancelled", "processing"]
        if v not in valid_statuses:
            raise ValueError(f"Invalid attempt status: {v}")
        return v


class PostQueueAttemptCreate(PostQueueAttemptBase):
    """Schema for creating post queue attempts"""

    queue_id: UUID
    created_by: str = Field(default="system", max_length=50)


class PostQueueAttemptUpdate(BaseModel):
    """Schema for updating post queue attempts"""

    request_payload: Optional[Dict[str, Any]] = None
    response_payload: Optional[Dict[str, Any]] = None
    status: Optional[str] = Field(None, max_length=20)
    error_message: Optional[str] = None
    updated_by: str = Field(..., max_length=50)

    @validator("status")
    def validate_status(cls, v):
        if v is not None:
            valid_statuses = ["success", "failed", "timeout", "cancelled", "processing"]
            if v not in valid_statuses:
                raise ValueError(f"Invalid attempt status: {v}")
        return v


class PostQueueAttemptResponse(PostQueueAttemptBase):
    """Schema for post queue attempt responses"""

    attempt_id: UUID
    queue_id: UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by: str
    updated_by: Optional[str] = None

    class Config:
        from_attributes = True


class PostQueueAttemptSummary(BaseModel):
    """Schema for post queue attempt summary"""

    attempt_id: UUID
    queue_id: UUID
    attempt_no: int
    status: str
    attempt_at: datetime
    error_message: Optional[str] = None

    class Config:
        from_attributes = True


class PostQueueAttemptFilter(BaseModel):
    """Schema for filtering post queue attempts"""

    queue_id: Optional[UUID] = None
    status: Optional[str] = None
    attempt_no_min: Optional[int] = Field(None, ge=1)
    attempt_no_max: Optional[int] = Field(None, ge=1)
    attempt_date_from: Optional[datetime] = None
    attempt_date_to: Optional[datetime] = None
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=1000)

    @validator("attempt_no_max")
    def validate_attempt_range(cls, v, values):
        if (
            v is not None
            and "attempt_no_min" in values
            and values["attempt_no_min"] is not None
        ):
            if v < values["attempt_no_min"]:
                raise ValueError(
                    "attempt_no_max must be greater than or equal to attempt_no_min"
                )
        return v


class PostQueueResponse(PostQueueBase):
    """Schema for post queue responses"""

    queue_id: UUID
    invoice_id: UUID
    session_id: UUID
    queued_at: datetime
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by: str
    updated_by: Optional[str] = None
    items: List[PostQueueItemResponse] = []

    attempts: List[PostQueueAttemptResponse] = []

    class Config:
        from_attributes = True
