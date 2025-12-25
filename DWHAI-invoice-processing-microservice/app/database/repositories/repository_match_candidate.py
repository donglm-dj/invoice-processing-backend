"""
Match Candidate Repository
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import and_, desc, func
from sqlalchemy.orm import Session

from app.database.models.model_match_candidate import ModelMatchCandidate
from app.database.schemas import MatchCandidateCreate, MatchCandidateUpdate
from app.utils.logging import get_logger

logger = get_logger(__name__)

class MatchCandidateRepository:
    """Repository for managing PO candidates"""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self, candidate_data: MatchCandidateCreate, created_by: str
    ) -> ModelMatchCandidate:
        """Create a new match candidate"""
        try:
            db_candidate = ModelMatchCandidate(
                **candidate_data.model_dump(),
                created_by=created_by,
                updated_by=created_by,
            )

            self.db.add(db_candidate)
            self.db.commit()
            self.db.refresh(db_candidate)

            logger.info(f"Created match candidate {db_candidate.candidate_id}")
            return db_candidate

        except Exception as e:
            self.db.rollback()
            logger.error(f"Error creating match candidate: {str(e)}")
            raise

    def create_batch(
        self, candidates_data: List[MatchCandidateCreate], created_by: str
    ) -> List[ModelMatchCandidate]:
        """Create multiple match candidates in batch"""
        try:
            db_candidates = []

            for candidate_data in candidates_data:
                db_candidate = ModelMatchCandidate(
                    **candidate_data.model_dump(),
                    created_by=created_by,
                    updated_by=created_by,
                )
                db_candidates.append(db_candidate)

            self.db.add_all(db_candidates)
            self.db.commit()

            for candidate in db_candidates:
                self.db.refresh(candidate)

            logger.info(f"Created {len(db_candidates)} match candidates in batch")
            return db_candidates

        except Exception as e:
            self.db.rollback()
            logger.error(f"Error creating batch match candidates: {str(e)}")
            raise

    def get_by_session_id(
        self, session_id: UUID, active_only: bool = True
    ) -> List[ModelMatchCandidate]:
        """Get all candidates for a session"""
        try:
            query = self.db.query(ModelMatchCandidate).filter(
                ModelMatchCandidate.session_id == session_id
            )

            if active_only:
                query = query.filter(ModelMatchCandidate.is_active.is_(True))

            return query.order_by(desc(ModelMatchCandidate.candidate_rank)).all()

        except Exception as e:
            logger.error(f"Error getting candidates by session: {str(e)}")
            return []

    def get_by_invoice_id(
        self, invoice_id: UUID, active_only: bool = True
    ) -> List[ModelMatchCandidate]:
        """Get all candidates for an invoice"""
        try:
            query = self.db.query(ModelMatchCandidate).filter(
                ModelMatchCandidate.invoice_id == invoice_id
            )

            if active_only:
                query = query.filter(ModelMatchCandidate.is_active.is_(True))

            return query.order_by(desc(ModelMatchCandidate.candidate_rank)).all()

        except Exception as e:
            logger.error(f"Error getting candidates by invoice: {str(e)}")
            return []

    def get_by_id(self, candidate_id: UUID) -> Optional[ModelMatchCandidate]:
        """Get candidate by ID"""
        try:
            return (
                self.db.query(ModelMatchCandidate)
                .filter(ModelMatchCandidate.candidate_id == candidate_id)
                .first()
            )
        except Exception as e:
            logger.error(f"Error getting candidate by ID: {str(e)}")
            return None

    def update(
        self, candidate_id: UUID, candidate_data: MatchCandidateUpdate, updated_by: str
    ) -> Optional[ModelMatchCandidate]:
        """Update a match candidate"""
        try:
            db_candidate = self.get_by_id(candidate_id)
            if not db_candidate:
                return None

            update_data = candidate_data.model_dump(exclude_unset=True)

            for field, value in update_data.items():
                if hasattr(db_candidate, field):
                    setattr(db_candidate, field, value)

            db_candidate.updated_by = updated_by

            self.db.commit()
            self.db.refresh(db_candidate)

            logger.info(f"Updated match candidate {candidate_id}")
            return db_candidate

        except Exception as e:
            self.db.rollback()
            logger.error(f"Error updating match candidate: {str(e)}")
            raise

    def select_candidate(
        self, candidate_id: UUID, selection_reason: str, updated_by: str
    ) -> Optional[ModelMatchCandidate]:
        """Select a candidate and deselect others in the same session"""
        try:
            candidate = self.get_by_id(candidate_id)
            if not candidate:
                return None

            # Deselect all other candidates in the same session
            self.db.query(ModelMatchCandidate).filter(
                and_(
                    ModelMatchCandidate.session_id == candidate.session_id,
                    ModelMatchCandidate.candidate_id != candidate_id,
                )
            ).update({"is_selected": False, "updated_by": updated_by})

            # Select this candidate
            candidate.is_selected = True
            candidate.selection_reason = selection_reason
            candidate.updated_by = updated_by

            self.db.commit()
            self.db.refresh(candidate)

            logger.info(
                f"Selected candidate {candidate_id} for session {candidate.session_id}"
            )
            return candidate

        except Exception as e:
            self.db.rollback()
            logger.error(f"Error selecting candidate: {str(e)}")
            raise

    def deactivate_candidates_for_session(
        self, session_id: UUID, updated_by: str
    ) -> int:
        """Deactivate all candidates for a session"""
        try:
            updated_count = (
                self.db.query(ModelMatchCandidate)
                .filter(ModelMatchCandidate.session_id == session_id)
                .update({"is_active": False, "updated_by": updated_by})
            )

            self.db.commit()
            logger.info(
                f"Deactivated {updated_count} candidates for session {session_id}"
            )
            return updated_count

        except Exception as e:
            self.db.rollback()
            logger.error(f"Error deactivating candidates: {str(e)}")
            raise

    def get_top_candidates(
        self, session_id: UUID, limit: int = 5
    ) -> List[ModelMatchCandidate]:
        """Get top N candidates by score for a session"""
        try:
            return (
                self.db.query(ModelMatchCandidate)
                .filter(
                    and_(
                        ModelMatchCandidate.session_id == session_id,
                        ModelMatchCandidate.is_active.is_(True),
                    )
                )
                .order_by(desc(ModelMatchCandidate.candidate_rank))
                .limit(limit)
                .all()
            )

        except Exception as e:
            logger.error(f"Error getting top candidates: {str(e)}")
            return []

    def get_candidates_stats(
        self, date_from: datetime, date_to: datetime
    ) -> Dict[str, Any]:
        """Get candidate statistics for a date range"""
        try:
            total_candidates = (
                self.db.query(ModelMatchCandidate)
                .filter(
                    and_(
                        ModelMatchCandidate.created_at >= date_from,
                        ModelMatchCandidate.created_at <= date_to,
                    )
                )
                .count()
            )

            selected_candidates = (
                self.db.query(ModelMatchCandidate)
                .filter(
                    and_(
                        ModelMatchCandidate.created_at >= date_from,
                        ModelMatchCandidate.created_at <= date_to,
                        ModelMatchCandidate.is_selected,
                    )
                )
                .count()
            )

            avg_score = (
                self.db.query(func.avg(ModelMatchCandidate.overall_candidate_score))
                .filter(
                    and_(
                        ModelMatchCandidate.created_at >= date_from,
                        ModelMatchCandidate.created_at <= date_to,
                        ModelMatchCandidate.is_active.is_(True),
                    )
                )
                .scalar()
                or 0
            )

            high_confidence_candidates = (
                self.db.query(ModelMatchCandidate)
                .filter(
                    and_(
                        ModelMatchCandidate.created_at >= date_from,
                        ModelMatchCandidate.created_at <= date_to,
                        ModelMatchCandidate.overall_candidate_score >= 80,
                        ModelMatchCandidate.is_active.is_(True),
                    )
                )
                .count()
            )

            return {
                "total_candidates": total_candidates,
                "selected_candidates": selected_candidates,
                "selection_rate": (
                    (selected_candidates / total_candidates * 100)
                    if total_candidates > 0
                    else 0
                ),
                "average_score": float(avg_score),
                "high_confidence_candidates": high_confidence_candidates,
                "high_confidence_rate": (
                    (high_confidence_candidates / total_candidates * 100)
                    if total_candidates > 0
                    else 0
                ),
            }

        except Exception as e:
            logger.error(f"Error getting candidate statistics: {str(e)}")
            return {}