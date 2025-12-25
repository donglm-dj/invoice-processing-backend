"""
Composite Scorer - Combine multiple scorers with weights

Logic:
- Aggregate scores from multiple scorers
- Apply weights to each scorer
- Normalize to 0-100 scale
"""

from typing import Any, Dict, List, Optional

from app.core.matching.candidate.scorers.base import (
    BaseCandidateScorer,
    ScoreResult,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class CompositeScorer(BaseCandidateScorer):
    """
    Composite scorer that combines multiple scorers with weights.

    Final score calculation:
    1. Each scorer produces normalized_score (0.0-1.0)
    2. Apply weight: weighted_score = normalized_score * weight
    3. Sum all weighted scores
    4. Normalize: final_score = (sum / total_weight) * 100
    """

    def __init__(
        self,
        scorers: List[BaseCandidateScorer],
        normalize: bool = True,
        weight: float = 1.0,
        enabled: bool = True,
    ):
        """
        Initialize composite scorer.

        Args:
            scorers: List of scorers to combine
            normalize: Normalize final score to 0-100 scale
            weight: Overall weight (for nested composite scorers)
            enabled: Whether enabled
        """
        super().__init__(weight=weight, enabled=enabled)
        self.scorers = [s for s in scorers if s.enabled]
        self.normalize = normalize

        # Calculate total weight
        self.total_weight = sum(s.weight for s in self.scorers)

        if self.total_weight == 0:
            logger.warning("CompositeScorer has total_weight = 0")

        logger.info(
            f"CompositeScorer initialized with {len(self.scorers)} scorers: "
            f"{[f'{s.scorer_name}(w={s.weight})' for s in self.scorers]}, "
            f"total_weight={self.total_weight}"
        )

    @property
    def scorer_name(self) -> str:
        scorer_names = [s.scorer_name for s in self.scorers]
        return f"composite({','.join(scorer_names)})"

    @property
    def max_score(self) -> float:
        return 100.0

    def calculate_score(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> ScoreResult:
        """Calculate composite score"""

        try:
            po_number = po_candidate.get("po_number", "UNKNOWN")

            # Get individual scorer configs
            scorer_configs = config.get("scorer_configs", {}) if config else {}

            # Score with each scorer
            individual_scores: List[ScoreResult] = []
            weighted_sum = 0.0

            for scorer in self.scorers:
                scorer_config = scorer_configs.get(scorer.scorer_name)

                # Get score from individual scorer
                score_result = scorer.score(invoice_data, po_candidate, scorer_config)
                individual_scores.append(score_result)

                # Add weighted contribution
                weighted_contribution = score_result.normalized_score * scorer.weight
                weighted_sum += weighted_contribution

                logger.debug(
                    f"Scorer '{scorer.scorer_name}': "
                    f"score={score_result.score:.2f}, "
                    f"normalized={score_result.normalized_score:.3f}, "
                    f"weight={scorer.weight}, "
                    f"contribution={weighted_contribution:.3f}"
                )

            # Calculate final score
            if self.total_weight > 0:
                if self.normalize:
                    # Normalize to 0-100
                    final_score = (weighted_sum / self.total_weight) * 100.0
                else:
                    # Keep as weighted sum
                    final_score = weighted_sum
            else:
                final_score = 0.0

            # Build explanation
            score_details = [
                f"{s.scorer_name}={r.score:.1f}(w={s.weight})"
                for s, r in zip(self.scorers, individual_scores)
            ]
            explanation = f"Composite: {', '.join(score_details)}"

            return ScoreResult(
                score=final_score,
                max_score=self.max_score,
                normalized_score=final_score / self.max_score,
                explanation=explanation,
                metadata={
                    "po_number": po_number,
                    "individual_scores": [
                        {
                            "scorer": s.scorer_name,
                            "score": r.score,
                            "normalized": r.normalized_score,
                            "weight": s.weight,
                            "contribution": r.normalized_score * s.weight,
                            "explanation": r.explanation,
                        }
                        for s, r in zip(self.scorers, individual_scores)
                    ],
                    "total_weight": self.total_weight,
                    "weighted_sum": weighted_sum,
                },
            )

        except Exception as e:
            logger.error(f"Error in CompositeScorer: {e}", exc_info=True)
            return ScoreResult(
                score=0.0,
                max_score=self.max_score,
                normalized_score=0.0,
                explanation=f"Scoring error: {str(e)}",
                metadata={"error": str(e)},
            )

    def add_scorer(self, scorer: BaseCandidateScorer):
        """Add a scorer to the composite"""
        if scorer.enabled:
            self.scorers.append(scorer)
            self.total_weight = sum(s.weight for s in self.scorers)
            logger.info(
                f"Added scorer: {scorer.scorer_name}, new total_weight={self.total_weight}"
            )

    def remove_scorer(self, scorer_name: str) -> bool:
        """Remove a scorer by name"""
        original_len = len(self.scorers)
        self.scorers = [s for s in self.scorers if s.scorer_name != scorer_name]

        if len(self.scorers) < original_len:
            self.total_weight = sum(s.weight for s in self.scorers)
            logger.info(
                f"Removed scorer: {scorer_name}, new total_weight={self.total_weight}"
            )
            return True
        return False

    def get_scorer_by_name(self, scorer_name: str) -> Optional[BaseCandidateScorer]:
        """Get scorer by name"""
        for s in self.scorers:
            if s.scorer_name == scorer_name:
                return s
        return None

    def get_statistics(self) -> Dict[str, Any]:
        """Get statistics including individual scorers"""
        base_stats = super().get_statistics()

        individual_stats = {s.scorer_name: s.get_statistics() for s in self.scorers}

        return {
            **base_stats,
            "total_weight": self.total_weight,
            "num_scorers": len(self.scorers),
            "individual_statistics": individual_stats,
        }


# Factory function
def create_composite_scorer(
    scorers: List[BaseCandidateScorer],
    config: Optional[Dict[str, Any]] = None,
) -> CompositeScorer:
    """
    Create composite scorer.

    Args:
        scorers: List of scorers to combine
        config: Optional configuration:
            - normalize: bool (default: True)
            - weight: float (default: 1.0)
            - enabled: bool (default: True)

    Returns:
        CompositeScorer instance
    """
    if not config:
        config = {}

    return CompositeScorer(
        scorers=scorers,
        normalize=config.get("normalize", True),
        weight=config.get("weight", 1.0),
        enabled=config.get("enabled", True),
    )
