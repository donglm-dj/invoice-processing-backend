"""
Improved ModelMatchCandidate with additional fields for better tracking
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchCandidate(BaseAuditORM):
    """
    PO candidates for invoices without PO numbers.

    This table stores all candidate POs that passed filtering,
    along with their scores and ranking information.
    """

    __tablename__: str = "match_candidates"
    __table_args__ = ({"schema": settings.database_schema},)

    # Primary Key
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # Foreign Keys
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_sessions.session_id"),
        nullable=False,
        index=True,  # Added index for faster queries
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True  # Added index
    )
    po_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True  # Added index
    )

    # ==================== SCORING INFORMATION ====================

    # Detailed scores from all scorers (JSONB for flexibility)
    detailt_candidate_scores: Mapped[dict] = mapped_column(JSONB, nullable=True)
    """
    Structure:
    {
        "overall": 0.85,                    # Normalized score (0-1)
        "overall_score": 85.3,              # Actual score (0-100)
        "explanation": "Composite: date_proximity=92.3(w=0.6), amount_proximity=75.0(w=0.4)",
        "individual_scores": [
            {
                "scorer": "date_proximity",
                "score": 92.3,
                "normalized": 0.923,
                "weight": 0.6,
                "contribution": 0.554,
                "explanation": "PO 5 days before invoice"
            },
            {
                "scorer": "amount_proximity",
                "score": 75.0,
                "normalized": 0.75,
                "weight": 0.4,
                "contribution": 0.30,
                "explanation": "Invoice 5.2% under PO remaining"
            }
        ],
        "total_weight": 1.0,
        "weighted_sum": 0.854
    }
    """

    # Overall candidate score (0-100 for easy sorting and display)
    overall_candidate_score: Mapped[float] = mapped_column(
        Numeric(5, 2), nullable=False, index=True  # Added index for sorting
    )

    # Ranking within the candidate list (1 = best)
    candidate_rank: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    # ==================== SELECTION STATUS ====================

    # Whether this candidate was selected for matching
    is_selected: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True
    )

    # Reason for selection/rejection
    selection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    """
    Examples:
    - "Auto-selected as best match (score: 95.3)"
    - "Manually selected by user"
    - "Auto-approved: score above threshold (95.3 > 90.0)"
    - "Rejected: amount mismatch too large"
    """

    # Timestamp when selection was made
    selected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Who made the selection (user_id or 'system' for auto-selection)
    selected_by: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # ==================== ADDITIONAL METADATA ====================

    # Filter results (which filters passed/failed)
    filter_results: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    """
    Structure:
    {
        "vendor_mandatory": {"passed": true, "reason": "Vendor match (TAX_CODE, confidence: 100%)"},
        "company": {"passed": true, "reason": "Company match: 'C001'"},
        "date_range": {"passed": true, "reason": "PO date within range (5 days before)"},
        "amount": {"passed": true, "reason": "Amount within range (5% diff)"}
    }
    """

    # PO snapshot at matching time (for audit trail)
    po_snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    """
    Store key PO fields at matching time:
    {
        "po_number": "PO-001",
        "vendor_code": "V001",
        "company_code": "C001",
        "currency": "VND",
        "total_amount": 10000,
        "remaining_amount": 10000,
        "po_date": "2025-01-10",
        "status": "OPEN"
    }
    """

    # ==================== RELATIONSHIPS ====================

    session = relationship("ModelMatchSession", back_populates="candidates")

    def __repr__(self):
        return (
            f"<MatchCandidate("
            f"candidate_id={self.candidate_id}, "
            f"rank={self.candidate_rank}, "
            f"score={self.overall_candidate_score}, "
            f"is_selected={self.is_selected})>"
        )

    # ==================== HELPER METHODS ====================

    @property
    def is_top_candidate(self) -> bool:
        """Check if this is the top-ranked candidate"""
        return self.candidate_rank == 1

    @property
    def score_percentage(self) -> str:
        """Get score as percentage string"""
        return f"{float(self.overall_candidate_score):.1f}%"

    @property
    def has_high_score(self, threshold: float = 80.0) -> bool:
        """Check if score is above threshold"""
        return float(self.overall_candidate_score) >= threshold

    def get_scorer_score(self, scorer_name: str) -> float | None:
        """Get score from a specific scorer"""
        if not self.detailt_candidate_scores:
            return None

        individual_scores = self.detailt_candidate_scores.get("individual_scores", [])
        for score_data in individual_scores:
            if score_data.get("scorer") == scorer_name:
                return score_data.get("score")

        return None

    def get_filter_result(self, filter_name: str) -> dict | None:
        """Get result from a specific filter"""
        if not self.filter_results:
            return None

        return self.filter_results.get(filter_name)
