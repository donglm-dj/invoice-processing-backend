"""
Example API Endpoint Usage
File: app/api/v1/endpoints/matching_results.py (example)
"""

from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_database
from app.database.schemas import (
    MatchGRLinkWithDetails,
    MatchPOLinkWithDetails,
)
from app.services.outbound.matching_result_reader import MatchingResultService

router = APIRouter(prefix="/matching/results", tags=["Matching Results"])


@router.get(
    "/po-links/{invoice_item_id}",
    response_model=List[MatchPOLinkWithDetails],
    summary="Get PO links for invoice item",
)
async def get_po_links_by_invoice_item(
    invoice_item_id: UUID,
    db: Session = Depends(get_database),
):
    """
    Get all PO links for a specific invoice item with extended details

    Extended fields from PO Item API:
    - po_number
    - item_number
    - material_number
    - plant
    - order_unit
    - tax_code
    """
    try:
        service = MatchingResultService(db)
        po_links = await service.get_po_links_by_invoice_item(invoice_item_id)
        return po_links

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch PO links: {str(e)}"
        )


@router.get(
    "/gr-links/{invoice_item_id}",
    response_model=List[MatchGRLinkWithDetails],
    summary="Get GR links for invoice item",
)
async def get_gr_links_by_invoice_item(
    invoice_item_id: UUID,
    db: Session = Depends(get_database),
):
    """
    Get all GR links for a specific invoice item with extended details

    Extended fields from GR Item API:
    - material_document_number
    - item_number
    - material_number
    - plant
    """
    try:
        service = MatchingResultService(db)
        gr_links = await service.get_gr_links_by_invoice_item(invoice_item_id)
        return gr_links

    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch GR links: {str(e)}"
        )
