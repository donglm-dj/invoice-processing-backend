# app/database/repositories/repository_match_po_link.py

"""
Match PO Link Repository - Enhanced for 1-N Allocation
"""

from typing import List, Optional
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.model_match_po_link import ModelMatchPOLink
from app.database.schemas import MatchPOLinkCreate, MatchPOLinkUpdate
from app.utils.exceptions import DataAccessError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class MatchPOLinkRepository:
    """Repository for PO links with 1-N allocation support"""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self, link_data: MatchPOLinkCreate, created_by: str = "system"
    ) -> ModelMatchPOLink:
        """
        Create new PO link.

        Args:
            link_data: PO link data
            created_by: User who created the record

        Returns:
            Created PO link
        """
        try:
            db_link = ModelMatchPOLink(
                **link_data.model_dump(), created_by=created_by, updated_by=created_by
            )

            self.db.add(db_link)
            self.db.commit()
            self.db.refresh(db_link)

            logger.debug(
                f"Created PO link {db_link.match_id}: "
                f"po_item={link_data.po_item_id}, qty={link_data.allocated_quantity}"
            )
            return db_link

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to create PO link: {e}")
            raise DataAccessError(f"Failed to create PO link: {str(e)}")

    def bulk_create(
        self, links_data: List[MatchPOLinkCreate], created_by: str = "system"
    ) -> List[ModelMatchPOLink]:
        """
        Bulk create multiple PO links (more efficient for 1-N allocation).

        Args:
            links_data: List of PO link data
            created_by: User who created the records

        Returns:
            List of created PO links
        """
        try:
            db_links = []

            for link_data in links_data:
                db_link = ModelMatchPOLink(
                    **link_data.model_dump(),
                    created_by=created_by,
                    updated_by=created_by,
                )
                db_links.append(db_link)

            self.db.bulk_save_objects(db_links, return_defaults=True)
            self.db.commit()

            logger.debug(f"Bulk created {len(db_links)} PO links")
            return db_links

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to bulk create PO links: {e}")
            raise DataAccessError(f"Failed to bulk create PO links: {str(e)}")

    def get_by_id(self, match_id: UUID) -> Optional[ModelMatchPOLink]:
        """Get PO link by ID"""
        return (
            self.db.query(ModelMatchPOLink)
            .filter(
                ModelMatchPOLink.match_id == match_id,
                ModelMatchPOLink.is_active.is__(True),
            )
            .first()
        )

    def get_by_result_id(self, result_id: UUID) -> List[ModelMatchPOLink]:
        """
        Get all PO links for a match result (1-N allocation).

        Args:
            result_id: Match result ID

        Returns:
            List of PO links ordered by allocated quantity descending
        """
        return (
            self.db.query(ModelMatchPOLink)
            .filter(
                ModelMatchPOLink.result_id == result_id,
                ModelMatchPOLink.match_status == "active",
                ModelMatchPOLink.is_active.is_(True),
            )
            .order_by(ModelMatchPOLink.allocated_quantity.desc())
            .all()
        )

    def get_by_session_id(self, session_id: UUID) -> List[ModelMatchPOLink]:
        """Get PO links for a session"""
        return (
            self.db.query(ModelMatchPOLink)
            .filter(
                ModelMatchPOLink.session_id == session_id,
                ModelMatchPOLink.is_active.is_(True),
            )
            .all()
        )

    def get_by_invoice_item_id(self, invoice_item_id: UUID) -> List[ModelMatchPOLink]:
        """
        Get all active PO links for an invoice item.
        Useful for checking current allocation status.
        """
        return (
            self.db.query(ModelMatchPOLink)
            .filter(
                ModelMatchPOLink.invoice_item_id == invoice_item_id,
                ModelMatchPOLink.match_status == "active",
                ModelMatchPOLink.is_active.is_(True),
            )
            .all()
        )

    def get_by_po_item_id(self, po_item_id: UUID) -> List[ModelMatchPOLink]:
        """
        Get all allocations using a specific PO item.
        Useful for tracking PO consumption across multiple invoices.
        """
        return (
            self.db.query(ModelMatchPOLink)
            .filter(
                ModelMatchPOLink.po_item_id == po_item_id,
                ModelMatchPOLink.match_status == "active",
                ModelMatchPOLink.is_active.is_(True),
            )
            .all()
        )

    def update(
        self, match_id: UUID, update_data: MatchPOLinkUpdate, updated_by: str = "system"
    ) -> Optional[ModelMatchPOLink]:
        """Update PO link"""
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

            logger.debug(f"Updated PO link {match_id}")
            return db_link

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to update PO link: {e}")
            raise DataAccessError(f"Failed to update PO link: {str(e)}")

    def deactivate(self, match_id: UUID, updated_by: str = "system") -> bool:
        """Deactivate PO link (soft delete)"""
        try:
            db_link = self.get_by_id(match_id)

            if not db_link:
                return False

            db_link.is_active = False
            db_link.match_status = "inactive"
            db_link.updated_by = updated_by
            db_link.updated_at = func.current_timestamp()

            self.db.commit()

            logger.debug(f"Deactivated PO link {match_id}")
            return True

        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"Failed to deactivate PO link: {e}")
            raise DataAccessError(f"Failed to deactivate PO link: {str(e)}")

    def deactivate_by_result_id(
        self, result_id: UUID, updated_by: str = "system"
    ) -> int:
        """
        Deactivate all PO links for a result.
        Returns count of deactivated links.
        """
        try:
            count = (
                self.db.query(ModelMatchPOLink)
                .filter(
                    ModelMatchPOLink.result_id == result_id,
                    ModelMatchPOLink.is_active.is_(True),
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

            logger.debug(f"Deactivated {count} PO links for result {result_id}")
            return count

        except Exception as e:
            self.db.rollback()
            logger.error(f"Failed to deactivate PO links: {e}")
            raise DataAccessError(f"Failed to deactivate PO links: {str(e)}")
