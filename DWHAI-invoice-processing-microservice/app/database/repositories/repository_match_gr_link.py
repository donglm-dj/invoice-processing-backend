# app/database/repositories/repository_match_gr_link.py

"""
Match GR Link Repository - Enhanced for 1-N Allocation
"""

from typing import List, Optional
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.model_match_gr_link import ModelMatchGRLink
from app.database.schemas import MatchGRLinkCreate, MatchGRLinkUpdate
from app.utils.exceptions import DataAccessError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class MatchGRLinkRepository:
    """Repository for GR links with 1-N allocation support"""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self, link_data: MatchGRLinkCreate, created_by: str = "system"
    ) -> ModelMatchGRLink:
        """
        Create new GR link.

        Args:
            link_data: GR link data
            created_by: User who created the record

        Returns:
            Created GR link
        """
        try:
            db_link = ModelMatchGRLink(
                **link_data.model_dump(), created_by=created_by, updated_by=created_by
            )

            self.db.add(db_link)
            self.db.commit()
            self.db.refresh(db_link)

            logger.debug(
                f"Created GR link {db_link.match_id}: "
                f"gr_item={link_data.gr_item_id}, qty={link_data.allocated_quantity}"
            )
            return db_link

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to create GR link: {e}")
            raise DataAccessError(f"Failed to create GR link: {str(e)}")

    def bulk_create(
        self, links_data: List[MatchGRLinkCreate], created_by: str = "system"
    ) -> List[ModelMatchGRLink]:
        """
        Bulk create multiple GR links (more efficient for 1-N allocation).

        Args:
            links_data: List of GR link data
            created_by: User who created the records

        Returns:
            List of created GR links
        """
        try:
            db_links = []

            for link_data in links_data:
                db_link = ModelMatchGRLink(
                    **link_data.model_dump(),
                    created_by=created_by,
                    updated_by=created_by,
                )
                db_links.append(db_link)

            self.db.bulk_save_objects(db_links, return_defaults=True)
            self.db.commit()

            logger.debug(f"Bulk created {len(db_links)} GR links")
            return db_links

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to bulk create GR links: {e}")
            raise DataAccessError(f"Failed to bulk create GR links: {str(e)}")

    def get_by_id(self, match_id: UUID) -> Optional[ModelMatchGRLink]:
        """Get GR link by ID"""
        return (
            self.db.query(ModelMatchGRLink)
            .filter(
                ModelMatchGRLink.match_id == match_id,
                ModelMatchGRLink.is_active.is_(True),
            )
            .first()
        )

    def get_by_result_id(self, result_id: UUID) -> List[ModelMatchGRLink]:
        """
        Get all GR links for a match result (1-N allocation).

        Args:
            result_id: Match result ID

        Returns:
            List of GR links ordered by allocated quantity descending
        """
        return (
            self.db.query(ModelMatchGRLink)
            .filter(
                ModelMatchGRLink.result_id == result_id,
                ModelMatchGRLink.match_status == "active",
                ModelMatchGRLink.is_active.is_(True),
            )
            .order_by(ModelMatchGRLink.allocated_quantity.desc())
            .all()
        )

    def get_by_session_id(self, session_id: UUID) -> List[ModelMatchGRLink]:
        """Get GR links for a session"""
        return (
            self.db.query(ModelMatchGRLink)
            .filter(
                ModelMatchGRLink.session_id == session_id,
                ModelMatchGRLink.is_active.is_(True),
            )
            .all()
        )

    def get_by_invoice_item_id(self, invoice_item_id: UUID) -> List[ModelMatchGRLink]:
        """
        Get all active GR links for an invoice item.
        Useful for 3-way matching validation.
        """
        return (
            self.db.query(ModelMatchGRLink)
            .filter(
                ModelMatchGRLink.invoice_item_id == invoice_item_id,
                ModelMatchGRLink.match_status == "active",
                ModelMatchGRLink.is_active.is_(True),
            )
            .all()
        )

    def get_by_po_match_id(self, po_match_id: UUID) -> List[ModelMatchGRLink]:
        """
        Get GR links associated with a specific PO match.
        Useful for validating PO-GR-Invoice triangulation.
        """
        return (
            self.db.query(ModelMatchGRLink)
            .filter(
                ModelMatchGRLink.po_match_id == po_match_id,
                ModelMatchGRLink.match_status == "active",
                ModelMatchGRLink.is_active.is_(True),
            )
            .all()
        )

    def get_by_gr_item_id(self, gr_item_id: UUID) -> List[ModelMatchGRLink]:
        """
        Get all allocations using a specific GR item.
        Useful for tracking GR consumption across multiple invoices.
        """
        return (
            self.db.query(ModelMatchGRLink)
            .filter(
                ModelMatchGRLink.gr_item_id == gr_item_id,
                ModelMatchGRLink.match_status == "active",
                ModelMatchGRLink.is_active.is_(True),
            )
            .all()
        )

    def update(
        self, match_id: UUID, update_data: MatchGRLinkUpdate, updated_by: str = "system"
    ) -> Optional[ModelMatchGRLink]:
        """Update GR link"""
        try:
            db_link = self.get_by_id(match_id)

            if not db_link:
                return None

            update_dict = update_data.model_dump(exclude_unset=True)
            update_dict["updated_by"] = updated_by

            for field, value in update_dict.items():
                setattr(db_link, field, value)

            self.db.commit()
            self.db.refresh(db_link)

            logger.debug(f"Updated GR link {match_id}")
            return db_link

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to update GR link: {e}")
            raise DataAccessError(f"Failed to update GR link: {str(e)}")

    def deactivate(self, match_id: UUID, updated_by: str = "system") -> bool:
        """Deactivate GR link (soft delete)"""
        try:
            db_link = self.get_by_id(match_id)

            if not db_link:
                return False

            db_link.is_active = False
            db_link.match_status = "inactive"
            db_link.updated_by = updated_by
            db_link.updated_at = func.current_timestamp()

            self.db.commit()

            logger.debug(f"Deactivated GR link {match_id}")
            return True

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to deactivate GR link: {e}")
            raise DataAccessError(f"Failed to deactivate GR link: {str(e)}")

    def deactivate_by_result_id(
        self, result_id: UUID, updated_by: str = "system"
    ) -> int:
        """
        Deactivate all GR links for a result.
        Returns count of deactivated links.
        """
        try:
            count = (
                self.db.query(ModelMatchGRLink)
                .filter(
                    ModelMatchGRLink.result_id == result_id,
                    ModelMatchGRLink.is_active.is_(True),
                )
                .update(
                    {
                        "is_active": False,
                        "match_status": "inactive",
                        "updated_by": updated_by,
                        "updated_at": func.current_timestamp(),
                    }
                )
            )

            self.db.commit()

            logger.debug(f"Deactivated {count} GR links for result {result_id}")
            return count

        except Exception as e:
            self.db.rollback()
            logger.error(f"Failed to deactivate GR links: {e}")
            raise DataAccessError(f"Failed to deactivate GR links: {str(e)}")
