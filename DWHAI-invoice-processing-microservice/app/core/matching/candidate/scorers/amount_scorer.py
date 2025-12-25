"""
Amount Scorer - Score based on amount proximity

Logic:
- Closer amounts get higher scores
- Use percentage difference for scoring
- Prefer invoices that match PO remaining amount
"""

from typing import Any, Dict, Optional

from app.core.matching.candidate.scorers.base import BaseCandidateScorer, ScoreResult
from app.utils.logging import get_logger

logger = get_logger(__name__)


class AmountProximityScorer(BaseCandidateScorer):
    """
    Score based on amount proximity between invoice and PO.

    Scoring logic:
    - Perfect match (0% difference): 100 points
    - Linear decay based on percentage difference
    - Beyond max_difference_percent: 0 points
    """

    def __init__(
        self,
        max_difference_percent: float = 20.0,
        use_remaining_amount: bool = True,
        over_po_penalty: float = 0.8,
        weight: float = 1.0,
        enabled: bool = True,
    ):
        """
        Initialize amount scorer.

        Args:
            max_difference_percent: Max % difference to consider (beyond = 0 score)
            use_remaining_amount: Use PO remaining vs total amount
            over_po_penalty: Penalty multiplier when invoice > PO (0.0-1.0)
            weight: Scorer weight
            enabled: Whether enabled
        """
        super().__init__(weight=weight, enabled=enabled)
        self.max_difference_percent = max_difference_percent
        self.use_remaining_amount = use_remaining_amount
        self.over_po_penalty = over_po_penalty

        logger.info(
            f"AmountProximityScorer initialized: "
            f"max_difference={max_difference_percent}%, "
            f"use_remaining={use_remaining_amount}, "
            f"over_penalty={over_po_penalty}"
        )

    @property
    def scorer_name(self) -> str:
        return "amount_proximity"

    @property
    def max_score(self) -> float:
        return 100.0

    def calculate_score(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> ScoreResult:
        """Calculate amount proximity score"""

        try:
            # Extract amounts
            invoice_amount_raw = invoice_data.get("total_amount")
            po_total_raw = po_candidate.get("total_amount")
            po_remaining_raw = po_candidate.get("remaining_amount")
            po_number = po_candidate.get("po_number", "UNKNOWN")

            # Parse amounts
            invoice_amount = self._parse_amount(invoice_amount_raw)
            po_total = self._parse_amount(po_total_raw)
            po_remaining = self._parse_amount(po_remaining_raw)

            # Validation
            if invoice_amount is None or po_total is None:
                return ScoreResult(
                    score=0.0,
                    max_score=self.max_score,
                    normalized_score=0.0,
                    explanation="Missing or invalid amounts",
                    metadata={
                        "invoice_amount": invoice_amount_raw,
                        "po_total": po_total_raw,
                    },
                )

            # Apply config overrides
            max_diff = (
                config.get("max_difference_percent", self.max_difference_percent)
                if config
                else self.max_difference_percent
            )
            use_remaining = (
                config.get("use_remaining_amount", self.use_remaining_amount)
                if config
                else self.use_remaining_amount
            )
            over_penalty = (
                config.get("over_po_penalty", self.over_po_penalty)
                if config
                else self.over_po_penalty
            )

            # Determine reference amount
            if use_remaining and po_remaining is not None:
                reference_amount = po_remaining
                reference_type = "remaining"
            else:
                reference_amount = po_total
                reference_type = "total"

            # Avoid division by zero
            if reference_amount == 0:
                return ScoreResult(
                    score=0.0,
                    max_score=self.max_score,
                    normalized_score=0.0,
                    explanation=f"PO {reference_type} amount is zero",
                    metadata={"po_number": po_number, "reference_amount": 0},
                )

            # Calculate percentage difference
            diff_amount = abs(invoice_amount - reference_amount)
            diff_percent = (diff_amount / reference_amount) * 100.0
            is_over = invoice_amount > reference_amount

            # Check if beyond max difference
            if diff_percent > max_diff:
                return ScoreResult(
                    score=0.0,
                    max_score=self.max_score,
                    normalized_score=0.0,
                    explanation=f"Amount difference too large: {diff_percent:.1f}% (max: {max_diff}%)",
                    metadata={
                        "po_number": po_number,
                        "invoice_amount": invoice_amount,
                        "reference_amount": reference_amount,
                        "reference_type": reference_type,
                        "difference_percent": diff_percent,
                        "is_over": is_over,
                    },
                )

            # Calculate base score (linear decay)
            # Formula: score = 100 * (1 - diff_percent / max_diff)
            base_score = 100.0 * (1.0 - (diff_percent / max_diff))

            # Apply over-PO penalty if applicable
            if is_over:
                final_score = base_score * over_penalty
                penalty_applied = True
            else:
                final_score = base_score
                penalty_applied = False

            # Build explanation
            if diff_percent < 0.1:
                explanation = f"Nearly perfect match ({reference_type})"
            elif is_over:
                explanation = f"Invoice {diff_percent:.1f}% over PO {reference_type} (penalty applied)"
            else:
                explanation = f"Invoice {diff_percent:.1f}% under PO {reference_type}"

            return ScoreResult(
                score=final_score,
                max_score=self.max_score,
                normalized_score=final_score / self.max_score,
                explanation=explanation,
                metadata={
                    "po_number": po_number,
                    "invoice_amount": invoice_amount,
                    "reference_amount": reference_amount,
                    "reference_type": reference_type,
                    "difference_amount": diff_amount,
                    "difference_percent": diff_percent,
                    "is_over": is_over,
                    "base_score": base_score,
                    "penalty_applied": penalty_applied,
                },
            )

        except Exception as e:
            logger.error(f"Error in AmountProximityScorer: {e}", exc_info=True)
            return ScoreResult(
                score=0.0,
                max_score=self.max_score,
                normalized_score=0.0,
                explanation=f"Scoring error: {str(e)}",
                metadata={"error": str(e)},
            )

    def _parse_amount(self, amount_value: Any) -> Optional[float]:
        """Parse amount from various formats"""
        if amount_value is None:
            return None

        try:
            if isinstance(amount_value, (int, float)):
                return float(amount_value)

            if isinstance(amount_value, str):
                cleaned = (
                    amount_value.strip()
                    .replace(",", "")
                    .replace("$", "")
                    .replace("€", "")
                    .replace("¥", "")
                )
                return float(cleaned)

            return None

        except (ValueError, TypeError):
            return None


# Factory function
def create_amount_scorer(
    config: Optional[Dict[str, Any]] = None,
) -> AmountProximityScorer:
    """
    Create amount proximity scorer.

    Config options:
    - max_difference_percent: float (default: 20.0)
    - use_remaining_amount: bool (default: True)
    - over_po_penalty: float (default: 0.8)
    - weight: float (default: 1.0)
    - enabled: bool (default: True)
    """
    if not config:
        return AmountProximityScorer()

    return AmountProximityScorer(
        max_difference_percent=config.get("max_difference_percent", 20.0),
        use_remaining_amount=config.get("use_remaining_amount", True),
        over_po_penalty=config.get("over_po_penalty", 0.8),
        weight=config.get("weight", 1.0),
        enabled=config.get("enabled", True),
    )
