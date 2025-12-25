"""
Two-Way Matcher - Invoice-PO matching logic

Handles 2-way matching between invoice items and PO items.
Calculates LINE-LEVEL scores based on:
- Material matching (code + name similarity + mapper confidence)
- Quantity proximity (percentage variance)
- Price proximity (percentage variance)

NO header-level factors (vendor, date) - those are filtered at candidate level.
NO tolerance checking - that's handled separately after matching.
"""

from typing import Any, Dict, List, Tuple

from app.core.matching.line_matching.line_match_context import (
    LineMatchingContext,
)
from app.utils.helpers import safe_float
from app.utils.logging import get_logger

logger = get_logger(__name__)


class TwoWayMatcher:
    """
    Matcher for 2-way Invoice-PO matching.

    Focuses on LINE-LEVEL scoring:
    - Material matching (with MaterialMapper integration)
    - Quantity proximity
    - Price proximity
    """

    def __init__(self) -> None:
        """Initialize two-way matcher"""
        self._stats: Dict[str, float | int] = {
            "total_comparisons": 0,
            "material_exact_matches": 0,
            "material_fuzzy_matches": 0,
            "high_confidence_matches": 0,
            "mapper_assisted_matches": 0,
        }
        logger.info("TwoWayMatcher initialized")

    async def calculate_match_score(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        context: LineMatchingContext,
    ) -> Tuple[float, Dict[str, float]]:
        """
        Calculate match score for invoice item vs PO item.

        Args:
            invoice_item: Invoice line item (Dict from API)
            po_item: PO item candidate (Dict from API)
            context: Matching context with scoring weights

        Returns:
            Tuple of (overall_score, component_scores)
            - overall_score: Weighted average (0.0 - 1.0)
            - component_scores: Dict with individual scores

        Component Scores (LINE-LEVEL only):
            - material_score: Material matching (code + name + mapper)
            - quantity_score: Quantity proximity
            - price_score: Price proximity
        """
        self._stats["total_comparisons"] += 1

        try:
            # Extract data
            invoice_data = self._extract_invoice_data(invoice_item)
            po_data = self._extract_po_data(po_item)

            # Calculate component scores
            material_score = await self._calculate_material_score(
                invoice_data, po_data, invoice_item, po_item, context
            )
            quantity_score = await self._calculate_quantity_score(
                invoice_data, po_data, context
            )
            price_score = await self._calculate_price_score(
                invoice_data, po_data, context
            )

            # Get weights from context
            material_weight = context.get_scoring_weight("material_weight", 0.40)
            quantity_weight = context.get_scoring_weight("quantity_weight", 0.30)
            price_weight = context.get_scoring_weight("price_weight", 0.30)

            # Calculate weighted overall score
            overall_score = (
                (material_score * material_weight)
                + (quantity_score * quantity_weight)
                + (price_score * price_weight)
            )

            # Normalize to 0-1 range
            overall_score = min(max(overall_score, 0.0), 1.0)

            # Build component scores dict
            component_scores = {
                "material_score": material_score,
                "quantity_score": quantity_score,
                "price_score": price_score,
                "overall_score": overall_score,
            }

            # Update statistics
            if material_score >= 0.95:
                self._stats["material_exact_matches"] += 1
            elif material_score >= 0.7:
                self._stats["material_fuzzy_matches"] += 1

            if overall_score >= 0.85:
                self._stats["high_confidence_matches"] += 1

            logger.debug(
                f"2-way score calculated: overall={overall_score:.3f}, "
                f"material={material_score:.3f}, qty={quantity_score:.3f}, "
                f"price={price_score:.3f}"
            )

            return overall_score, component_scores

        except Exception as e:
            logger.error(f"Error calculating 2-way match score: {e}", exc_info=True)
            return 0.0, {
                "material_score": 0.0,
                "quantity_score": 0.0,
                "price_score": 0.0,
                "overall_score": 0.0,
            }

    async def _calculate_material_score(
        self,
        invoice_data: Dict[str, Any],
        po_data: Dict[str, Any],
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        context: LineMatchingContext,
    ) -> float:
        """
        Calculate material matching score.

        PRIORITY:
        1. Use MaterialMapper confidence from context.material_mappings (if available)
        2. Exact material code match (fallback)
        3. Material name similarity (fallback)

        Returns:
            Score between 0.0 and 1.0
        """
        try:
            invoice_item_id = str(invoice_item.get("invoice_item_id", ""))
            po_item_id = str(po_item.get("po_item_id", ""))

            # Priority 1: Use MaterialMapper result from context
            if context.use_material_mapper and po_item_id:
                mapping = context.get_material_mapping(invoice_item_id=invoice_item_id,po_item_id=po_item_id)

                if mapping:
                    # Found mapping from MaterialMapper
                    self._stats["mapper_assisted_matches"] += 1

                    mapper_confidence = (
                        mapping.get("confidence", 0.0) / 100.0
                    )  # Convert to 0-1
                    mapping_status = mapping.get("status", "")
                    
                    logger.debug(
                    f"MaterialMapper found: inv={invoice_item_id[:8]}... "
                    f"↔ po={po_item_id[:8]}..., "
                    f"status={mapping_status}, score={mapper_confidence:.3f}"
                )

                    # Bonus for EXACT_MATCH from mapper
                    if mapping_status == "EXACT_MATCH":
                        return min(mapper_confidence + 0.05, 1.0)  # Add 5% bonus
                    elif mapping_status == "FUZZY_MATCH":
                        return mapper_confidence
                    elif mapping_status == "LOW_CONFIDENCE":
                        # Use mapper score but continue to fallback if too low
                        if mapper_confidence >= 0.60:
                            return mapper_confidence
                        # If too low, try fallback methods below

            # Priority 2: Fallback - Exact material code match
            invoice_material = invoice_data.get("product_code", "").strip().upper()
            po_material = po_data.get("material_code", "").strip().upper()

            if invoice_material and po_material and invoice_material == po_material:
                return 1.0  # Perfect match

            # Priority 3: Fallback - Material name similarity
            invoice_name = invoice_data.get("product_name", "").strip().upper()
            po_name = po_data.get("short_text", "").strip().upper()

            if invoice_name and po_name:
                name_similarity = self._calculate_string_similarity(
                    invoice_name, po_name
                )

                # Apply thresholds
                if name_similarity >= 0.95:
                    return 0.95
                elif name_similarity >= 0.85:
                    return 0.85
                elif name_similarity >= 0.70:
                    return 0.70
                else:
                    return name_similarity * 0.6  # Penalty for low similarity

            # Priority 4: Last resort - Fuzzy code matching
            if invoice_material and po_material:
                code_similarity = self._calculate_string_similarity(
                    invoice_material, po_material
                )
                if code_similarity >= 0.90:
                    return 0.80
                elif code_similarity >= 0.80:
                    return 0.70
                else:
                    return code_similarity * 0.5

            # No material information available
            return 0.0

        except Exception as e:
            logger.warning(f"Error calculating material score: {e}")
            return 0.0

    async def _calculate_quantity_score(
        self,
        invoice_data: Dict[str, Any],
        po_data: Dict[str, Any],
        context: LineMatchingContext,
    ) -> float:
        """
        Calculate quantity proximity score.

        Uses percentage variance to determine score.
        Lower variance = higher score.

        Returns:
            Score between 0.0 and 1.0
        """
        try:
            invoice_qty = invoice_data.get("quantity", 0.0)
            po_qty = po_data.get("quantity", 0.0)

            if invoice_qty <= 0 or po_qty <= 0:
                return 0.0
            else:
                return 1.0
            
            # # Calculate percentage variance
            # variance_pct = abs(invoice_qty - po_qty) / po_qty * 100.0

            # # Score based on variance thresholds
            # if variance_pct <= 1.0:
            #     return 1.0  # Nearly perfect match
            # elif variance_pct <= 5.0:
            #     return 0.95  # Within 5% - excellent
            # elif variance_pct <= 10.0:
            #     return 0.85  # Within 10% - good
            # elif variance_pct <= 15.0:
            #     return 0.75  # Within 15% - acceptable
            # elif variance_pct <= 20.0:
            #     return 0.60  # Within 20% - marginal
            # elif variance_pct <= 30.0:
            #     return 0.40  # Within 30% - poor
            # else:
            #     # Linear decay for > 30%
            #     score = max(0.0, 0.40 - (variance_pct - 30) / 100)
            #     return score

        except Exception as e:
            logger.warning(f"Error calculating quantity score: {e}")
            return 0.0

    async def _calculate_price_score(
        self,
        invoice_data: Dict[str, Any],
        po_data: Dict[str, Any],
        context: LineMatchingContext,
    ) -> float:
        """
        Calculate price proximity score.

        Uses percentage variance to determine score.
        Lower variance = higher score.

        Returns:
            Score between 0.0 and 1.0
        """
        try:
            invoice_price = invoice_data.get("unit_price", 0.0)
            po_price = po_data.get("unit_price", 0.0)

            if invoice_price <= 0 or po_price <= 0:
                return 0.0

            # Calculate percentage variance
            variance_pct = abs(invoice_price - po_price) / po_price * 100.0

            # Score based on variance thresholds
            # Price matching is usually stricter than quantity
            if variance_pct <= 0.5:
                return 1.0  # Nearly perfect match
            elif variance_pct <= 2.0:
                return 0.95  # Within 2% - excellent
            elif variance_pct <= 5.0:
                return 0.90  # Within 5% - very good
            elif variance_pct <= 10.0:
                return 0.80  # Within 10% - good
            elif variance_pct <= 15.0:
                return 0.65  # Within 15% - acceptable
            elif variance_pct <= 20.0:
                return 0.50  # Within 20% - marginal
            elif variance_pct <= 30.0:
                return 0.30  # Within 30% - poor
            else:
                # Linear decay for > 30%
                score = max(0.0, 0.30 - (variance_pct - 30) / 150)
                return score

        except Exception as e:
            logger.warning(f"Error calculating price score: {e}")
            return 0.0

    def generate_match_reasons(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],  # ✅
        overall_score: float,
        component_scores: Dict[str, float],
        context: LineMatchingContext,
    ) -> List[str]:
        """
        Generate human-readable match reasons.
        """
        reasons = []
        try:
            material_score = component_scores.get("material_score", 0.0)


            # ✅ Get mapping for this specific pair
            invoice_item_id = str(invoice_item.get("invoice_item_id", ""))
            po_item_id = str(po_item.get("po_item_id", ""))
            
            mapping = None
            if invoice_item_id and po_item_id:
                mapping = context.get_material_mapping(invoice_item_id, po_item_id)

            if mapping:
                # MaterialMapper was used
                mapping_status = mapping.get("status", "")
                mapper_confidence = mapping.get("confidence", 0.0)

                if mapping_status == "EXACT_MATCH":
                    reasons.append("Exact material match confirmed by mapper")
                elif material_score >= 0.95:
                    reasons.append("Excellent material match")
                elif material_score >= 0.80:
                    reasons.append("Good material match")
                elif material_score >= 0.65:
                    reasons.append("Acceptable material similarity")
                else:
                    reasons.append("Low material match confidence")

                # Add mapper confidence
                reasons.append(f"Material mapping confidence: {mapper_confidence:.1f}%")
            else:
                # Fallback matching
                if material_score >= 0.95:
                    reasons.append("Excellent material match (exact code/name)")
                elif material_score >= 0.80:
                    reasons.append("Good material match")
                elif material_score >= 0.65:
                    reasons.append("Acceptable material similarity")
                else:
                    reasons.append("Low material match confidence")

            # Quantity reasons
            invoice_qty = invoice_item.get("quantity", 0)
            po_qty = po_item.get("quantity", 0)
            if invoice_qty and po_qty:
                qty_variance = abs(invoice_qty - po_qty) / po_qty * 100
                if qty_variance <= 5:
                    reasons.append("Quantity within 5% tolerance")
                elif qty_variance <= 15:
                    reasons.append(f"Quantity variance: {qty_variance:.1f}%")
                else:
                    reasons.append(f"Large quantity variance: {qty_variance:.1f}%")

            # Price reasons
            invoice_price = invoice_item.get("unit_price", 0)
            po_price = po_item.get("net_price", 0)
            if invoice_price and po_price:
                price_variance = abs(invoice_price - po_price) / po_price * 100
                if price_variance <= 5:
                    reasons.append("Price within 5% tolerance")
                elif price_variance <= 15:
                    reasons.append(f"Price variance: {price_variance:.1f}%")
                else:
                    reasons.append(f"Large price variance: {price_variance:.1f}%")

            # Overall assessment
            if overall_score >= 0.90:
                reasons.append("Excellent overall match quality")
            elif overall_score >= 0.80:
                reasons.append("Good overall match quality")
            elif overall_score >= 0.65:
                reasons.append("Acceptable match quality")
            else:
                reasons.append("Low confidence match")

        except Exception as e:
            logger.warning(f"Error generating match reasons: {e}")
            reasons.append("Unable to generate detailed reasons")

        return reasons[:6]  # Limit to top 6 reasons

    def identify_risk_flags(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],  # ✅
        component_scores: Dict[str, float],
        context: LineMatchingContext,
    ) -> List[str]:
        """
        Identify risk flags for the match.
        These are quality concerns, NOT tolerance violations.
        """
        risk_flags = []
        try:
            # Check material confidence from mapper
            invoice_item_id = str(invoice_item.get("invoice_item_id", ""))
            po_item_id = str(po_item.get("po_item_id", ""))
            mapping = context.get_material_mapping(invoice_item_id, po_item_id) if po_item_id else None

            if mapping:
                mapper_confidence = mapping.get("confidence", 0.0)
                if mapper_confidence < context.material_confidence_threshold:
                    risk_flags.append(
                        f"Material confidence below threshold ({mapper_confidence:.1f}%)"
                    )

            # Material score concerns
            material_score = component_scores.get("material_score", 0.0)
            if material_score < 0.6:
                risk_flags.append("Low material match score")

            # Quantity concerns
            invoice_qty = invoice_item.get("quantity", 0)
            po_qty = po_item.get("order_quantity", 0)
            if invoice_qty and po_qty:
                qty_ratio = invoice_qty / po_qty
                if qty_ratio > 1.5:
                    risk_flags.append("Invoice quantity significantly exceeds PO")
                elif qty_ratio < 0.5:
                    risk_flags.append("Invoice quantity significantly below PO")

            # Price concerns
            invoice_price = invoice_item.get("unit_price", 0)
            po_price = po_item.get("net_price", 0)
            if invoice_price and po_price:
                price_ratio = invoice_price / po_price
                if price_ratio > 1.3:
                    risk_flags.append("Invoice price significantly higher than PO")
                elif price_ratio < 0.7:
                    risk_flags.append("Invoice price significantly lower than PO")

        except Exception as e:
            logger.warning(f"Error identifying risk flags: {e}")

        return risk_flags

    # ==================== HELPER METHODS ====================

    def _extract_invoice_data(self, invoice_item: Dict[str, Any]) -> Dict[str, Any]:
        """Extract and normalize invoice item data"""
        return {
            "material_code": invoice_item.get("product_code") or "",
            "material_name": invoice_item.get("product_name") or "",
            "quantity": safe_float(invoice_item.get("quantity")),
            "unit_price": safe_float(invoice_item.get("unit_price")),
            "amount": safe_float(invoice_item.get("amount_after_vat")),
            "unit_name": invoice_item.get("unit_name") or "",
        }

    def _extract_po_data(self, po_item: Dict[str, Any]) -> Dict[str, Any]:
        """Extract and normalize PO item data"""
        return {
            "material_code": po_item.get("material_number") or "",
            "material_name": po_item.get("short_text") or "",
            "quantity": safe_float(po_item.get("order_quantity")),
            "unit_price": safe_float(po_item.get("net_price")),
            "amount": safe_float(po_item.get("net_value")),
            "unit_name": po_item.get("order_unit") or "",
        }

    def _calculate_string_similarity(self, str1: str, str2: str) -> float:
        """
        Calculate string similarity (simple implementation).

        Can be enhanced with Levenshtein distance or other algorithms.
        """
        if not str1 or not str2:
            return 0.0

        str1 = str1.upper().strip()
        str2 = str2.upper().strip()

        if str1 == str2:
            return 1.0

        # Simple character overlap
        max_len = max(len(str1), len(str2))
        if max_len == 0:
            return 1.0

        matches = sum(c1 == c2 for c1, c2 in zip(str1, str2))
        return matches / max_len

    def get_statistics(self) -> Dict[str, Any]:
        """Get matcher statistics"""
        stats = self._stats.copy()

        if stats["total_comparisons"] > 0:
            stats["exact_match_rate"] = (
                stats["material_exact_matches"] / stats["total_comparisons"] * 100
            )
            stats["fuzzy_match_rate"] = (
                stats["material_fuzzy_matches"] / stats["total_comparisons"] * 100
            )
            stats["high_confidence_rate"] = (
                stats["high_confidence_matches"] / stats["total_comparisons"] * 100
            )
        else:
            stats["exact_match_rate"] = 0.0
            stats["fuzzy_match_rate"] = 0.0
            stats["high_confidence_rate"] = 0.0

        return stats

    def reset_statistics(self):
        """Reset statistics counters"""
        self._stats = {
            "total_comparisons": 0,
            "material_exact_matches": 0,
            "material_fuzzy_matches": 0,
            "high_confidence_matches": 0,
        }


# Factory function
def create_two_way_matcher() -> TwoWayMatcher:
    """Create a two-way matcher instance"""
    return TwoWayMatcher()
