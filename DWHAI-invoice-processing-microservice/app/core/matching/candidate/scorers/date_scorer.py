"""
Date Scorer - Score based on date proximity

Logic:
- Closer dates get higher scores
- Use exponential decay for distance penalty
- Prefer POs before invoice date (configurable)
"""

import math
from datetime import datetime
from typing import Any, Dict, Optional

from app.core.matching.candidate.scorers.base import BaseCandidateScorer, ScoreResult
from app.utils.logging import get_logger

logger = get_logger(__name__)


class DateProximityScorer(BaseCandidateScorer):
    """
    Score based on date proximity between PO and invoice.

    Scoring logic:
    - Perfect match (same date): 100 points
    - Exponential decay based on days difference
    - Optional penalty for POs after invoice date
    """

    def __init__(
        self,
        max_days: int = 365,
        decay_rate: float = 0.01,
        future_penalty: float = 0.5,
        weight: float = 1.0,
        enabled: bool = True,
    ):
        """
        Initialize date scorer.

        Args:
            max_days: Maximum days difference to consider (beyond this = 0 score)
            decay_rate: Exponential decay rate (higher = faster decay)
            future_penalty: Penalty multiplier for future dates (0.0-1.0)
                           0.5 = future dates get 50% of normal score
            weight: Scorer weight
            enabled: Whether enabled
        """
        super().__init__(weight=weight, enabled=enabled)
        self.max_days = max_days
        self.decay_rate = decay_rate
        self.future_penalty = future_penalty

        logger.info(
            f"DateProximityScorer initialized: "
            f"max_days={max_days}, decay_rate={decay_rate}, future_penalty={future_penalty}"
        )

    @property
    def scorer_name(self) -> str:
        return "date_proximity"

    @property
    def max_score(self) -> float:
        return 100.0

    def calculate_score(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> ScoreResult:
        """Calculate date proximity score"""

        try:
            # Extract dates
            invoice_date_raw = invoice_data.get("invoice_date")
            po_date_raw = po_candidate.get("po_date")
            po_number = po_candidate.get("po_number", "UNKNOWN")

            # Parse dates
            invoice_date = self._parse_date(invoice_date_raw)
            po_date = self._parse_date(po_date_raw)

            # Validation
            if not invoice_date or not po_date:
                return ScoreResult(
                    score=0.0,
                    max_score=self.max_score,
                    normalized_score=0.0,
                    explanation="Missing or invalid dates",
                    metadata={
                        "invoice_date": invoice_date_raw,
                        "po_date": po_date_raw,
                    },
                )

            # Apply config overrides
            max_days = (
                config.get("max_days", self.max_days) if config else self.max_days
            )
            decay_rate = (
                config.get("decay_rate", self.decay_rate) if config else self.decay_rate
            )
            future_penalty = (
                config.get("future_penalty", self.future_penalty)
                if config
                else self.future_penalty
            )

            # Calculate days difference
            days_diff = abs((invoice_date - po_date).days)
            is_future = po_date > invoice_date

            # Check if beyond max days
            if days_diff > max_days:
                return ScoreResult(
                    score=0.0,
                    max_score=self.max_score,
                    normalized_score=0.0,
                    explanation=f"Date too far: {days_diff} days (max: {max_days})",
                    metadata={
                        "po_number": po_number,
                        "days_difference": days_diff,
                        "max_days": max_days,
                        "is_future": is_future,
                    },
                )

            # Calculate base score using exponential decay
            # Formula: score = 100 * e^(-decay_rate * days_diff)
            base_score = 100.0 * math.exp(-decay_rate * days_diff)

            # Apply future penalty if applicable
            if is_future:
                final_score = base_score * future_penalty
                penalty_applied = True
            else:
                final_score = base_score
                penalty_applied = False

            # Build explanation
            if days_diff == 0:
                explanation = "Same date (perfect match)"
            elif is_future:
                explanation = f"PO {days_diff} days after invoice (penalty applied)"
            else:
                explanation = f"PO {days_diff} days before invoice"

            return ScoreResult(
                score=final_score,
                max_score=self.max_score,
                normalized_score=final_score / self.max_score,
                explanation=explanation,
                metadata={
                    "po_number": po_number,
                    "invoice_date": invoice_date.isoformat(),
                    "po_date": po_date.isoformat(),
                    "days_difference": days_diff,
                    "is_future": is_future,
                    "base_score": base_score,
                    "penalty_applied": penalty_applied,
                },
            )

        except Exception as e:
            logger.error(f"Error in DateProximityScorer: {e}", exc_info=True)
            return ScoreResult(
                score=0.0,
                max_score=self.max_score,
                normalized_score=0.0,
                explanation=f"Scoring error: {str(e)}",
                metadata={"error": str(e)},
            )

    def _parse_date(self, date_value: Any) -> Optional[datetime]:
        """Parse date from string or datetime"""
        if not date_value:
            return None

        if isinstance(date_value, datetime):
            return date_value

        if isinstance(date_value, str):
            try:
                # Try ISO format first
                if "T" in date_value:
                    return datetime.fromisoformat(date_value.replace("Z", "+00:00"))
                else:
                    return datetime.strptime(date_value, "%Y-%m-%d")
            except ValueError:
                # Try other formats
                for fmt in ["%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"]:
                    try:
                        return datetime.strptime(date_value, fmt)
                    except ValueError:
                        continue

        return None


# Factory function
def create_date_scorer(config: Optional[Dict[str, Any]] = None) -> DateProximityScorer:
    """
    Create date proximity scorer.

    Config options:
    - max_days: int (default: 365)
    - decay_rate: float (default: 0.01)
    - future_penalty: float (default: 0.5)
    - weight: float (default: 1.0)
    - enabled: bool (default: True)
    """
    if not config:
        return DateProximityScorer()

    return DateProximityScorer(
        max_days=config.get("max_days", 365),
        decay_rate=config.get("decay_rate", 0.01),
        future_penalty=config.get("future_penalty", 0.5),
        weight=config.get("weight", 1.0),
        enabled=config.get("enabled", True),
    )
