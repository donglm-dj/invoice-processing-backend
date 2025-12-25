# app/schemas/invoice.py

"""
Pydantic schemas for API request/response validation
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class InvoiceVerificationRequest(BaseModel):
    """Request schema for single invoice verification"""

    vendor_tax_code: str = Field(
        ..., min_length=10, max_length=20, description="Mã số thuế người bán"
    )
    invoice_type: str = Field(..., description="Loại hóa đơn")
    invoice_series: str = Field(..., description="Ký hiệu hóa đơn")
    invoice_number: str = Field(..., description="Số hóa đơn")
    total_vat_amount: Decimal = Field(..., ge=0, description="Tổng tiền thuế GTGT")
    total_amount_after_vat: Decimal = Field(..., ge=0, description="Tổng tiền sau thuế")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "vendor_tax_code": "0123456789",
                "invoice_type": "Hóa đơn điện tử",
                "invoice_series": "C24TKT",
                "invoice_number": "0000123",
                "total_vat_amount": 100000,
                "total_amount_after_vat": 1100000,
            }
        }
    )


class BusinessStatusRequest(BaseModel):
    """Request schema for business status check"""

    vendor_tax_code: str = Field(..., min_length=10, max_length=20)


class InvoiceVerificationResponse(BaseModel):
    """Response schema for invoice verification"""

    success: bool
    invoice_series: str
    invoice_number: str
    vendor_tax_code: str
    verification_result: str
    verified_at: datetime
    message: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class BusinessStatusResponse(BaseModel):
    """Response schema for business status check"""

    vendor_tax_code: str
    is_active: bool
    status_text: Optional[str] = None
    checked_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BatchProcessRequest(BaseModel):
    """Request schema for batch processing"""

    batch_size: Optional[int] = Field(default=10, ge=1, le=100)
    matching_status_filter: str = Field(default="NOT_MATCH")


class BatchProcessResponse(BaseModel):
    """Response schema for batch processing"""

    total_processed: int
    successful: int
    failed: int
    processing_time_seconds: float
    results: list[InvoiceVerificationResponse]


class HealthCheckResponse(BaseModel):
    """Health check response"""

    status: str
    timestamp: datetime
    version: str
    database_connected: bool
    openai_available: bool
