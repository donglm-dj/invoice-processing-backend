from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class schemaIngestionPurchaseOrdersRequest(BaseModel):
    start_date: Optional[date] = Field(
        default_factory=date.today, description="Start date for PO extraction"
    )
    end_date: Optional[date] = Field(
        default_factory=date.today, description="End date for PO extraction"
    )
    company_code: Optional[str] = Field(
        default="1000", description="SAP company code filter"
    )
    batch_size: int = Field(default=1000, description="Batch size for processing")
    run_in_background: bool = Field(False, description="Run job in background")


class schemaIngestionGoodsReceiptsRequest(BaseModel):
    start_date: Optional[date] = Field(
        default_factory=date.today, description="Start date for GR extraction"
    )
    end_date: Optional[date] = Field(
        default_factory=date.today, description="End date for GR extraction"
    )
    company_code: Optional[str] = Field(
        default="1000", description="SAP company code filter"
    )
    purchase_order: Optional[str] = Field(None, description="Filter by PO number")
    material_doc: Optional[str] = Field(
        None, description="Filter by material document number"
    )
    batch_size: int = Field(default=1000, description="Batch size for processing")
    run_in_background: bool = Field(False, description="Run job in background")
