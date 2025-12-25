"""
Fuzzy String Matching Utilities Module

This module provides fuzzy matching capabilities for:
1. Material/Product name matching between invoice items and PO items
2. Vendor matching based on tax codes
3. Generic fuzzy string matching with various algorithms

The module uses multiple matching algorithms and provides configurable
similarity thresholds for different use cases.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import Enum
from typing import Dict, List, Optional, Union

from rapidfuzz import fuzz

from app.utils.exceptions import FuzzyMatchingError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class MatchingAlgorithm(Enum):
    """Available fuzzy matching algorithms"""

    RATIO = "ratio"  # Basic ratio
    PARTIAL_RATIO = "partial_ratio"  # Partial string matching
    TOKEN_SORT = "token_sort_ratio"  # Token sort ratio
    TOKEN_SET = "token_set_ratio"  # Token set ratio
    WEIGHTED = "weighted"  # Weighted combination
    JARO_WINKLER = "jaro_winkler"  # Jaro-Winkler distance


class MatchType(Enum):
    """Types of matching operations"""

    MATERIAL = "material"
    VENDOR = "vendor"
    GENERIC = "generic"


@dataclass
class MatchResult:
    """Result of a fuzzy matching operation"""

    matched_text: str
    original_text: str
    similarity_score: float
    algorithm_used: MatchingAlgorithm
    match_type: MatchType
    normalized_original: str
    normalized_matched: str
    confidence_level: str  # LOW, MEDIUM, HIGH
    additional_info: Optional[Dict] = None


@dataclass
class FuzzyMatchConfig:
    """Configuration for fuzzy matching operations"""

    # Similarity thresholds
    high_confidence_threshold: float = 90.0
    medium_confidence_threshold: float = 70.0
    minimum_threshold: float = 50.0

    # Algorithm preferences
    primary_algorithm: MatchingAlgorithm = MatchingAlgorithm.WEIGHTED
    fallback_algorithms: List[MatchingAlgorithm] = field(default_factory=list)

    # Text preprocessing options
    normalize_unicode: bool = True
    remove_punctuation: bool = True
    lowercase: bool = True
    remove_extra_spaces: bool = True
    remove_stop_words: bool = True

    # Material-specific options
    material_stop_words: Optional[List[str]] = None
    material_synonyms: Optional[Dict[str, List[str]]] = None

    # Vendor-specific options
    vendor_name_weight: float = 0.7
    vendor_address_weight: float = 0.3

    def __post_init__(self):
        if self.fallback_algorithms is None:
            self.fallback_algorithms = [
                MatchingAlgorithm.TOKEN_SORT,
                MatchingAlgorithm.PARTIAL_RATIO,
                MatchingAlgorithm.RATIO,
            ]

        if self.material_stop_words is None:
            self.material_stop_words = [
                "cái",
                "chiếc",
                "bộ",
                "gói",
                "hộp",
                "thùng",
                "kg",
                "lít",
                "mét",
                "cm",
                "mm",
                "inch",
                "piece",
                "set",
                "box",
                "pack",
                "của",
                "cho",
                "với",
                "và",
                "hoặc",
                "the",
                "of",
                "for",
                "and",
                "or",
            ]

        if self.material_synonyms is None:
            self.material_synonyms = {
                "máy tính": ["computer", "pc", "laptop"],
                "điện thoại": ["phone", "mobile", "smartphone"],
                "màn hình": ["monitor", "display", "screen"],
                "bàn phím": ["keyboard"],
                "chuột": ["mouse"],
            }


class FuzzyMatcher:
    """Main fuzzy matching class with support for different matching types"""

    def __init__(self, config: Optional[FuzzyMatchConfig] = None):
        self.config = config or FuzzyMatchConfig()
        self.logger = get_logger(f"{__name__}.{self.__class__.__name__}")

        # Compile regex patterns for efficiency
        self._punctuation_pattern = re.compile(r"[^\w\s]", re.UNICODE)
        self._extra_spaces_pattern = re.compile(r"\s+")
        self._number_unit_pattern = re.compile(
            r"\b(\d+(?:\.\d+)?)\s*(kg|g|lít|ml|m|cm|mm|inch|piece|pcs|set|box)\b",
            re.IGNORECASE,
        )

    def normalize_text(
        self, text: str, match_type: MatchType = MatchType.GENERIC
    ) -> str:
        """
        Normalize text for better matching

        Args:
            text: Input text to normalize
            match_type: Type of matching (affects normalization rules)

        Returns:
            Normalized text string
        """
        if not text:
            return ""

        try:
            normalized = text.strip()

            # Unicode normalization
            if self.config.normalize_unicode:
                normalized = unicodedata.normalize("NFKD", normalized)

            # Lowercase conversion
            if self.config.lowercase:
                normalized = normalized.lower()

            # Remove punctuation
            if self.config.remove_punctuation:
                normalized = self._punctuation_pattern.sub(" ", normalized)

            # Remove extra spaces
            if self.config.remove_extra_spaces:
                normalized = self._extra_spaces_pattern.sub(" ", normalized).strip()

            # Match type specific normalization
            if match_type == MatchType.MATERIAL:
                normalized = self._normalize_material_text(normalized)
            elif match_type == MatchType.VENDOR:
                normalized = self._normalize_vendor_text(normalized)

            return normalized

        except Exception as e:
            self.logger.error(f"Error normalizing text '{text}': {e}")
            return text.strip().lower()

    def _normalize_material_text(self, text: str) -> str:
        """Normalize material/product text"""
        # Remove stop words
        if self.config.remove_stop_words and self.config.material_stop_words:
            words = text.split()
            words = [w for w in words if w not in self.config.material_stop_words]
            text = " ".join(words)

        # Standardize units and numbers
        text = self._number_unit_pattern.sub(r"\1\2", text)

        # Apply synonyms
        if self.config.material_synonyms:
            for key, synonyms in self.config.material_synonyms.items():
                for synonym in synonyms:
                    text = text.replace(synonym, key)

        return text

    def _normalize_vendor_text(self, text: str) -> str:
        """Normalize vendor text"""
        # Remove common vendor suffixes/prefixes
        vendor_keywords = [
            "công ty",
            "cty",
            "co ltd",
            "ltd",
            "inc",
            "corp",
            "corporation",
        ]

        for keyword in vendor_keywords:
            text = text.replace(keyword, "").strip()

        return text

    def calculate_similarity(
        self, text1: str, text2: str, algorithm: Optional[MatchingAlgorithm] = None
    ) -> float:
        """
        Calculate similarity score between two texts using specified algorithm

        Args:
            text1: First text
            text2: Second text
            algorithm: Algorithm to use (default: config.primary_algorithm)

        Returns:
            Similarity score (0-100)
        """
        if not text1 or not text2:
            return 0.0

        algorithm = algorithm or self.config.primary_algorithm

        try:
            if algorithm == MatchingAlgorithm.RATIO:
                return fuzz.ratio(text1, text2)
            elif algorithm == MatchingAlgorithm.PARTIAL_RATIO:
                return fuzz.partial_ratio(text1, text2)
            elif algorithm == MatchingAlgorithm.TOKEN_SORT:
                return fuzz.token_sort_ratio(text1, text2)
            elif algorithm == MatchingAlgorithm.TOKEN_SET:
                return fuzz.token_set_ratio(text1, text2)
            elif algorithm == MatchingAlgorithm.WEIGHTED:
                return self._calculate_weighted_similarity(text1, text2)
            elif algorithm == MatchingAlgorithm.JARO_WINKLER:
                return self._calculate_jaro_winkler(text1, text2) * 100
            else:
                return fuzz.ratio(text1, text2)

        except Exception as e:
            self.logger.error(f"Error calculating similarity with {algorithm}: {e}")
            return 0.0

    def _calculate_weighted_similarity(self, text1: str, text2: str) -> float:
        """Calculate weighted similarity using multiple algorithms"""
        scores = []
        weights = []

        # Ratio score
        ratio_score = fuzz.ratio(text1, text2)
        scores.append(ratio_score)
        weights.append(0.25)

        # Partial ratio (good for substring matching)
        partial_score = fuzz.partial_ratio(text1, text2)
        scores.append(partial_score)
        weights.append(0.25)

        # Token sort (good for word order differences)
        token_sort_score = fuzz.token_sort_ratio(text1, text2)
        scores.append(token_sort_score)
        weights.append(0.30)

        # Token set (good for subset matching)
        token_set_score = fuzz.token_set_ratio(text1, text2)
        scores.append(token_set_score)
        weights.append(0.20)

        # Calculate weighted average
        weighted_score = sum(score * weight for score, weight in zip(scores, weights))

        return weighted_score

    def _calculate_jaro_winkler(self, text1: str, text2: str) -> float:
        """Calculate Jaro-Winkler similarity (simplified implementation)"""
        # Using difflib's SequenceMatcher as approximation
        return SequenceMatcher(None, text1, text2).ratio()

    def _get_confidence_level(self, score: float) -> str:
        """Determine confidence level based on score"""
        if score >= self.config.high_confidence_threshold:
            return "HIGH"
        elif score >= self.config.medium_confidence_threshold:
            return "MEDIUM"
        else:
            return "LOW"

    def find_best_match(
        self,
        query: str,
        choices: List[str],
        match_type: MatchType = MatchType.GENERIC,
        return_multiple: bool = False,
        limit: int = 1,
    ) -> Union[MatchResult, List[MatchResult], None]:
        """
        Find best matching string(s) from a list of choices

        Args:
            query: String to match against
            choices: List of candidate strings
            match_type: Type of matching operation
            return_multiple: Whether to return multiple results
            limit: Maximum number of results to return

        Returns:
            MatchResult or List of MatchResults
        """
        if not query or not choices:
            return [] if return_multiple else None

        try:
            # Normalize query
            normalized_query = self.normalize_text(query, match_type)

            # Normalize choices
            normalized_choices = [
                self.normalize_text(choice, match_type) for choice in choices
            ]

            # Calculate similarities for all choices
            results = []
            for i, (original_choice, normalized_choice) in enumerate(
                zip(choices, normalized_choices)
            ):
                if not normalized_choice:
                    continue

                # Try primary algorithm first
                score = self.calculate_similarity(
                    normalized_query, normalized_choice, self.config.primary_algorithm
                )

                # Try fallback algorithms if score is too low
                best_score = score
                best_algorithm = self.config.primary_algorithm

                if score < self.config.medium_confidence_threshold:
                    for fallback_algo in self.config.fallback_algorithms:
                        fallback_score = self.calculate_similarity(
                            normalized_query, normalized_choice, fallback_algo
                        )
                        if fallback_score > best_score:
                            best_score = fallback_score
                            best_algorithm = fallback_algo

                # Only include results above minimum threshold
                if best_score >= self.config.minimum_threshold:
                    result = MatchResult(
                        matched_text=original_choice,
                        original_text=query,
                        similarity_score=best_score,
                        algorithm_used=best_algorithm,
                        match_type=match_type,
                        normalized_original=normalized_query,
                        normalized_matched=normalized_choice,
                        confidence_level=self._get_confidence_level(best_score),
                    )
                    results.append(result)

            # Sort by similarity score (descending)
            results.sort(key=lambda x: x.similarity_score, reverse=True)

            # Return results based on parameters
            if return_multiple:
                return results[:limit]
            else:
                return results[0] if results else None

        except Exception as e:
            self.logger.error(f"Error in find_best_match: {e}")
            raise FuzzyMatchingError(f"Failed to find best match: {e}")

    def match_material_names(
        self,
        invoice_product_name: str,
        po_items_data: List[Dict[str, str]],
        return_multiple: bool = True,
        limit: int = 3,
    ) -> List[MatchResult]:
        """
        Match invoice product name against PO items.
        
        ✅ IMPORTANT: If multiple PO items have the same short_text,
        returns separate MatchResult for each PO item.
        
        Example:
            PO items:
            - Item A: "Mực xanh lá" (po_item_id=1)
            - Item B: "Mực xanh lá" (po_item_id=2)
            
            Returns:
            - Match 1 for po_item_id=1
            - Match 2 for po_item_id=2
        """
        try:
            if not po_items_data:
                return []
            
            # Extract short_text for matching
            choices = [item.get("short_text", "") for item in po_items_data]
            
            # Perform fuzzy matching (returns unique texts)
            raw_matches = self.find_best_match(
                query=invoice_product_name,
                choices=choices,
                match_type=MatchType.MATERIAL,
                return_multiple=return_multiple,
                limit=limit,
            )
            
            # ✅ FIX: Normalize to list (handle both single result and list)
            if raw_matches is None:
                matches = []
            elif isinstance(raw_matches, list):
                matches = raw_matches
            else:
                # Single MatchResult
                matches = [raw_matches]
        
            if not matches:
                return []
            
            # ✅ NEW APPROACH: For each match, create separate result for EACH PO item with that text
            enriched_matches = []
            
            for match in matches:
                matched_text = match.matched_text
                
                # ✅ Find ALL PO items with this text
                matching_po_items = [
                    (idx, item) 
                    for idx, item in enumerate(po_items_data)
                    if item.get("short_text", "") == matched_text
                ]
                
                # ✅ Create separate MatchResult for each PO item
                for idx, po_item in matching_po_items:
                    additional_info = {
                        "po_item_id": str(po_item.get("po_item_id", "")),
                        "po_material_number": po_item.get("material_number", ""),
                        "po_item_number": po_item.get("item_number", ""),
                        "po_number": po_item.get("po_number", ""),
                        "po_net_price": po_item.get("net_price"),
                        "po_order_quantity": po_item.get("order_quantity"),
                        "po_order_unit": po_item.get("order_unit", ""),
                    }
                    
                    enriched_match = MatchResult(
                        matched_text=match.matched_text,
                        original_text=match.original_text,
                        similarity_score=match.similarity_score,
                        algorithm_used=match.algorithm_used,
                        match_type=match.match_type,
                        normalized_original=match.normalized_original,
                        normalized_matched=match.normalized_matched,
                        confidence_level=match.confidence_level,
                        additional_info=additional_info,
                    )
                    
                    enriched_matches.append(enriched_match)
                    
                    logger.debug(
                        f"Created match for PO item {po_item.get('po_item_id')}: "
                        f"'{matched_text}' (score={match.similarity_score:.1f})"
                    )
            
            # ✅ Apply limit to final results (not just unique texts)
            if limit and limit > 0:
                enriched_matches = enriched_matches[:limit]
            
            logger.debug(
                f"Matched '{invoice_product_name}' -> {len(enriched_matches)} PO items "
                f"({len(matches)} unique texts)"
            )
            
            return enriched_matches

        except Exception as e:
            self.logger.error(f"Error in match_material_names: {e}")
            raise FuzzyMatchingError(f"Failed to match material names: {e}")

    def match_vendor_by_tax_code(
        self, invoice_vendor_tax_code: str, vendor_master_data: List[Dict[str, str]]
    ) -> Optional[MatchResult]:
        """
        Match vendor based on tax code (exact match)

        Args:
            invoice_vendor_tax_code: Tax code from invoice
            vendor_master_data: List of vendor master data

        Returns:
            MatchResult if exact match found, None otherwise
        """
        try:
            # Clean tax code for comparison
            clean_invoice_tax_code = re.sub(
                r"[^\w]", "", invoice_vendor_tax_code.strip()
            ).upper()

            for vendor in vendor_master_data:
                vendor_tax_code = vendor.get("vendor_tax_code", "").strip()
                clean_vendor_tax_code = re.sub(r"[^\w]", "", vendor_tax_code).upper()

                if clean_invoice_tax_code == clean_vendor_tax_code:
                    result = MatchResult(
                        matched_text=vendor_tax_code,
                        original_text=invoice_vendor_tax_code,
                        similarity_score=100.0,
                        algorithm_used=MatchingAlgorithm.RATIO,  # Exact match
                        match_type=MatchType.VENDOR,
                        normalized_original=clean_invoice_tax_code,
                        normalized_matched=clean_vendor_tax_code,
                        confidence_level="HIGH",
                        additional_info={
                            "vendor_code": vendor.get("vendor_code"),
                            "vendor_short_name": vendor.get("vendor_short_name"),
                            "vendor_full_name": vendor.get("vendor_full_name"),
                            "vendor_address": vendor.get("vendor_address"),
                        },
                    )
                    return result

            self.logger.warning(
                f"No vendor found for tax code: {invoice_vendor_tax_code}"
            )
            return None

        except Exception as e:
            self.logger.error(f"Error in match_vendor_by_tax_code: {e}")
            raise FuzzyMatchingError(f"Failed to match vendor by tax code: {e}")

    def match_vendor_by_name(
        self,
        invoice_vendor_name: str,
        vendor_master_data: List[Dict[str, str]],
        return_multiple: bool = False,
        limit: int = 3,
    ) -> Union[MatchResult, List[MatchResult], None]:
        """
        Match vendor by name using fuzzy matching (fallback when tax code doesn't match)

        Args:
            invoice_vendor_name: Vendor name from invoice
            vendor_master_data: List of vendor master data
            return_multiple: Return multiple matches
            limit: Maximum number of matches

        Returns:
            MatchResult or List of MatchResults
        """
        try:
            # Extract vendor names for matching
            vendor_names = []
            vendor_map = {}

            for vendor in vendor_master_data:
                # Try full name first, then short name
                full_name = vendor.get("vendor_full_name", "").strip()
                short_name = vendor.get("vendor_short_name", "").strip()

                if full_name:
                    vendor_names.append(full_name)
                    vendor_map[full_name] = vendor
                elif short_name:
                    vendor_names.append(short_name)
                    vendor_map[short_name] = vendor

            if not vendor_names:
                return [] if return_multiple else None

            # Find matches
            matches = self.find_best_match(
                query=invoice_vendor_name,
                choices=vendor_names,
                match_type=MatchType.VENDOR,
                return_multiple=return_multiple,
                limit=limit,
            )

            if not matches:
                return [] if return_multiple else None

            # Add vendor information to results
            if not isinstance(matches, list):
                matches = [matches]

            for match in matches:
                vendor = vendor_map.get(match.matched_text, {})
                match.additional_info = {
                    "vendor_code": vendor.get("vendor_code"),
                    "vendor_short_name": vendor.get("vendor_short_name"),
                    "vendor_full_name": vendor.get("vendor_full_name"),
                    "vendor_address": vendor.get("vendor_address"),
                    "vendor_tax_code": vendor.get("vendor_tax_code"),
                }

            return matches if return_multiple else matches[0]

        except Exception as e:
            self.logger.error(f"Error in match_vendor_by_name: {e}")
            raise FuzzyMatchingError(f"Failed to match vendor by name: {e}")


# Convenience functions for common use cases


def match_invoice_to_po_materials(
    invoice_product_name: str,
    po_items: List[Dict[str, str]],
    config: Optional[FuzzyMatchConfig] = None,
    limit: int = 3,
) -> List[MatchResult]:
    """
    Convenience function to match invoice product to PO materials

    Args:
        invoice_product_name: Product name from invoice
        po_items: List of PO items data
        config: Custom configuration
        limit: Maximum number of matches

    Returns:
        List of MatchResults
    """
    matcher = FuzzyMatcher(config)
    return matcher.match_material_names(
        invoice_product_name=invoice_product_name,
        po_items_data=po_items,
        return_multiple=True,
        limit=limit,
    )


def match_invoice_to_vendor(
    invoice_vendor_tax_code: str,
    invoice_vendor_name: str,
    vendor_master: List[Dict[str, str]],
    config: Optional[FuzzyMatchConfig] = None,
) -> Optional[MatchResult]:
    """
    Convenience function to match invoice vendor to vendor master

    Args:
        invoice_vendor_tax_code: Vendor tax code from invoice
        invoice_vendor_name: Vendor name from invoice (fallback)
        vendor_master: Vendor master data
        config: Custom configuration

    Returns:
        MatchResult if match found, None otherwise
    """
    matcher = FuzzyMatcher(config)

    # Try tax code first (exact match)
    tax_code_match = matcher.match_vendor_by_tax_code(
        invoice_vendor_tax_code=invoice_vendor_tax_code,
        vendor_master_data=vendor_master,
    )

    if tax_code_match:
        return tax_code_match

    # Fallback to name matching
    name_match = matcher.match_vendor_by_name(
        invoice_vendor_name=invoice_vendor_name,
        vendor_master_data=vendor_master,
        return_multiple=False,
    )
    # đảm bảo kiểu trả về là MatchResult | None
    if isinstance(name_match, list):
        name_match = name_match[0] if name_match else None

    return name_match


def create_material_matching_config() -> FuzzyMatchConfig:
    """Create optimized config for material matching"""
    return FuzzyMatchConfig(
        high_confidence_threshold=85.0,
        medium_confidence_threshold=65.0,
        minimum_threshold=45.0,
        primary_algorithm=MatchingAlgorithm.WEIGHTED,
        remove_stop_words=True,
        material_stop_words=[
            "cái",
            "chiếc",
            "bộ",
            "gói",
            "hộp",
            "thùng",
            "kg",
            "lít",
            "mét",
            "cm",
            "mm",
            "inch",
            "piece",
            "set",
            "box",
            "pack",
            "của",
            "cho",
            "với",
            "và",
            "hoặc",
            "the",
            "of",
            "for",
            "and",
            "or",
        ],
    )


def create_vendor_matching_config() -> FuzzyMatchConfig:
    """Create optimized config for vendor matching"""
    return FuzzyMatchConfig(
        high_confidence_threshold=90.0,
        medium_confidence_threshold=75.0,
        minimum_threshold=60.0,
        primary_algorithm=MatchingAlgorithm.TOKEN_SET,
        remove_stop_words=True,
    )
