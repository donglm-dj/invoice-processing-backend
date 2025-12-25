"""
Material Mapper (Simplified) - Maps invoice product names to PO materials

Core responsibilities:
- Fuzzy matching between invoice product_name and PO short_text/material_number
- Returns confidence scores for matching
- Works with Dict data from API (NO ORM models)

Removed:
- Database caching (use engine-level cache instead)
- Learning/training features
- Manual mapping rules (move to database config)
- Batch processing (handled by engine)
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.core.mapping.fuzzy_matcher import (
    FuzzyMatcher,
    create_material_matching_config,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


# ==================== DATA CLASSES ====================


@dataclass
class MaterialMatch:
    """Single material match result"""

    po_item_id: str
    po_number: str
    po_item_number: str
    material_number: Optional[str]
    material_description: str

    match_score: float  # 0-100
    match_status: str  # EXACT_MATCH, FUZZY_MATCH, LOW_CONFIDENCE, NO_MATCH
    match_algorithm: str  # levenshtein, token_set, etc.

    # Additional PO item info (for context)
    po_quantity: Optional[float] = None
    po_unit_price: Optional[float] = None
    po_unit: Optional[str] = None


@dataclass
class MaterialMappingResult:
    """Complete mapping result for one invoice item"""

    invoice_item_id: str
    invoice_product_name: str

    matches: List[MaterialMatch]
    best_match: Optional[MaterialMatch]

    mapping_status: str  # EXACT_MATCH, FUZZY_MATCH, MULTIPLE_MATCHES, NO_MATCH
    confidence_score: float  # 0-100 (from best match)
    requires_manual_review: bool


# ==================== MAIN MAPPER CLASS ====================


class MaterialMapper:
    """
    Simplified Material Mapper

    Core function: Fuzzy match invoice product_name to PO materials
    Works with Dict data from API
    """

    def __init__(self):
        """Initialize with default fuzzy matching config"""
        self.config = create_material_matching_config()
        self.fuzzy_matcher = FuzzyMatcher(self.config)

        logger.info("MaterialMapper initialized (simplified mode)")

    def map_invoice_item_to_po_items(
        self,
        invoice_item: Dict[str, Any],
        po_items: List[Dict[str, Any]],
        top_k: int = 5,
        min_confidence: float = 0.0,
    ) -> MaterialMappingResult:
        """
        Map one invoice item to PO items using fuzzy matching.

        Args:
            invoice_item: Invoice item Dict from API
                {
                    "invoice_item_id": "uuid",
                    "product_name": "Sản phẩm A",
                    "product_code": "SP-001",
                    "quantity": 100,
                    ...
                }
            po_items: List of PO item Dicts from API
                [
                    {
                        "id": "uuid",
                        "po_number": "PO-001",
                        "item_number": "00010",
                        "material_number": "MAT-001",
                        "short_text": "Material description",
                        "order_quantity": 100,
                        "net_price": 1000,
                        ...
                    },
                    ...
                ]
            top_k: Number of top matches to return
            min_confidence: Minimum confidence threshold (0-100)

        Returns:
            MaterialMappingResult with matches sorted by score
        """
        try:
            invoice_item_id = invoice_item.get("invoice_item_id", "")
            product_name = invoice_item.get("product_name", "").strip()

            if not product_name:
                logger.warning(f"Empty product_name for item {invoice_item_id}")
                return self._create_no_match_result(invoice_item)

            if not po_items:
                logger.warning("No PO items provided for matching")
                return self._create_no_match_result(invoice_item)

            # Perform fuzzy matching
            matches = self._perform_fuzzy_matching(
                invoice_item=invoice_item,
                po_items=po_items,
                top_k=top_k,
            )

            # Filter by confidence
            if min_confidence > 0:
                matches = [m for m in matches if m.match_score >= min_confidence]

            # Analyze results
            result = self._analyze_matches(
                invoice_item=invoice_item,
                matches=matches,
            )

            logger.debug(
                f"Mapped '{product_name}' -> {len(matches)} matches, "
                f"status: {result.mapping_status}, "
                f"best_score: {result.confidence_score:.1f}"
            )

            return result

        except Exception as e:
            logger.error(f"Material mapping failed: {e}", exc_info=True)
            return self._create_error_result(invoice_item, str(e))

    def map_batch(
        self,
        invoice_items: List[Dict[str, Any]],
        po_items: List[Dict[str, Any]],
        top_k: int = 5,
        min_confidence: float = 0.0,
    ) -> List[MaterialMappingResult]:
        """
        Map multiple invoice items to PO items.

        Simple sequential processing.
        Engine can optimize with parallel processing if needed.
        """
        results = []

        for invoice_item in invoice_items:
            try:
                result = self.map_invoice_item_to_po_items(
                    invoice_item=invoice_item,
                    po_items=po_items,
                    top_k=top_k,
                    min_confidence=min_confidence,
                )
                results.append(result)
            except Exception as e:
                logger.error(
                    f"Failed to map item {invoice_item.get('invoice_item_id')}: {e}"
                )
                results.append(self._create_error_result(invoice_item, str(e)))

        
        return results

    # ==================== PRIVATE METHODS ====================

    def _perform_fuzzy_matching(
        self,
        invoice_item: Dict[str, Any],
        po_items: List[Dict[str, Any]],
        top_k: int,
    ) -> List[MaterialMatch]:
        """
        Perform fuzzy matching using FuzzyMatcher.
        Returns sorted list of MaterialMatch objects.
        """
        try:
            product_name = invoice_item.get("product_name", "")
            product_code = invoice_item.get("product_code", "")

            # Prepare PO items data for fuzzy matcher
            po_items_data = []
            for po_item in po_items:
                short_text = po_item.get("short_text", "").strip()
                if not short_text:
                    continue  # Skip items without description

                
                po_item_id = str(po_item.get("po_item_id", ""))
                if not po_item_id or po_item_id == "":
                    logger.warning(f"PO item has no ID: {po_item}")
                    continue  # ✅ Skip items without ID

                po_items_data.append(
                    {
                        "short_text": short_text,
                        "material_number": po_item.get("material_number", ""),
                        "po_item_id": str(po_item.get("po_item_id", "")),
                        "po_number": po_item.get("po_number", ""),
                        "item_number": po_item.get("item_number", ""),
                        "order_quantity": po_item.get("order_quantity"),
                        "net_price": po_item.get("net_price"),
                        "order_unit": po_item.get("order_unit"),
                    }
                )

            if not po_items_data:
                return []

            # Use FuzzyMatcher
            fuzzy_results = self.fuzzy_matcher.match_material_names(
                invoice_product_name=product_name,
                po_items_data=po_items_data,
                return_multiple=True,
                limit=top_k,
            )

            # Convert to MaterialMatch objects
            matches = []
            for fuzzy_match in fuzzy_results:
                info = fuzzy_match.additional_info or {}

                # Check for exact material code match (bonus)
                material_number = info.get("material_number", "")
                is_exact_code_match = (
                    product_code
                    and material_number
                    and product_code.upper() == material_number.upper()
                )

                # Determine match status
                score = fuzzy_match.similarity_score
                if is_exact_code_match or score >= 95.0:
                    status = "EXACT_MATCH"
                elif score >= 80.0:
                    status = "FUZZY_MATCH"
                elif score >= 60.0:
                    status = "LOW_CONFIDENCE"
                else:
                    status = "NO_MATCH"

                match = MaterialMatch(
                    po_item_id=info.get("po_item_id", ""),
                    po_number=info.get("po_number", ""),
                    po_item_number=info.get("item_number", ""),
                    material_number=material_number,
                    material_description=fuzzy_match.matched_text,
                    match_score=score,
                    match_status=status,
                    match_algorithm=fuzzy_match.algorithm_used.value,
                    po_quantity=info.get("order_quantity"),
                    po_unit_price=info.get("net_price"),
                    po_unit=info.get("order_unit"),
                )

                matches.append(match)

            # Sort by score descending
            matches.sort(key=lambda x: x.match_score, reverse=True)

            return matches

        except Exception as e:
            logger.error(f"Fuzzy matching failed: {e}", exc_info=True)
            return []

    def _analyze_matches(
        self,
        invoice_item: Dict[str, Any],
        matches: List[MaterialMatch],
    ) -> MaterialMappingResult:
        """Analyze matches and determine overall mapping status"""

        invoice_item_id = invoice_item.get("invoice_item_id", "")
        product_name = invoice_item.get("product_name", "")

        if not matches:
            return MaterialMappingResult(
                invoice_item_id=invoice_item_id,
                invoice_product_name=product_name,
                matches=[],
                best_match=None,
                mapping_status="NO_MATCH",
                confidence_score=0.0,
                requires_manual_review=True,
            )

        best_match = matches[0]
        best_score = best_match.match_score

        # Determine overall mapping status
        if best_match.match_status == "EXACT_MATCH":
            mapping_status = "EXACT_MATCH"
            requires_review = False
        elif best_score >= 80.0:
            # Check if there are multiple similar matches
            if len(matches) > 1 and (best_score - matches[1].match_score) < 10.0:
                mapping_status = "MULTIPLE_MATCHES"
                requires_review = True
            else:
                mapping_status = "FUZZY_MATCH"
                requires_review = False
        elif best_score >= 60.0:
            mapping_status = "LOW_CONFIDENCE"
            requires_review = True
        else:
            mapping_status = "NO_MATCH"
            requires_review = True

        return MaterialMappingResult(
            invoice_item_id=invoice_item_id,
            invoice_product_name=product_name,
            matches=matches,
            best_match=best_match,
            mapping_status=mapping_status,
            confidence_score=best_score,
            requires_manual_review=requires_review,
        )

    def _create_no_match_result(
        self, invoice_item: Dict[str, Any]
    ) -> MaterialMappingResult:
        """Create a no-match result"""
        return MaterialMappingResult(
            invoice_item_id=invoice_item.get("invoice_item_id", ""),
            invoice_product_name=invoice_item.get("product_name", ""),
            matches=[],
            best_match=None,
            mapping_status="NO_MATCH",
            confidence_score=0.0,
            requires_manual_review=True,
        )

    def _create_error_result(
        self, invoice_item: Dict[str, Any], error_msg: str
    ) -> MaterialMappingResult:
        """Create an error result"""
        return MaterialMappingResult(
            invoice_item_id=invoice_item.get("invoice_item_id", ""),
            invoice_product_name=invoice_item.get("product_name", ""),
            matches=[],
            best_match=None,
            mapping_status="ERROR",
            confidence_score=0.0,
            requires_manual_review=True,
        )


# ==================== FACTORY FUNCTION ====================


def create_material_mapper() -> MaterialMapper:
    """Create a MaterialMapper instance with default config"""
    return MaterialMapper()


# ==================== HELPER FUNCTIONS ====================


def convert_mapping_results_to_context_format(
    results: List[MaterialMappingResult],
) -> Dict[str, Dict[str, Any]]:
    """
    Convert MaterialMappingResult list to format for LineMatchingContext.

    Returns:
        Dict mapping invoice_item_id -> {po_item_id -> mapping_info}
        {
            "invoice_item_uuid_1": {
                "po_item_uuid_a": {
                    "confidence": 95.0,
                    "status": "EXACT_MATCH",
                    "material_number": "MAT-001",
                    "match_score": 0.95,
                },
                "po_item_uuid_b": {
                    "confidence": 85.0,
                    "status": "FUZZY_MATCH",
                    "material_number": "MAT-002",
                    "match_score": 0.85,
                },
            },
            ...
        }
    """
    context_mappings = {}

    for result in results:
        invoice_item_id = result.invoice_item_id
        
        if not invoice_item_id:
            logger.warning("Skipping result with empty invoice_item_id")
            continue

        # ✅ Create nested dict for this invoice item
        po_mappings = {}

        # Add all matches (not just best match)
        for match in result.matches:
            po_item_id = match.po_item_id
            
            if not po_item_id or po_item_id.strip() == "":
                logger.warning(
                    f"Skipping match for invoice {invoice_item_id}: po_item_id is empty"
                )
                continue

            # Store mapping info
            po_mappings[po_item_id] = {
                "confidence": match.match_score,  # 0-100 scale
                "status": match.match_status,
                "material_number": match.material_number,
                "material_description": match.material_description,
                "match_score": match.match_score / 100.0,  # 0-1 scale
                "match_algorithm": match.match_algorithm,
            }

        # Only add if we have mappings
        if po_mappings:
            context_mappings[invoice_item_id] = po_mappings
            logger.debug(
                f"Added mappings for invoice item {invoice_item_id}: "
                f"{len(po_mappings)} PO items"
            )

    logger.info(
        f"Converted {len(context_mappings)} invoice items with "
        f"{sum(len(v) for v in context_mappings.values())} total mappings"
    )

    return context_mappings
