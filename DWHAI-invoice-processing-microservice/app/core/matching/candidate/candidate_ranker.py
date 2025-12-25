"""
Candidate Ranker - Rank and score filtered PO candidates

Responsibility: Score and rank PO candidates after filtering

Architecture:
1. Receive filtered candidates from CandidateFinder
2. Apply scorers to each candidate
3. Sort candidates by score (highest first)
4. Save results to database (match_candidates table)
5. Return ranked list with scores

Data Flow:
Filtered Candidates → [Apply Scorers] → [Sort by Score] → [Save to DB] → Ranked Candidates
"""

from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.matching.candidate.scorers.base import BaseCandidateScorer
from app.database.models import ModelMatchCandidate
from app.utils.logging import get_logger

logger = get_logger(__name__)


class CandidateRanker:
    """
    Ranks filtered PO candidates using configured scorers.

    Simple logic:
    1. Score each candidate using composite scorer
    2. Sort by score (descending)
    3. Assign ranks (1 = best)
    4. Save to database
    """

    def __init__(
        self,
        scorer: BaseCandidateScorer,
        save_to_db: bool = True,
    ):
        """
        Initialize candidate ranker.

        Args:
            scorer: Scorer to use (typically CompositeScorer)
            save_to_db: Whether to save candidates to database
        """
        self.scorer = scorer
        self.save_to_db = save_to_db

        logger.info(
            f"CandidateRanker initialized with scorer: {scorer.scorer_name}, "
            f"save_to_db={save_to_db}"
        )

    def rank_candidates(
        self,
        session_id: UUID,
        invoice_id: UUID,
        invoice_data: Dict[str, Any],
        filtered_candidates: List[Dict[str, Any]],
        db_session: Optional[Session] = None,  # Cho phép None
        scorer_config: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Rank filtered PO candidates.

        Args:
            session_id: Match session ID
            invoice_id: Invoice ID
            invoice_data: Invoice header information
            filtered_candidates: List of filtered PO candidates
            db_session: Database session (if None and save_to_db=True, will skip DB save)
            scorer_config: Optional scorer configuration

        Returns:
            List of ranked candidates with scores (sorted by rank)
        """
        try:
            logger.info(
                f"Ranking {len(filtered_candidates)} candidates for invoice {invoice_id}"
            )

            if not filtered_candidates:
                logger.warning("No candidates to rank")
                return []

            # Step 1: Score all candidates
            scored_candidates = self._score_candidates(
                invoice_data=invoice_data,
                candidates=filtered_candidates,
                config=scorer_config,
            )

            # Step 2: Sort by score (descending)
            sorted_candidates = sorted(
                scored_candidates,
                key=lambda x: x["overall_candidate_score"],
                reverse=True,
            )

            # Step 3: Assign ranks
            ranked_candidates = self._assign_ranks(sorted_candidates)

            # Step 4: Save to database (if enabled AND db_session provided)
            if self.save_to_db and db_session:
                self._save_to_database(
                    session_id=session_id,
                    invoice_id=invoice_id,
                    candidates=ranked_candidates,
                    db_session=db_session,
                )
            elif self.save_to_db and not db_session:
                logger.warning(
                    "save_to_db=True but no db_session provided. Skipping DB save."
                )

            logger.info(
                f"Successfully ranked {len(ranked_candidates)} candidates. "
                f"Top score: {ranked_candidates[0]['overall_candidate_score']:.2f}"
            )

            return ranked_candidates

        except Exception as e:
            logger.error(f"Error ranking candidates: {e}", exc_info=True)
            raise

    def _score_candidates(
        self,
        invoice_data: Dict[str, Any],
        candidates: List[Dict[str, Any]],
        config: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Score all candidates using the configured scorer.

        Args:
            invoice_data: Invoice data
            candidates: List of PO candidates
            config: Optional scorer configuration

        Returns:
            List of candidates with scoring information added
        """
        scored_candidates = []

        for candidate in candidates:
            try:
                # Score this candidate
                score_result = self.scorer.score(
                    invoice_data=invoice_data,
                    po_candidate=candidate,
                    config=config,
                )

                # Add scoring information to candidate
                scored_candidate = {
                    **candidate,
                    "overall_candidate_score": score_result.score,
                    "detailt_candidate_scores": {
                        "overall": score_result.normalized_score,
                        "overall_score": score_result.score,
                        "explanation": score_result.explanation,
                        "individual_scores": (
                            score_result.metadata.get("individual_scores", [])
                            if score_result.metadata
                            else []
                        ),
                        "total_weight": (
                            score_result.metadata.get("total_weight", 0.0)
                            if score_result.metadata
                            else 0.0
                        ),
                        "weighted_sum": (
                            score_result.metadata.get("weighted_sum", 0.0)
                            if score_result.metadata
                            else 0.0
                        ),
                    },
                }

                scored_candidates.append(scored_candidate)

                logger.debug(
                    f"Scored PO {candidate.get('po_number', 'UNKNOWN')}: "
                    f"{score_result.score:.2f} - {score_result.explanation}"
                )

            except Exception as e:
                logger.error(
                    f"Error scoring candidate {candidate.get('po_number', 'UNKNOWN')}: {e}",
                    exc_info=True,
                )
                # Add candidate with zero score
                scored_candidates.append(
                    {
                        **candidate,
                        "overall_candidate_score": 0.0,
                        "detailt_candidate_scores": {
                            "overall": 0.0,
                            "overall_score": 0.0,
                            "explanation": f"Scoring error: {str(e)}",
                            "individual_scores": [],
                            "total_weight": 0.0,
                            "weighted_sum": 0.0,
                        },
                    }
                )

        return scored_candidates

    def _assign_ranks(
        self, sorted_candidates: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Assign ranks to sorted candidates.

        Args:
            sorted_candidates: Candidates sorted by score (descending)

        Returns:
            Candidates with rank assigned
        """
        ranked_candidates = []

        for rank, candidate in enumerate(sorted_candidates, start=1):
            candidate["candidate_rank"] = rank
            ranked_candidates.append(candidate)

        return ranked_candidates

    def _save_to_database(
        self,
        session_id: UUID,
        invoice_id: UUID,
        candidates: List[Dict[str, Any]],
        db_session: Session,
    ):
        """
        Save ranked candidates to database.

        Args:
            session_id: Match session ID
            invoice_id: Invoice ID
            candidates: Ranked candidates with scores
            db_session: Database session
        """
        try:
            logger.info(f"Saving {len(candidates)} candidates to database")

            for candidate in candidates:
                # Create PO snapshot
                po_snapshot = {
                    "po_number": candidate.get("po_number"),
                    "vendor_code": candidate.get("vendor_code"),
                    "company_code": candidate.get("company_code"),
                    "currency": candidate.get("currency_code"),
                    "total_amount": candidate.get("total_net_value"),
                    "remaining_amount": candidate.get("remaining_amount"),
                    "po_date": candidate.get("document_date"),
                    "status": candidate.get("overall_status"),
                }

                # Create database record
                match_candidate = ModelMatchCandidate(
                    session_id=session_id,
                    invoice_id=invoice_id,
                    po_id=candidate["po_id"],
                    detailt_candidate_scores=candidate["detailt_candidate_scores"],
                    overall_candidate_score=candidate["overall_candidate_score"],
                    candidate_rank=candidate["candidate_rank"],
                    filter_results=candidate.get("filter_results"),
                    po_snapshot=po_snapshot,
                    is_selected=False,  # Not yet selected
                )

                db_session.add(match_candidate)

            db_session.flush()
            logger.info("Successfully saved candidates to database")

        except Exception as e:
            logger.error(f"Error saving candidates to database: {e}", exc_info=True)
            raise

    def get_top_candidate(
        self, ranked_candidates: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """
        Get the top-ranked candidate.

        Args:
            ranked_candidates: List of ranked candidates

        Returns:
            Top candidate or None if empty
        """
        if not ranked_candidates:
            return None

        return ranked_candidates[0]

    def get_candidates_above_threshold(
        self,
        ranked_candidates: List[Dict[str, Any]],
        threshold: float = 80.0,
    ) -> List[Dict[str, Any]]:
        """
        Get candidates with score above threshold.

        Args:
            ranked_candidates: List of ranked candidates
            threshold: Minimum score threshold (0-100)

        Returns:
            Candidates above threshold
        """
        return [
            c for c in ranked_candidates if c["overall_candidate_score"] >= threshold
        ]

    def get_statistics(self) -> Dict[str, Any]:
        """
        Get ranker statistics.

        Returns:
            Dictionary with statistics
        """
        return {
            "scorer": self.scorer.scorer_name,
            "save_to_db": self.save_to_db,
            "scorer_statistics": self.scorer.get_statistics(),
        }


# Factory function
def create_candidate_ranker(
    scorer: BaseCandidateScorer,
    config: Optional[Dict[str, Any]] = None,
) -> CandidateRanker:
    """
    Create candidate ranker.

    Args:
        scorer: Scorer to use (typically CompositeScorer)
        config: Optional configuration:
            - save_to_db: bool (default: True)

    Returns:
        CandidateRanker instance
    """
    if not config:
        config = {}

    return CandidateRanker(
        scorer=scorer,
        save_to_db=config.get("save_to_db", True),
    )
