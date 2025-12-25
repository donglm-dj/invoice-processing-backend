# app/database/repositories/repository_match_result.py

"""
Match Result Repository - Enhanced for 1-N Allocation
"""

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database.models.model_match_result import ModelMatchResult
from app.database.schemas import MatchResultCreate, MatchResultUpdate
from app.utils.exceptions import DataAccessError, NotFoundError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class MatchResultRepository:
    """Repository for match results with 1-N allocation support"""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self, result_data: MatchResultCreate, created_by: str = "system"
    ) -> ModelMatchResult:
        """
        Create single match result (backward compatible).
        Use create_result_with_links() for full allocation support.
        """
        try:
            db_result = ModelMatchResult(
                **result_data.model_dump(), created_by=created_by, updated_by=created_by
            )

            self.db.add(db_result)
            self.db.commit()
            self.db.refresh(db_result)

            logger.debug(f"Created match result: {db_result.result_id}")
            return db_result

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to create match result: {e}")
            raise DataAccessError(f"Failed to create match result: {str(e)}")

    def get_by_session_id(
        self, session_id: uuid.UUID, include_links: bool = False
    ) -> List[ModelMatchResult]:
        """
        Get results for a session.

        Args:
            session_id: Session ID
            include_links: Whether to eager load PO/GR links

        Returns:
            List of match results
        """
        query = self.db.query(ModelMatchResult).filter(
            ModelMatchResult.session_id == session_id,
            ModelMatchResult.is_active.is_(True),
        )

        if include_links:
            query = query.options(
                joinedload(ModelMatchResult.po_links),
                joinedload(ModelMatchResult.gr_links),
            )

        return query.all()

    def get_by_result_id(
        self, result_id: uuid.UUID, include_links: bool = False
    ) -> Optional[ModelMatchResult]:
        """
        Get match result by result_id.

        Args:
            result_id: Result ID
            include_links: Whether to eager load PO/GR links

        Returns:
            Match result or None
        """
        query = self.db.query(ModelMatchResult).filter(
            ModelMatchResult.result_id == result_id,
            ModelMatchResult.is_active.is_(True),
        )

        if include_links:
            query = query.options(
                joinedload(ModelMatchResult.po_links),
                joinedload(ModelMatchResult.gr_links),
            )

        return query.first()

    def get_by_invoice_item_id(
        self, invoice_item_id: uuid.UUID, include_links: bool = False
    ) -> List[ModelMatchResult]:
        """
        Get results for an invoice item.

        Args:
            invoice_item_id: Invoice item ID
            include_links: Whether to eager load PO/GR links

        Returns:
            List of match results (ordered by creation date, newest first)
        """
        query = self.db.query(ModelMatchResult).filter(
            ModelMatchResult.invoice_item_id == invoice_item_id,
            ModelMatchResult.is_active.is_(True),
        )

        if include_links:
            query = query.options(
                joinedload(ModelMatchResult.po_links),
                joinedload(ModelMatchResult.gr_links),
            )

        return query.order_by(desc(ModelMatchResult.created_at)).all()

    def update(
        self,
        result_id: uuid.UUID,
        result_data: MatchResultUpdate,
        updated_by: str = "system",
    ) -> Optional[ModelMatchResult]:
        """
        Update match result.

        Args:
            result_id: Result ID to update
            result_data: Update data
            updated_by: User who updated the record

        Returns:
            Updated match result or None if not found
        """
        try:
            db_result = self.get_by_result_id(result_id)

            if not db_result:
                raise NotFoundError(f"Match result not found: {result_id}")

            update_data = result_data.model_dump(exclude_unset=True)
            for field, value in update_data.items():
                setattr(db_result, field, value)

            db_result.updated_by = updated_by
            db_result.updated_at = func.current_timestamp()

            self.db.commit()
            self.db.refresh(db_result)

            logger.debug(f"Updated match result {result_id}")
            return db_result

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to update match result: {e}")
            raise DataAccessError(f"Failed to update match result: {str(e)}")

    def get_session_summary(self, session_id: uuid.UUID) -> Dict[str, Any]:
        """
        Get summary statistics for a matching session.

        Args:
            session_id: Session ID

        Returns:
            Dictionary with summary statistics including allocation metrics
        """
        results = self.get_by_session_id(session_id, include_links=False)

        if not results:
            return {
                "session_id": str(session_id),
                "total_lines": 0,
                "matched_lines": 0,
                "partially_matched_lines": 0,
                "unmatched_lines": 0,
                "no_candidates_lines": 0,
                "match_rate": 0.0,
                "partial_match_rate": 0.0,
                "average_score": 0.0,
                "total_po_links": 0,
                "avg_links_per_line": 0.0,
                "max_links_per_line": 0,
                "requires_review": 0,
            }

        # Calculate statistics
        total_lines = len(results)
        status_counts = {
            "matched": 0,
            "partially_matched": 0,
            "unmatched": 0,
            "no_candidates": 0,
        }

        total_po_links = 0
        max_links = 0
        total_score = 0.0
        requires_review_count = 0

        for result in results:
            # Count by status
            status = result.matching_status
            status_counts[status] = status_counts.get(status, 0) + 1

            # Sum metrics
            total_po_links += result.total_po_matches
            max_links = max(max_links, result.total_po_matches)
            total_score += float(result.overall_line_score)

            # Check review requirement
            if (
                result.matching_status in ["partially_matched", "unmatched"]
                or not result.within_tolerance
            ):
                requires_review_count += 1

        avg_score = total_score / total_lines if total_lines > 0 else 0.0
        match_rate = (
            (status_counts["matched"] / total_lines * 100) if total_lines > 0 else 0.0
        )
        partial_match_rate = (
            (status_counts["partially_matched"] / total_lines * 100)
            if total_lines > 0
            else 0.0
        )
        avg_links = total_po_links / total_lines if total_lines > 0 else 0.0

        return {
            "session_id": str(session_id),
            "total_lines": total_lines,
            "matched_lines": status_counts["matched"],
            "partially_matched_lines": status_counts["partially_matched"],
            "unmatched_lines": status_counts["unmatched"],
            "no_candidates_lines": status_counts["no_candidates"],
            "match_rate": round(match_rate, 2),
            "partial_match_rate": round(partial_match_rate, 2),
            "average_score": round(avg_score, 3),
            "total_po_links": total_po_links,
            "avg_links_per_line": round(avg_links, 2),
            "max_links_per_line": max_links,
            "requires_review": requires_review_count,
        }

    def deactivate(self, result_id: uuid.UUID, updated_by: str = "system") -> bool:
        """
        Deactivate a match result (soft delete).

        Note: This does NOT cascade to PO/GR links.
        Use service layer to deactivate links separately if needed.

        Args:
            result_id: Result ID to deactivate
            updated_by: User who deactivated the record

        Returns:
            True if successful, False if not found
        """
        try:
            db_result = self.get_by_result_id(result_id)

            if not db_result:
                return False

            db_result.is_active = False
            db_result.updated_by = updated_by
            db_result.updated_at = func.current_timestamp()

            self.db.commit()

            logger.info(f"Deactivated match result {result_id}")
            return True

        except Exception as e:
            self.db.rollback()
            logger.error(f"Failed to deactivate match result: {e}")
            raise DataAccessError(f"Failed to deactivate match result: {str(e)}")
