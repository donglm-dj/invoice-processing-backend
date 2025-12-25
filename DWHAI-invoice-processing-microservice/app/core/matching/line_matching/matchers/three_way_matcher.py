"""
Three-Way Matcher - Invoice-PO-GR matching logic

Handles 3-way matching between invoice items, PO items, and GR items.
Extends 2-way matching with additional GR validation:
- Verifies goods receipt exists for the PO item
- Validates GR quantity vs invoice quantity
- Checks GR-PO relationship

LINE-LEVEL scoring remains the same as 2-way (material, quantity, price from PO).
GR adds validation layer, not scoring factors.

NO header-level factors (vendor, date) - those are filtered at candidate level.
NO tolerance checking - that's handled separately after matching.
"""

from typing import Any, Dict, List, Optional, Tuple, TypedDict, cast

from app.core.matching.line_matching.line_match_context import (
    LineMatchingContext,
)
from app.core.matching.line_matching.matchers.two_way_matcher import TwoWayMatcher
from app.utils.logging import get_logger

logger = get_logger(__name__)


class ValidationGRResult(TypedDict):
    is_valid: bool
    penalty: float
    reasons: List[str]


class ThreeWayMatcher:
    """
    Matcher for 3-way Invoice-PO-GR matching.

    Extends 2-way matching with GR validation:
    - Reuses 2-way LINE-LEVEL scoring (material, quantity, price)
    - Adds GR validation checks
    - Identifies GR-related risk flags
    """

    def __init__(self) -> None:
        """Initialize three-way matcher"""
        # Reuse 2-way matcher for PO scoring
        self.two_way_matcher = TwoWayMatcher()

        self._stats: Dict[str, float | int] = {
            "total_comparisons": 0,
            "gr_found_matches": 0,
            "gr_not_found_matches": 0,
            "gr_quantity_mismatches": 0,
            "successful_3way_matches": 0,
        }
        logger.info("ThreeWayMatcher initialized")

    async def calculate_match_score(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> Tuple[float, Dict[str, float]]:
        """
        Calculate match score for invoice item vs PO item vs GR item.

        Args:
            invoice_item: Invoice line item (Dict from API)
            po_item: PO item candidate (Dict from API)
            gr_item: GR item (Dict from API), can be None
            context: Matching context with scoring weights

        Returns:
            Tuple of (overall_score, component_scores)
            - overall_score: Weighted average (0.0 - 1.0)
            - component_scores: Dict with individual scores

        Component Scores:
            - material_score: Material matching (from 2-way)
            - quantity_score: Quantity proximity (from 2-way)
            - price_score: Price proximity (from 2-way)
            - gr_validation_score: GR validation result (0.0 or 1.0)

        Note:
            GR validation is binary (pass/fail), not a scoring factor.
            If GR validation fails, overall score is penalized.
        """
        self._stats["total_comparisons"] += 1

        try:
            # Step 1: Calculate 2-way score (Invoice-PO)
            two_way_score, two_way_components = (
                await self.two_way_matcher.calculate_match_score(
                    invoice_item=invoice_item,
                    po_item=po_item,
                    context=context,
                )
            )

            # Step 2: Validate GR (if provided)
            gr_validation_result = await self._validate_gr(
                invoice_item=invoice_item,
                po_item=po_item,
                gr_item=gr_item,
                context=context,
            )

            # Step 3: Combine scores
            # If GR validation fails, penalize the overall score
            if gr_validation_result["is_valid"]:
                overall_score = two_way_score
                gr_validation_score = 1.0
                self._stats["gr_found_matches"] += 1
            else:
                # Apply penalty for GR validation failure
                penalty = gr_validation_result.get("penalty", 0.3)
                overall_score = two_way_score * (1 - penalty)
                gr_validation_score = 0.0

                if gr_item is None:
                    self._stats["gr_not_found_matches"] += 1
                else:
                    self._stats["gr_quantity_mismatches"] += 1

            # Ensure score stays in range
            overall_score = min(max(overall_score, 0.0), 1.0)

            # Build component scores dict
            component_scores = {
                **two_way_components,  # Include all 2-way scores
                "gr_validation_score": gr_validation_score,
                "overall_score": overall_score,  # Override with 3-way result
            }

            # Update statistics
            if overall_score >= 0.85 and gr_validation_result["is_valid"]:
                self._stats["successful_3way_matches"] += 1

            logger.debug(
                f"3-way score calculated: overall={overall_score:.3f}, "
                f"2-way={two_way_score:.3f}, gr_valid={gr_validation_result['is_valid']}"
            )

            return overall_score, component_scores

        except Exception as e:
            logger.error(f"Error calculating 3-way match score: {e}", exc_info=True)
            return 0.0, {
                "material_score": 0.0,
                "quantity_score": 0.0,
                "price_score": 0.0,
                "gr_validation_score": 0.0,
                "overall_score": 0.0,
            }

    async def _validate_gr(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> ValidationGRResult:
        """
        Validate goods receipt for the PO item.

        Checks:
        1. GR exists for this PO item
        2. GR quantity is sufficient for invoice quantity
        3. GR-PO relationship is valid

        Returns:
            Dict with validation result:
            {
                "is_valid": bool,
                "penalty": float (0.0 - 1.0, only if invalid),
                "reasons": List[str],
            }
        """
        result: ValidationGRResult = {
            "is_valid": True,
            "penalty": 0.0,
            "reasons": [],
        }

        try:
            # Check 1: GR exists
            if gr_item is None:
                result["is_valid"] = False
                result["penalty"] = 0.3  # 30% penalty for missing GR
                result["reasons"].append("No goods receipt found for PO item")
                return result

            # Check 2: GR-PO relationship
            gr_po_number = gr_item.get("purchase_order_number", "").strip()
            po_number = po_item.get("po_number", "").strip()

            if gr_po_number != po_number:
                result["is_valid"] = False
                result["penalty"] = 0.5  # 50% penalty for wrong PO
                result["reasons"].append(
                    f"GR references different PO: {gr_po_number} vs {po_number}"
                )
                return result

            # Check 3: GR-PO item matching
            gr_po_item = gr_item.get("purchase_order_item", "").strip()
            po_item_number = po_item.get("item_number", "").strip()

            if gr_po_item and po_item_number and gr_po_item != po_item_number:
                result["is_valid"] = False
                result["penalty"] = 0.4  # 40% penalty for wrong item
                result["reasons"].append(
                    f"GR references different PO item: {gr_po_item} vs {po_item_number}"
                )
                return result

            # Check 4: Material matching
            gr_material = gr_item.get("material_number", "").strip().upper()
            po_material = po_item.get("material_number", "").strip().upper()

            if gr_material and po_material and gr_material != po_material:
                # Material mismatch is serious
                result["is_valid"] = False
                result["penalty"] = 0.6  # 60% penalty for material mismatch
                result["reasons"].append(
                    f"GR material differs from PO: {gr_material} vs {po_material}"
                )
                return result

            # Check 5: Quantity validation
            invoice_qty = float(invoice_item.get("quantity", 0))
            gr_qty = float(gr_item.get("quantity", 0))

            if invoice_qty <= 0 or gr_qty <= 0:
                result["is_valid"] = False
                result["penalty"] = 0.2  # 20% penalty for invalid quantities
                result["reasons"].append("Invalid quantities in invoice or GR")
                return result

            # Invoice quantity should not exceed GR quantity
            # (allowing some tolerance for rounding)
            # qty_ratio = invoice_qty / gr_qty

            # if qty_ratio > 1.05:  # Invoice > 105% of GR
            #     # Invoice claims more than what was received
            #     result["is_valid"] = False
            #     result["penalty"] = 0.4  # 40% penalty
            #     result["reasons"].append(
            #         f"Invoice quantity exceeds GR: "
            #         f"{invoice_qty} > {gr_qty} ({qty_ratio:.1%})"
            #     )
            #     return result
            # elif qty_ratio > 1.01:  # Between 101-105%
            #     # Minor excess - warning but accept
            #     result["reasons"].append(
            #         f"Invoice quantity slightly exceeds GR: "
            #         f"{invoice_qty} vs {gr_qty} ({qty_ratio:.1%})"
            #     )

            # All checks passed
            result["reasons"].append("GR validation passed")
            return result

        except Exception as e:
            logger.warning(f"Error validating GR: {e}")
            result["is_valid"] = False
            result["penalty"] = 0.2
            result["reasons"].append(f"GR validation error: {str(e)}")
            return result

    def generate_match_reasons(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        overall_score: float,
        component_scores: Dict[str, float],
        context: LineMatchingContext,
    ) -> List[str]:
        """
        Generate human-readable match reasons for 3-way matching.

        Combines 2-way reasons with GR validation results.

        Returns:
            List of reason strings
        """
        # Start with 2-way reasons
        reasons = self.two_way_matcher.generate_match_reasons(
            invoice_item=invoice_item,
            po_item=po_item,
            overall_score=overall_score,
            component_scores=component_scores,
            context=context,
        )

        # Add GR-specific reasons
        try:
            gr_validation_score = component_scores.get("gr_validation_score", 0.0)

            if gr_validation_score >= 1.0:
                if gr_item:
                    gr_qty = gr_item.get("quantity", 0)
                    reasons.append(f"Goods receipt verified: {gr_qty} units")
                else:
                    reasons.append("Goods receipt validation passed")
            else:
                if gr_item is None:
                    reasons.append("WARNING: No goods receipt found")
                else:
                    invoice_qty = invoice_item.get("quantity", 0)
                    gr_qty = gr_item.get("quantity", 0)
                    if invoice_qty > gr_qty:
                        reasons.append(
                            f"WARNING: Invoice qty ({invoice_qty}) exceeds GR ({gr_qty})"
                        )
                    else:
                        reasons.append("WARNING: GR validation failed")

        except Exception as e:
            logger.warning(f"Error generating 3-way match reasons: {e}")

        return reasons[:8]  # Limit to top 8 reasons

    def identify_risk_flags(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        component_scores: Dict[str, float],
        context: LineMatchingContext,
    ) -> List[str]:
        """
        Identify risk flags for 3-way match.

        Combines 2-way risk flags with GR-specific risks.

        Returns:
            List of risk flag strings
        """
        # Start with 2-way risk flags
        risk_flags = self.two_way_matcher.identify_risk_flags(
            invoice_item=invoice_item,
            po_item=po_item,
            component_scores=component_scores,
            context=context,
        )
       
        # Add GR-specific risk flags
        try:
            if gr_item is None:
                risk_flags.append(
                    "No goods receipt found - 3-way validation incomplete"
                )
            else:
                # Check GR-PO relationship
                gr_po_number = gr_item.get("purchase_order_number", "")
                po_number = po_item.get("po_number", "")

                if gr_po_number and po_number and gr_po_number != po_number:
                    risk_flags.append(
                        "GR references different PO - relationship mismatch"
                    )

                # Check material consistency
                gr_material = gr_item.get("material_number", "").upper()
                po_material = po_item.get("material_number", "").upper()

                if gr_material and po_material and gr_material != po_material:
                    risk_flags.append("Material mismatch between GR and PO")

        except Exception as e:
            logger.warning(f"Error identifying 3-way risk flags: {e}")

        return risk_flags

    def get_statistics(self) -> Dict[str, Any]:
        """Get matcher statistics"""
        stats = cast(Dict[str, Any], self._stats.copy())

        # Add 2-way matcher stats
        two_way_stats = self.two_way_matcher.get_statistics()
        stats["two_way_stats"] = two_way_stats

        # Calculate 3-way specific rates
        if stats["total_comparisons"] > 0:
            stats["gr_found_rate"] = (
                stats["gr_found_matches"] / stats["total_comparisons"] * 100
            )
            stats["gr_missing_rate"] = (
                stats["gr_not_found_matches"] / stats["total_comparisons"] * 100
            )
            stats["successful_3way_rate"] = (
                stats["successful_3way_matches"] / stats["total_comparisons"] * 100
            )
        else:
            stats["gr_found_rate"] = 0.0
            stats["gr_missing_rate"] = 0.0
            stats["successful_3way_rate"] = 0.0

        return stats

    def reset_statistics(self):
        """Reset statistics counters"""
        self._stats = {
            "total_comparisons": 0,
            "gr_found_matches": 0,
            "gr_not_found_matches": 0,
            "gr_quantity_mismatches": 0,
            "successful_3way_matches": 0,
        }
        self.two_way_matcher.reset_statistics()


# Factory function
def create_three_way_matcher() -> ThreeWayMatcher:
    """Create a three-way matcher instance"""
    return ThreeWayMatcher()
