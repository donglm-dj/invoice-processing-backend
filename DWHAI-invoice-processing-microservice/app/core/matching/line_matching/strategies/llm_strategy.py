"""
LLM Matching Strategy - AI-powered invoice line matching (PLACEHOLDER)

Future implementation will use LLM to:
- Understand semantic similarity between invoice and PO items
- Handle fuzzy material descriptions
- Detect implicit relationships
- Provide human-like reasoning

CURRENT STATUS: Placeholder that falls back to rule-based matching.
"""

from typing import Any, Dict, List, Optional

from app.core.matching.line_matching.line_match_context import (
    LineMatchingContext,
    LineMatchingResult,
    MatchingStrategy,
)
from app.core.matching.line_matching.strategies.base import BaseMatchingStrategy
from app.core.matching.line_matching.strategies.rule_based_strategy import (
    create_rule_based_strategy,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class LLMStrategy(BaseMatchingStrategy):
    """
    LLM-based matching strategy (PLACEHOLDER).

    Future capabilities:
    - Semantic understanding of item descriptions
    - Context-aware matching
    - Natural language reasoning
    - Advanced fuzzy matching

    Current behavior:
    - Falls back to rule-based strategy
    - Logs that LLM is not yet implemented
    - Returns same results as rule-based
    """

    def __init__(self):
        """Initialize LLM strategy"""
        super().__init__(strategy_name="llm")

        # Fallback to rule-based for now
        self.fallback_strategy = create_rule_based_strategy()

        # Configuration for future LLM integration
        self.llm_config = {
            "model": "gpt-4",  # Placeholder
            "temperature": 0.1,
            "max_tokens": 1000,
            "enabled": False,  # Not implemented yet
        }

        logger.warning(
            "LLMStrategy initialized in PLACEHOLDER mode - "
            "falling back to rule-based matching"
        )

    async def match_invoice_item(
        self,
        invoice_item: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
        gr_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> LineMatchingResult:
        """
        Match invoice item using LLM (PLACEHOLDER).

        Currently falls back to rule-based matching.

        Args:
            invoice_item: Invoice line item (Dict from API)
            po_candidates: List of PO candidates (Dict from API)
            gr_candidates: List of GR candidates (Dicts from API)
            context: Matching context with configuration

        Returns:
            LineMatchingResult from fallback strategy
        """
        logger.debug(
            f"LLM matching requested for invoice item "
            f"{invoice_item.get('invoice_item_id')} - using fallback"
        )

        # TODO: Implement LLM matching logic here
        # For now, delegate to rule-based strategy
        result = await self.fallback_strategy.match_invoice_item(
            invoice_item=invoice_item,
            po_candidates=po_candidates,
            gr_candidates=gr_candidates,
            context=context,
        )

        # Override strategy to indicate LLM was requested
        # (even though we used fallback)
        result.strategy_used = MatchingStrategy.LLM

        return result

    async def calculate_match_score(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> float:
        """
        Calculate match score using LLM (PLACEHOLDER).

        Currently falls back to rule-based scoring.

        Args:
            invoice_item: Invoice line item
            po_item: PO candidate (Dict from API)
            gr_item: Optional GR item (for 3-way matching)
            context: Matching context

        Returns:
            Match score between 0.0 and 1.0
        """
        # TODO: Implement LLM scoring here
        return await self.fallback_strategy.calculate_match_score(
            invoice_item=invoice_item,
            po_item=po_item,
            gr_item=gr_item,
            context=context,
        )

    # ==================== FUTURE LLM METHODS ====================

    async def _call_llm_for_matching(
        self,
        invoice_item: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> Dict[str, Any]:
        """
        Call LLM API for matching (NOT IMPLEMENTED).

        Future implementation will:
        1. Format prompt with invoice and PO data
        2. Call LLM API
        3. Parse LLM response
        4. Return structured matching result

        Returns:
            Dict with LLM matching results
        """
        raise NotImplementedError("LLM matching not yet implemented")

    def _format_llm_prompt(
        self,
        invoice_item: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
    ) -> str:
        """
        Format prompt for LLM (NOT IMPLEMENTED).

        Future prompt structure:
        ```
        You are an expert in invoice-PO matching.

        Invoice Item:
        - Material: {invoice_item.product_name}
        - Quantity: {invoice_item.quantity}
        - Price: {invoice_item.unit_price}

        PO Candidates:
        1. Material: {po1.material}, Qty: {po1.qty}, Price: {po1.price}
        2. Material: {po2.material}, Qty: {po2.qty}, Price: {po2.price}

        Task: Rank these PO items by match quality and explain reasoning.
        ```

        Returns:
            Formatted prompt string
        """
        raise NotImplementedError("LLM prompt formatting not yet implemented")

    def _parse_llm_response(self, llm_response: str) -> Dict[str, Any]:
        """
        Parse LLM response (NOT IMPLEMENTED).

        Expected response format:
        ```json
        {
            "best_match": "PO-001-10",
            "confidence": 0.95,
            "reasoning": "Material descriptions match semantically...",
            "rankings": [
                {"po_item_id": "...", "score": 0.95, "reason": "..."},
                {"po_item_id": "...", "score": 0.75, "reason": "..."}
            ]
        }
        ```

        Returns:
            Parsed matching results
        """
        raise NotImplementedError("LLM response parsing not yet implemented")

    def is_llm_enabled(self) -> bool:
        """Check if LLM is enabled and available"""
        return self.llm_config.get("enabled", False)

    def get_llm_config(self) -> Dict[str, Any]:
        """Get LLM configuration"""
        return self.llm_config.copy()

    def update_llm_config(self, config: Dict[str, Any]):
        """Update LLM configuration"""
        self.llm_config.update(config)
        logger.info(f"LLM config updated: {config}")


# Factory function
def create_llm_strategy() -> LLMStrategy:
    """Create an LLM matching strategy instance"""
    return LLMStrategy()


# ==================== FUTURE INTEGRATION NOTES ====================
"""
When implementing LLM integration:

1. **API Integration**
   - Add OpenAI/Anthropic client
   - Handle rate limits and retries
   - Implement caching for repeated queries

2. **Prompt Engineering**
   - Few-shot examples for better accuracy
   - Structured output format (JSON)
   - Clear scoring criteria

3. **Response Validation**
   - Validate JSON structure
   - Fallback to rule-based if LLM fails
   - Log LLM responses for analysis

4. **Cost Optimization**
   - Batch similar queries
   - Use cheaper models for simple cases
   - Cache frequent material matches

5. **Performance**
   - Async/parallel LLM calls
   - Timeout handling
   - Fallback on timeout

Example Usage:
```python
strategy = create_llm_strategy()

# Enable LLM (when implemented)
strategy.update_llm_config({
    "enabled": True,
    "model": "gpt-4",
    "temperature": 0.1
})

# Use like any strategy
result = await strategy.match_invoice_item(
    invoice_item=item,
    po_candidates=candidates,
    gr_candidates=[],
    context=context
)
```

Integration checklist:
- [ ] Add LLM client (OpenAI/Anthropic)
- [ ] Implement prompt templates
- [ ] Add response parsing
- [ ] Error handling and fallback
- [ ] Cost tracking
- [ ] Performance optimization
- [ ] A/B testing vs rule-based
- [ ] Monitoring and logging
"""
