"""
Matching Result Service
File: app/services/outbound/matching_result.py
"""

from typing import Any, List
from uuid import UUID

from sqlalchemy.orm import Session

from app.clients.client_erp_integration_service import (
    ERPIntegrationServiceClient,
    get_erp_integration_service_client,
)
from app.database.repositories import (
    MatchGRLinkRepository,
    MatchPOLinkRepository,
)
from app.database.schemas import (
    MatchGRLinkWithDetails,
    MatchPOLinkWithDetails,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class MatchingResultService:
    """Service for handling matching results with extended information"""

    def __init__(self, db: Session):
        self.db = db
        self.po_link_repo = MatchPOLinkRepository(db)
        self.gr_link_repo = MatchGRLinkRepository(db)
        self.erp_integration_client: ERPIntegrationServiceClient = (
            get_erp_integration_service_client()
        )

    async def get_po_links_by_invoice_item(
        self, invoice_item_id: UUID
    ) -> List[MatchPOLinkWithDetails]:
        """
        Get PO links for an invoice item with extended PO item details

        Args:
            invoice_item_id: Invoice item identifier

        Returns:
            List of PO links with extended details
        """
        try:
            logger.info(f"Fetching PO links for invoice item: {invoice_item_id}")

            # Get PO links from repository
            po_links = self.po_link_repo.get_by_invoice_item_id(invoice_item_id)

            if not po_links:
                logger.info(f"No PO links found for invoice item: {invoice_item_id}")
                return []

            # Enrich with PO item details from API
            enriched_links = []
            for po_link in po_links:
                try:
                    # Call API to get PO item details
                    po_item = await self.erp_integration_client.get_po_item(
                        po_link.po_item_id
                    )

                    # Build response with extended fields
                    link_dict: dict[str, Any] = {
                        "match_id": po_link.match_id,
                        "session_id": po_link.session_id,
                        "invoice_item_id": po_link.invoice_item_id,
                        "po_id": po_link.po_id,
                        "po_item_id": po_link.po_item_id,
                        "result_id": po_link.result_id,
                        "match_score": po_link.match_score,
                        "match_type": po_link.match_type,
                        "match_status": po_link.match_status,
                        "allocated_quantity": po_link.allocated_quantity,
                        "allocated_amount": po_link.allocated_amount,
                        "quantity_variance": po_link.quantity_variance,
                        "price_variance": po_link.price_variance,
                        "amount_variance": po_link.amount_variance,
                        "within_tolerance": po_link.within_tolerance,
                        "tolerance_violations": po_link.tolerance_violations,
                        "is_active": po_link.is_active,
                        "created_at": po_link.created_at,
                        "updated_at": po_link.updated_at,
                        "created_by": po_link.created_by,
                        "updated_by": po_link.updated_by,
                    }

                    # Add extended PO item fields if available
                    if po_item:
                        link_dict.update(
                            {
                                "po_number": po_item.get("po_number"),
                                "item_number": po_item.get("item_number"),
                                "material_number": po_item.get("material_number"),
                                "plant": po_item.get("plant"),
                                "order_unit": po_item.get("order_unit"),
                                "tax_code": po_item.get("tax_code"),
                            }
                        )
                    else:
                        logger.warning(
                            f"Could not fetch PO item details for po_item_id: {po_link.po_item_id}"
                        )
                        link_dict.update(
                            {
                                "po_number": None,
                                "item_number": None,
                                "material_number": None,
                                "plant": None,
                                "order_unit": None,
                                "tax_code": None,
                            }
                        )

                    enriched_links.append(MatchPOLinkWithDetails(**link_dict))

                except Exception as e:
                    logger.error(
                        f"Failed to enrich PO link {po_link.match_id}: {str(e)}"
                    )
                    # Continue with next link even if one fails
                    continue

            logger.info(
                f"Successfully fetched {len(enriched_links)} enriched PO links for invoice item: {invoice_item_id}"
            )
            return enriched_links

        except Exception as e:
            logger.error(
                f"Failed to get PO links for invoice item {invoice_item_id}: {str(e)}",
                exc_info=True,
            )
            raise

    async def get_gr_links_by_invoice_item(
        self, invoice_item_id: UUID
    ) -> List[MatchGRLinkWithDetails]:
        """
        Get GR links for an invoice item with extended GR item details

        Args:
            invoice_item_id: Invoice item identifier

        Returns:
            List of GR links with extended details
        """
        try:
            logger.info(f"Fetching GR links for invoice item: {invoice_item_id}")

            # Get GR links from repository
            gr_links = self.gr_link_repo.get_by_invoice_item_id(invoice_item_id)

            if not gr_links:
                logger.info(f"No GR links found for invoice item: {invoice_item_id}")
                return []

            # Enrich with GR item details from API
            enriched_links = []
            for gr_link in gr_links:
                try:
                    # Call API to get GR item details
                    gr_item = await self.erp_integration_client.get_gr_item(
                        gr_link.gr_item_id
                    )

                    # Build response with extended fields
                    link_dict: dict[str, Any] = {
                        "match_id": gr_link.match_id,
                        "session_id": gr_link.session_id,
                        "invoice_item_id": gr_link.invoice_item_id,
                        "gr_id": gr_link.gr_id,
                        "gr_item_id": gr_link.gr_item_id,
                        "result_id": gr_link.result_id,
                        "po_match_id": gr_link.po_match_id,
                        "match_score": gr_link.match_score,
                        "match_type": gr_link.match_type,
                        "match_status": gr_link.match_status,
                        "allocated_quantity": gr_link.allocated_quantity,
                        "allocated_amount": gr_link.allocated_amount,
                        "quantity_variance": gr_link.quantity_variance,
                        "price_variance": gr_link.price_variance,
                        "amount_variance": gr_link.amount_variance,
                        "within_tolerance": gr_link.within_tolerance,
                        "tolerance_violations": gr_link.tolerance_violations,
                        "is_active": gr_link.is_active,
                        "created_at": gr_link.created_at,
                        "updated_at": gr_link.updated_at,
                        "created_by": gr_link.created_by,
                        "updated_by": gr_link.updated_by,
                    }

                    # Add extended GR item fields if available
                    if gr_item:
                        link_dict.update(
                            {
                                "material_document_number": gr_item.get(
                                    "material_document_number"
                                ),
                                "item_number": gr_item.get("item_number"),
                                "material_number": gr_item.get("material_number"),
                                "plant": gr_item.get("plant"),
                            }
                        )
                    else:
                        logger.warning(
                            f"Could not fetch GR item details for gr_item_id: {gr_link.gr_item_id}"
                        )
                        link_dict.update(
                            {
                                "material_document_number": None,
                                "item_number": None,
                                "material_number": None,
                                "plant": None,
                            }
                        )

                    enriched_links.append(MatchGRLinkWithDetails(**link_dict))

                except Exception as e:
                    logger.error(
                        f"Failed to enrich GR link {gr_link.match_id}: {str(e)}"
                    )
                    # Continue with next link even if one fails
                    continue

            logger.info(
                f"Successfully fetched {len(enriched_links)} enriched GR links for invoice item: {invoice_item_id}"
            )
            return enriched_links

        except Exception as e:
            logger.error(
                f"Failed to get GR links for invoice item {invoice_item_id}: {str(e)}",
                exc_info=True,
            )
            raise
