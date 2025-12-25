"""
Base Scorer - Abstract class for candidate scoring

Scorers are used to rank PO candidates after filtering.
Unlike filters (pass/fail), scorers assign continuous scores (0.0 - 100.0).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass
class ScoreResult:
    """Result of scoring a PO candidate"""

    score: float  # 0.0 - 100.0
    max_score: float  # Maximum possible score for this scorer
    normalized_score: float  # score / max_score (0.0 - 1.0)
    explanation: str  # Human-readable explanation
    metadata: Optional[Dict[str, Any]] = None

    @property
    def score_percentage(self) -> float:
        """Get score as percentage (0-100)"""
        return self.normalized_score * 100.0

    def __repr__(self) -> str:
        return f"ScoreResult(score={self.score:.2f}/{self.max_score:.2f}, {self.score_percentage:.1f}%)"


class BaseCandidateScorer(ABC):
    """
    Abstract base class for PO candidate scorers.

    Each scorer evaluates one aspect of match quality
    (date proximity, amount proximity, etc.)
    """

    def __init__(
        self,
        weight: float = 1.0,
        enabled: bool = True,
    ):
        """
        Initialize scorer.

        Args:
            weight: Weight for this scorer in composite scoring (default: 1.0)
            enabled: Whether this scorer is enabled (default: True)
        """
        self.weight = weight
        self.enabled = enabled

        # Statistics
        self._stats = {
            "total_scored": 0,
            "total_score": 0.0,
            "min_score": float("inf"),
            "max_score": float("-inf"),
        }

    @property
    @abstractmethod
    def scorer_name(self) -> str:
        """Unique name of the scorer"""
        pass

    @property
    @abstractmethod
    def max_score(self) -> float:
        """Maximum possible score this scorer can return"""
        pass

    @abstractmethod
    def calculate_score(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> ScoreResult:
        """
        Calculate score for PO candidate.

        Args:
            invoice_data: Invoice header information
            po_candidate: PO header information to score
            config: Optional configuration for the scorer

        Returns:
            ScoreResult with score and explanation
        """
        pass

    def score(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> ScoreResult:
        """
        Public method to score a candidate (with statistics tracking).

        Args:
            invoice_data: Invoice data
            po_candidate: PO candidate data
            config: Optional configuration

        Returns:
            ScoreResult
        """
        if not self.enabled:
            return ScoreResult(
                score=0.0,
                max_score=self.max_score,
                normalized_score=0.0,
                explanation=f"{self.scorer_name} is disabled",
                metadata={"disabled": True},
            )

        try:
            result = self.calculate_score(invoice_data, po_candidate, config)

            # Update statistics
            self._update_stats(result.score)

            return result

        except Exception as e:
            # Return zero score on error
            return ScoreResult(
                score=0.0,
                max_score=self.max_score,
                normalized_score=0.0,
                explanation=f"Scoring error: {str(e)}",
                metadata={"error": str(e), "error_type": type(e).__name__},
            )

    def _update_stats(self, score: float):
        """Update scoring statistics"""
        self._stats["total_scored"] += 1
        self._stats["total_score"] += score
        self._stats["min_score"] = min(self._stats["min_score"], score)
        self._stats["max_score"] = max(self._stats["max_score"], score)

    def get_statistics(self) -> Dict[str, Any]:
        """Get scorer statistics"""
        total = self._stats["total_scored"]

        if total == 0:
            avg_score = 0.0
        else:
            avg_score = self._stats["total_score"] / total

        return {
            **self._stats,
            "average_score": avg_score,
            "weight": self.weight,
            "enabled": self.enabled,
        }

    def clear_statistics(self):
        """Reset statistics"""
        self._stats = {
            "total_scored": 0,
            "total_score": 0.0,
            "min_score": float("inf"),
            "max_score": float("-inf"),
        }

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}(weight={self.weight}, enabled={self.enabled})"
        )


class SimpleScorer(BaseCandidateScorer):
    """
    Helper class for simple scoring logic.

    Useful for quick scorer implementation without full class definition.
    """

    def __init__(
        self,
        name: str,
        max_score: float,
        score_func,
        weight: float = 1.0,
        enabled: bool = True,
    ):
        """
        Initialize simple scorer.

        Args:
            name: Scorer name
            max_score: Maximum possible score
            score_func: Function(invoice_data, po_candidate, config) -> ScoreResult
            weight: Scorer weight
            enabled: Whether enabled
        """
        super().__init__(weight=weight, enabled=enabled)
        self._name = name
        self._max_score = max_score
        self._score_func = score_func

    @property
    def scorer_name(self) -> str:
        return self._name

    @property
    def max_score(self) -> float:
        return self._max_score

    def calculate_score(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> ScoreResult:
        return self._score_func(invoice_data, po_candidate, config)
