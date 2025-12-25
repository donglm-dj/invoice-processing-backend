# app/services/inbound/service_match_result_creator.py

"""
Service helper for creating match results with PO/GR links.
Coordinates between result, PO link, and GR link repositories.
"""

import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.database.models.model_match_result import ModelMatchResult
from app.database.repositories.repository_match_gr_link import MatchGRLinkRepository
from app.database.repositories.repository_match_po_link import MatchPOLinkRepository
from app.database.repositories.repository_match_result import MatchResultRepository
from app.database.schemas import (
    MatchGRLinkCreate,
    MatchPOLinkCreate,
    MatchResultCreate,
)
from app.domain.enums import MatchTypeEnum
from app.utils.exceptions import DataAccessError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class MatchResultCreator:
    """
    Service for creating match results with N PO/GR links.
    Handles transactions across multiple repositories.
    """

    def __init__(self, db: Session):
        self.db = db
        self.result_repo = MatchResultRepository(db)
        self.po_link_repo = MatchPOLinkRepository(db)
        self.gr_link_repo = MatchGRLinkRepository(db)

    def create_result_with_links(
        self,
        session_id: uuid.UUID,
        invoice_item_id: uuid.UUID,
        line_result: Any,
        tolerance_check_result: Optional[Dict[str, Any]] = None,
        created_by: str = "system",
        context: Optional[Any] = None,
    ) -> ModelMatchResult:
        """
        Create match result with multiple PO/GR links.

        ✅ UPDATED for Phase 6:
        - Accepts InvoiceLineMatchResult from engine
        - Handles 1-N allocations via allocated_matches
        - Cache-aware PO/GR item fetching

        Args:
            session_id: Matching session ID
            invoice_item_id: Invoice item ID
            line_result: LineMatchingResult OR InvoiceLineMatchResult from engine
            tolerance_check_result: Optional tolerance check results
            created_by: User who created the record
            context: Optional MatchingProcessContext for cache-aware fetching

        Returns:
            Created ModelMatchResult with links
        """

        from app.utils.helpers import json_dumps_pretty
        from app.utils.tracer import trace_logger

        trace_logger.info(
            f"DONGLM-Display line_result\n{'='*80}\n{json_dumps_pretty(line_result.to_dict())}\n{'='*80}"
        )
        
        try:
            # ============================================================
            # Step 1: Create main result record
            # ============================================================
            result_data = self._build_result_data(
                session_id=session_id,
                invoice_item_id=invoice_item_id,
                line_result=line_result,
                tolerance_check_result=tolerance_check_result,
            )

            result_create = MatchResultCreate(**result_data)
            db_result = self.result_repo.create(result_create, created_by=created_by)

            logger.debug(
                f"Created match result {db_result.result_id} for invoice item {invoice_item_id}: "
                f"status={line_result.match_result if hasattr(line_result, 'match_result') else line_result.matching_status}"
            )

            # ============================================================
            # Step 2: Create PO links (1-N) - UPDATED
            # ============================================================
            po_links = self._create_po_links(
                result_id=db_result.result_id,
                session_id=session_id,
                line_result=line_result,
                created_by=created_by,
                context=context,
            )

            logger.debug(
                f"Created {len(po_links)} PO link(s) for result {db_result.result_id}"
            )

            # ============================================================
            # Step 3: Create GR links if 3-way matching - UPDATED
            # ============================================================
            gr_links = self._create_gr_links(
                result_id=db_result.result_id,
                session_id=session_id,
                line_result=line_result,
                po_links=po_links,
                created_by=created_by,
                context=context,
            )
            logger.debug(
                f"Created {len(gr_links)} GR link(s) for result {db_result.result_id}"
            )

            return db_result

        except Exception as e:
            logger.error(f"Failed to create result with links: {e}", exc_info=True)
            raise DataAccessError(f"Failed to create match result with links: {str(e)}")

    def _build_result_data(
        self,
        session_id: uuid.UUID,
        invoice_item_id: uuid.UUID,
        line_result: Any,
        tolerance_check_result: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Build match result data dictionary

        ✅ UPDATED: Handles both LineMatchingResult and InvoiceLineMatchResult
        """
        # ============================================================
        # Extract allocated_matches (1-N support)
        # ============================================================
        allocated_matches = []
        if hasattr(line_result, "allocated_matches") and line_result.allocated_matches:
            allocated_matches = line_result.allocated_matches

        # ============================================================
        # Count PO matches
        # ============================================================
        total_po_matches = len(allocated_matches) if allocated_matches else 0        

        # ============================================================
        # Count GR matches
        # ============================================================
        total_gr_matches = 0

        for match in allocated_matches:
            # ✅ NEW: Check for gr_details first (new structure)
            if hasattr(match, "gr_details") and match.gr_details:
                # Count all GRs in gr_details list
                if isinstance(match.gr_details, list):
                    total_gr_matches += len(match.gr_details)
                else:
                    # Safeguard: gr_details exists but not a list
                    logger.warning(
                        f"gr_details is not a list for match {match.po_item_id}, "
                        f"type: {type(match.gr_details)}"
                    )

        # ============================================================
        # Extract totals (from line_result or allocated_matches)
        # ============================================================
        total_allocated_qty = Decimal("0")
        total_allocated_amt = Decimal("0")
        remaining_qty = Decimal("0")
        remaining_amt = Decimal("0")

        # Try to get from line_result attributes first
        if hasattr(line_result, "allocated_quantity"):
            total_allocated_qty = Decimal(
                str(line_result.allocated_quantity or 0)
            )

        if hasattr(line_result, "allocated_amount"):
            total_allocated_amt = Decimal(str(line_result.allocated_amount or 0))

        if hasattr(line_result, "remaining_quantity"):
            remaining_qty = Decimal(str(line_result.remaining_quantity or 0))

        if hasattr(line_result, "remaining_amount"):
            remaining_amt = Decimal(str(line_result.remaining_amount or 0))

        # ============================================================
        # Extract match score
        # ============================================================
        best_match_score = None
        if hasattr(line_result, "best_match_score"):
            best_match_score = float(line_result.best_match_score)
        elif hasattr(line_result, "match_score"):
            best_match_score = float(line_result.match_score)
        elif allocated_matches:
            best_match_score = float(allocated_matches[0].match_score)

        # ============================================================
        # Extract matching status
        # ============================================================
        matching_status = None
        if hasattr(line_result, "matching_status"):
            matching_status = line_result.matching_status

        # ============================================================
        # Build result data
        # ============================================================
        result_data = {
            "session_id": session_id,
            "invoice_item_id": invoice_item_id,
            "total_po_matches": total_po_matches,
            "total_gr_matches": total_gr_matches,
            "best_match_score": best_match_score,
            "overall_line_score": best_match_score,
            "matching_status": matching_status,
            "total_allocated_quantity": total_allocated_qty,
            "total_allocated_amount": total_allocated_amt,
            "remaining_quantity": remaining_qty,
            "remaining_amount": remaining_amt,
            "within_tolerance": True,  # Will be updated by tolerance checker
        }

        # Add tolerance check results if provided
        if tolerance_check_result:
            result_data.update(
                {
                    "total_quantity_variance": tolerance_check_result.get(
                        "quantity_variance"
                    ),
                    "total_price_variance": tolerance_check_result.get(
                        "price_variance"
                    ),
                    "total_amount_variance": tolerance_check_result.get(
                        "amount_variance"
                    ),
                    "within_tolerance": tolerance_check_result.get(
                        "within_tolerance", True
                    ),
                    "tolerance_issues": tolerance_check_result.get("issues"),
                }
            )

        return result_data

    
    def _create_po_links(
        self,
        result_id: uuid.UUID,
        session_id: uuid.UUID,
        line_result: Any,
        created_by: str,
        context: Optional[Any] = None,
    ) -> List[Any]:
        """
        Create PO links for allocated matches (1-N support)

        ✅ UPDATED for Phase 6:
        - Handles allocated_matches list
        - Cache-aware PO item fetching via context
        - Backward compatible with single po_item_id
        """
        po_links = []
        
        if hasattr(line_result, "allocated_matches") and line_result.allocated_matches:
            logger.debug(
                f"Creating {len(line_result.allocated_matches)} PO links from allocations"
            )            
        
            for idx, match in enumerate(line_result.allocated_matches, 1):
                try:
                    po_link = self._create_po_link_from_match(
                        result_id=result_id,
                        session_id=session_id,
                        invoice_item_id=line_result.invoice_item_id,
                        match=match,
                        created_by=created_by,
                        context=context,
                    )

                    if po_link:
                        po_links.append(po_link)

                except Exception as e:
                    logger.error(
                        f"Failed to create PO link {idx} from allocation: {e}",
                        exc_info=True,
                    )
                    continue        

        return po_links

    def _create_po_link_from_match(
        self,
        result_id: uuid.UUID,
        session_id: uuid.UUID,
        invoice_item_id: uuid.UUID,
        match: Any,
        created_by: str,
        context: Optional[Any] = None,
    ) -> Optional[Any]:
        """
        Create single PO link from a MatchCandidate

        ✅ NEW: Cache-aware PO item fetching
        """
                    
        try:
            po_item_id = match.po_item_id
            if not po_item_id:
                logger.warning("Match missing po_item_id, skipping")
                return None

            # ============================================================
            # Fetch PO item (cache-aware if context available)
            # ============================================================
            po_item_data = None

            if context:
                po_item_data = context.get_po_item(str(po_item_id))
                if po_item_data:
                    logger.debug(f"✅ PO item cache HIT: {po_item_id}")
                else:
                    logger.debug(f"❌ PO item cache MISS: {po_item_id}")

            # Fallback to direct fetch (synchronous - we're in repo layer)
            if not po_item_data:
                # ⚠️ Note: This is synchronous - if context not available,
                # we'd need to fetch via ERP client (requires refactoring to async)
                logger.warning(
                    f"PO item {po_item_id} not in cache and cannot fetch synchronously. "
                    f"Skipping link creation."
                )
                return None

            # ============================================================
            # Extract PO header ID
            # ============================================================
            po_id = po_item_data.get("po_id")
            if not po_id:
                logger.error(f"PO item missing po_id: {po_item_data}")
                return None

            if isinstance(po_id, str):
                po_id = uuid.UUID(po_id)

            # ============================================================
            # Create PO link
            # ============================================================
            link_data = MatchPOLinkCreate(
                session_id=session_id,
                invoice_item_id=invoice_item_id,
                po_id=po_id,
                po_item_id=po_item_id,
                result_id=result_id,
                match_score=Decimal(str(match.score)),                
                score_components=match.score_components,
                allocation_rank=match.rank,
                allocation_reason=match.allocation_reason,                
                match_type=MatchTypeEnum.AUTO,
                allocated_quantity=Decimal(str(match.po_allocated_quantity or 0)),
                allocated_amount=Decimal(str(match.allocated_amount or 0)),
            )

            po_link = self.po_link_repo.create(link_data, created_by=created_by)

            logger.debug(
                f"Created PO link {po_link.match_id}: "
                f"po_item={po_item_id}, qty={link_data.allocated_quantity}"
            )

            return po_link

        except Exception as e:
            logger.error(f"Error creating PO link from match: {e}", exc_info=True)
            return None    

    def _create_gr_links(
        self,
        result_id: uuid.UUID,
        session_id: uuid.UUID,
        line_result: Any,
        po_links: List[Any],
        created_by: str,
        context: Optional[Any] = None,
    ) -> List[Any]:
        """
        Create GR links for 3-way matches (1-N support)

        ✅ UPDATED for gr_details support:
        - Handles multiple GR items per PO allocation via gr_details
        - Backward compatible with single gr_item_id
        - Cache-aware GR item fetching

        Args:
            result_id: Match result ID
            session_id: Matching session ID
            line_result: Line matching result with allocated_matches
            po_links: Created PO links for mapping
            created_by: User who created the record
            context: Optional context for cache-aware fetching

        Returns:
            List of created GR links
        """
        gr_links = []

        # Build PO item ID to PO link ID mapping
        po_link_map = {str(link.po_item_id): link.match_id for link in po_links}

        # ============================================================
        # NEW: Handle allocated_matches with gr_details (1-N GR per PO)
        # ============================================================
        if hasattr(line_result, "allocated_matches") and line_result.allocated_matches:
            for allocation_idx, match in enumerate(line_result.allocated_matches, 1):
                logger.debug(
                    f"Processing allocation {allocation_idx}/{len(line_result.allocated_matches)}: "
                    f"po_item={match.po_item_id}"
                )

                # --------------------------------------------------------
                # Priority 1: Process gr_details (NEW structure)
                # --------------------------------------------------------
                if hasattr(match, "gr_details") and match.gr_details:
                    logger.debug(
                        f"Found {len(match.gr_details)} GR items in gr_details for allocation {allocation_idx}"
                    )

                    for gr_idx, gr_detail in enumerate(match.gr_details, 1):
                        try:
                            gr_link = self._create_gr_link_from_detail(
                                result_id=result_id,
                                session_id=session_id,
                                invoice_item_id=line_result.invoice_item_id,
                                match=match,
                                gr_detail=gr_detail,
                                po_link_map=po_link_map,
                                created_by=created_by,
                                context=context,
                            )

                            if gr_link:
                                gr_links.append(gr_link)
                                logger.debug(
                                    f"✅ Created GR link {gr_idx}/{len(match.gr_details)} "
                                    f"for allocation {allocation_idx}"
                                )

                        except Exception as e:
                            logger.error(
                                f"Failed to create GR link {gr_idx} from gr_details "
                                f"(allocation {allocation_idx}): {e}",
                                exc_info=True,
                            )
                            continue                

                else:
                    logger.debug(
                        f"No GR data found for allocation {allocation_idx} "
                        f"(neither gr_details nor gr_item_id)"
                    )        

        return gr_links

    def _create_gr_link_from_detail(
        self,
        result_id: uuid.UUID,
        session_id: uuid.UUID,
        invoice_item_id: uuid.UUID,
        match: Any,
        gr_detail: Any,  
        po_link_map: Dict[str, uuid.UUID],
        created_by: str,
        context: Optional[Any] = None,
    ) -> Optional[Any]:
        """
        Create single GR link from a GR detail item (NEW structure)

        ✅ NEW method for gr_details support

        Args:
            result_id: Match result ID
            session_id: Matching session ID
            invoice_item_id: Invoice item ID
            match: Parent MatchCandidate containing this GR
            gr_detail: Single GR detail dict with gr_item_id, gr_quantity, gr_amount, etc.
            po_link_map: Mapping of po_item_id -> po_match_id
            created_by: User who created the record
            context: Optional context for cache-aware fetching

        Returns:
            Created GR link or None if failed
        """
        try:
            # ============================================================
            # Extract GR item ID from gr_detail
            # ============================================================
            gr_item_id = gr_detail.get("gr_item_id")
            if not gr_item_id:
                logger.warning("GR detail missing gr_item_id, skipping")
                return None

            # Convert to UUID if string
            if isinstance(gr_item_id, str):
                gr_item_id = uuid.UUID(gr_item_id)

            # ============================================================
            # Fetch GR item data (cache-aware if context available)
            # ============================================================
            gr_item_data = None

            if context:
                gr_item_data = context.get_gr_item(str(gr_item_id))
                if gr_item_data:
                    logger.debug(f"✅ GR item cache HIT: {gr_item_id}")
                else:
                    logger.debug(f"❌ GR item cache MISS: {gr_item_id}")

            # Fallback: use gr_detail as minimal data if cache miss
            if not gr_item_data:
                logger.debug(
                    f"Using gr_detail as fallback for GR item {gr_item_id} "
                    f"(cache not available)"
                )
                gr_item_data = gr_detail

            # ============================================================
            # Extract GR header ID
            # ============================================================
            gr_id = gr_item_data.get("gr_id")

            # Fallback: try to construct from gr_number if gr_id not available
            if not gr_id and gr_detail.get("gr_number"):
                logger.warning(
                    f"GR item {gr_item_id} missing gr_id, attempting lookup by gr_number"
                )
                # TODO: Implement gr_number -> gr_id lookup if needed
                # For now, skip this GR link
                return None

            if not gr_id:
                logger.error(f"Cannot determine gr_id for GR item {gr_item_id}")
                return None

            if isinstance(gr_id, str):
                gr_id = uuid.UUID(gr_id)

            # ============================================================
            # Find corresponding PO link
            # ============================================================
            po_match_id = po_link_map.get(str(match.po_item_id))
            if not po_match_id:
                logger.warning(
                    f"No PO link found for po_item_id={match.po_item_id}, "
                    f"GR link will have no PO reference"
                )

            # ============================================================
            # Extract quantities from gr_detail
            # ============================================================
            gr_quantity = Decimal(str(gr_detail.get("gr_quantity", 0)))
            gr_amount = Decimal(str(gr_detail.get("gr_amount", 0)))

            gr_number = gr_detail.get("gr_number", "")
            gr_item_number = gr_detail.get("gr_item_number", "")
            gr_movement_type = gr_detail.get("movement_type", "")
            reference_document_number = gr_detail.get("reference_document_number", "")
            reference_item = gr_detail.get("reference_item", "")

            # Use match-level allocations as fallback
            if gr_quantity == 0 and hasattr(match, "po_allocated_quantity"):
                gr_quantity = Decimal(str(match.po_allocated_quantity or 0))

            if gr_amount == 0 and hasattr(match, "allocated_amount"):
                gr_amount = Decimal(str(match.allocated_amount or 0))

            # ============================================================
            # Create GR link
            # ============================================================
            link_data = MatchGRLinkCreate(
                session_id=session_id,
                invoice_item_id=invoice_item_id,
                gr_id=gr_id,
                gr_item_id=gr_item_id,
                result_id=result_id,
                po_match_id=po_match_id,
                match_score=Decimal(str(match.score)),
                match_type=MatchTypeEnum.AUTO,
                allocated_quantity=gr_quantity,
                allocated_amount=gr_amount,
                gr_number=gr_number,
                gr_item_number=gr_item_number,
                gr_movement_type=gr_movement_type,
                reference_document_number=reference_document_number,
                reference_item=reference_item,
            )

            gr_link = self.gr_link_repo.create(link_data, created_by=created_by)

            logger.debug(
                f"Created GR link {gr_link.match_id}: "
                f"gr_item={gr_item_id}, gr_number={gr_detail.get('gr_number')}, "
                f"qty={gr_quantity}, amt={gr_amount}, movement_type={gr_detail.get('movement_type')}"
            )

            return gr_link

        except Exception as e:
            logger.error(
                f"Error creating GR link from gr_detail (gr_item_id={gr_detail.get('gr_item_id')}): {e}",
                exc_info=True,
            )
            return None    

    def _extract_po_id(self, match: Any) -> Optional[uuid.UUID]:
        """Extract PO ID from match (handle different attribute names)"""
        # Try different possible attribute names
        for attr in ["po_id", "po_header_id", "purchase_order_id"]:
            if hasattr(match, attr):
                po_id = getattr(match, attr)
                if po_id:
                    return po_id
        return None

    def _extract_gr_id(self, match: Any) -> Optional[uuid.UUID]:
        """Extract GR ID from match (handle different attribute names)"""
        # Try different possible attribute names
        for attr in ["gr_id", "gr_header_id", "goods_receipt_id"]:
            if hasattr(match, attr):
                gr_id = getattr(match, attr)
                if gr_id:
                    return gr_id
        return None

    def bulk_create_results_with_links(
        self,
        session_id: uuid.UUID,
        line_results: List[Any],
        created_by: str = "system",
    ) -> List[ModelMatchResult]:
        """
        Bulk create multiple match results with links.
        More efficient for batch processing.

        Args:
            session_id: Matching session ID
            line_results: List of LineMatchingResult objects
            created_by: User who created the records

        Returns:
            List of created match results
        """
        created_results = []

        for line_result in line_results:
            try:
                result = self.create_result_with_links(
                    session_id=session_id,
                    invoice_item_id=line_result.invoice_item_id,
                    line_result=line_result,
                    tolerance_check_result=None,
                    created_by=created_by,
                )
                created_results.append(result)

            except Exception as e:
                logger.error(
                    f"Failed to create result for invoice item {line_result.invoice_item_id}: {e}",
                    exc_info=True,
                )
                # Continue with other results
                continue

        logger.info(
            f"Bulk created {len(created_results)}/{len(line_results)} match results "
            f"for session {session_id}"
        )

        return created_results

    def deactivate_result_with_links(
        self,
        result_id: uuid.UUID,
        updated_by: str = "system",
    ) -> bool:
        """
        Deactivate a match result and all its PO/GR links.

        Args:
            result_id: Result ID to deactivate
            updated_by: User who deactivated the record

        Returns:
            True if successful, False if not found
        """
        try:
            # Get result to check existence
            db_result = self.result_repo.get_by_result_id(result_id)

            if not db_result:
                logger.warning(f"Result {result_id} not found for deactivation")
                return False

            # Deactivate PO links
            po_count = self.po_link_repo.deactivate_by_result_id(
                result_id, updated_by=updated_by
            )

            # Deactivate GR links
            gr_count = self.gr_link_repo.deactivate_by_result_id(
                result_id, updated_by=updated_by
            )

            # Deactivate main result
            success = self.result_repo.deactivate(result_id, updated_by=updated_by)

            if success:
                logger.info(
                    f"Deactivated match result {result_id} with "
                    f"{po_count} PO links and {gr_count} GR links"
                )

            return success

        except Exception as e:
            logger.error(f"Failed to deactivate result with links: {e}", exc_info=True)
            raise DataAccessError(f"Failed to deactivate result: {str(e)}")
