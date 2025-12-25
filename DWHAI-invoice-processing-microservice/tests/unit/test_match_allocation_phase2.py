# pytest tests/unit/test_match_allocation_phase2.py -v
"""
Unit tests for Phase 2 - Allocation Logic

Tests the new 1-N allocation logic while ensuring backward compatibility.
"""

import uuid
from decimal import Decimal
from typing import Any, Dict, List

import pytest

from app.core.matching.line_matching.line_match_context import (
    AllocationConfig,
    LineMatchingContext,
    MatchCandidate,
    MatchingStrategy,
    MatchType,
)
from app.core.matching.line_matching.strategies.rule_based_strategy import (
    RuleBasedStrategy,
)
from app.domain.enums import ItemMatchingStatusEnum

# ==================== FIXTURES ====================


@pytest.fixture
def invoice_item() -> Dict[str, Any]:
    """Create sample invoice item"""
    return {
        "invoice_item_id": str(uuid.uuid4()),
        "product_name": "Test Product",
        "quantity": 100,
        "unit_price": 10000,
        "amount_after_vat": 1000000,
    }


@pytest.fixture
def po_candidates_dict() -> List[Dict[str, Any]]:
    """Create sample PO candidates as Dicts (from API)"""
    return [
        {
            "po_item_id": str(uuid.uuid4()),
            "po_number": "PO-001",
            "material_number": "MAT-001",
            "order_quantity": 60,
            "net_price": 10000,
        },
        {
            "po_item_id": str(uuid.uuid4()),
            "po_number": "PO-002",
            "material_number": "MAT-001",
            "order_quantity": 40,
            "net_price": 10000,
        },
        {
            "po_item_id": str(uuid.uuid4()),
            "po_number": "PO-003",
            "material_number": "MAT-001",
            "order_quantity": 30,
            "net_price": 10000,
        },
    ]


@pytest.fixture
def match_candidates() -> List[MatchCandidate]:
    """Create sample match candidates"""
    from app.core.matching.line_matching.line_match_context import MatchStatus

    invoice_item_id = uuid.uuid4()

    return [
        MatchCandidate(
            invoice_item_id=invoice_item_id,
            po_item_id=uuid.uuid4(),
            match_score=0.95,
            match_status=MatchStatus.EXCELLENT,  # ✅ Set for is_acceptable
            po_available_quantity=Decimal("60"),
        ),
        MatchCandidate(
            invoice_item_id=invoice_item_id,
            po_item_id=uuid.uuid4(),
            match_score=0.90,
            match_status=MatchStatus.EXCELLENT,
            po_available_quantity=Decimal("40"),
        ),
        MatchCandidate(
            invoice_item_id=invoice_item_id,
            po_item_id=uuid.uuid4(),
            match_score=0.85,
            match_status=MatchStatus.GOOD,
            po_available_quantity=Decimal("30"),
        ),
    ]


@pytest.fixture
def context_allocation_disabled() -> LineMatchingContext:
    """Context with allocation disabled (backward compatible mode)"""
    return LineMatchingContext(
        matching_type=MatchType.TWO_WAY,
        strategy=MatchingStrategy.RULE_BASED,
        rule_id=uuid.uuid4(),
        allocation_config=AllocationConfig(enabled=False),  # ⚠️ DISABLED
    )


@pytest.fixture
def context_allocation_enabled() -> LineMatchingContext:
    """Context with allocation enabled (1-N mode)"""
    return LineMatchingContext(
        matching_type=MatchType.TWO_WAY,
        strategy=MatchingStrategy.RULE_BASED,
        rule_id=uuid.uuid4(),
        allocation_config=AllocationConfig(
            enabled=True,
            max_links_per_line=10,
            priority_strategies=["best_score"],
            min_match_score=0.65,
            min_allocation_percentage=80.0,
        ),
        po_availability={},  # Will be populated per test
    )


# ==================== HELPER FUNCTIONS ====================


def create_test_candidate(
    invoice_item_id: uuid.UUID,
    match_score: float,
    available_qty: Decimal,
) -> MatchCandidate:
    """Helper to create test candidate with proper match_status"""
    from app.core.matching.line_matching.line_match_context import (
        determine_match_status_from_score,
    )

    return MatchCandidate(
        invoice_item_id=invoice_item_id,
        po_item_id=uuid.uuid4(),
        match_score=match_score,
        match_status=determine_match_status_from_score(match_score),  # ✅ Auto-set
        po_available_quantity=available_qty,
    )


# ==================== BACKWARD COMPATIBILITY TESTS ====================


class TestBackwardCompatibility:
    """Test that allocation disabled mode works exactly like before"""

    def test_allocation_disabled_returns_single_match(
        self,
        invoice_item,
        context_allocation_disabled,
    ):
        """When disabled, should return single best match (1-1)"""
        from app.core.matching.line_matching.line_match_context import MatchStatus

        strategy = RuleBasedStrategy()

        # Create candidates with match_status set for is_acceptable
        match_candidates = [
            MatchCandidate(
                invoice_item_id=uuid.UUID(invoice_item["invoice_item_id"]),
                po_item_id=uuid.uuid4(),
                match_score=0.95,
                match_status=MatchStatus.EXCELLENT,  # ✅ is_acceptable = True
                allocated_quantity=Decimal("60"),
                po_available_quantity=Decimal("60"),
            ),
            MatchCandidate(
                invoice_item_id=uuid.UUID(invoice_item["invoice_item_id"]),
                po_item_id=uuid.uuid4(),
                match_score=0.90,
                match_status=MatchStatus.EXCELLENT,
                allocated_quantity=Decimal("40"),
                po_available_quantity=Decimal("40"),
            ),
            MatchCandidate(
                invoice_item_id=uuid.UUID(invoice_item["invoice_item_id"]),
                po_item_id=uuid.uuid4(),
                match_score=0.85,
                match_status=MatchStatus.GOOD,
                allocated_quantity=Decimal("30"),
                po_available_quantity=Decimal("30"),
            ),
        ]

        allocated, summary = strategy._allocate_matches(
            candidates=match_candidates,
            invoice_item=invoice_item,
            context=context_allocation_disabled,
        )

        print(allocated[0])
        # Should have exactly 1 match
        assert len(allocated) == 1
        assert allocated[0].match_score == 0.95  # Best score
        assert allocated[0].is_allocated is True
        assert allocated[0].allocation_rank == 1

        # Summary should show 100% allocation
        # allocation_status now returns ItemMatchingStatusEnum.value (after fix)
        assert summary["allocation_status"] == ItemMatchingStatusEnum.MATCHED.value
        assert summary["allocation_percentage"] == 100.0
        assert summary["num_po_links"] == 1

    def test_allocation_disabled_with_no_acceptable_candidates(
        self,
        invoice_item,
        context_allocation_disabled,
    ):
        """When disabled and no acceptable candidates, return empty"""
        strategy = RuleBasedStrategy()

        # Create candidates below threshold (score < 0.65)
        poor_candidates = [
            create_test_candidate(
                invoice_item_id=uuid.UUID(invoice_item["invoice_item_id"]),
                match_score=0.50,  # Below 0.65 threshold
                available_qty=Decimal("100"),
            )
        ]

        allocated, summary = strategy._allocate_matches(
            candidates=poor_candidates,
            invoice_item=invoice_item,
            context=context_allocation_disabled,
        )

        # Should have no matches
        assert len(allocated) == 0
        assert (
            summary["allocation_status"] == ItemMatchingStatusEnum.NO_CANDIDATES.value
        )
        assert summary["allocation_percentage"] == 0.0


# ==================== 1-N ALLOCATION TESTS ====================


class TestMultiPOAllocation:
    """Test 1-N PO allocation logic"""

    def test_full_allocation_single_po(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test full allocation with single PO (100%)"""
        strategy = RuleBasedStrategy()

        invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])

        # Single PO with exact quantity
        candidates = [
            create_test_candidate(
                invoice_item_id=invoice_item_id,
                match_score=0.95,
                available_qty=Decimal("100"),  # Exact match
            )
        ]

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Verify allocation
        assert len(allocated) == 1
        assert allocated[0].po_allocated_quantity == Decimal("100")
        assert summary["allocation_status"] == ItemMatchingStatusEnum.MATCHED.value
        assert summary["allocation_percentage"] == 100.0
        assert summary["remaining_quantity"] == Decimal("0")

    def test_full_allocation_multiple_pos(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test full allocation across multiple POs (100%)"""
        strategy = RuleBasedStrategy()

        invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])

        # Create candidates with helper
        match_candidates = [
            create_test_candidate(invoice_item_id, 0.95, Decimal("60")),
            create_test_candidate(invoice_item_id, 0.90, Decimal("40")),
            create_test_candidate(invoice_item_id, 0.85, Decimal("30")),
        ]

        # Populate PO availability in context
        for candidate in match_candidates:
            context_allocation_enabled.po_availability[str(candidate.po_item_id)] = (
                candidate.po_available_quantity
            )

        allocated, summary = strategy._allocate_matches(
            candidates=match_candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should allocate first 2 POs (60 + 40 = 100)
        assert len(allocated) == 2
        assert allocated[0].po_allocated_quantity == Decimal("60")
        assert allocated[1].po_allocated_quantity == Decimal("40")
        assert summary["total_allocated_quantity"] == Decimal("100")
        assert summary["allocation_status"] == ItemMatchingStatusEnum.MATCHED.value
        assert summary["allocation_percentage"] == 100.0

    def test_partial_allocation(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test partial allocation (80-99%)"""
        strategy = RuleBasedStrategy()

        invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])

        # Create candidates with insufficient total quantity
        candidates = [
            create_test_candidate(invoice_item_id, 0.95, Decimal("60")),
            create_test_candidate(
                invoice_item_id, 0.90, Decimal("25")
            ),  # Total: 85 < 100
        ]

        # Populate availability
        for candidate in candidates:
            context_allocation_enabled.po_availability[str(candidate.po_item_id)] = (
                candidate.po_available_quantity
            )

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should allocate both POs (partial)
        assert len(allocated) == 2
        assert summary["total_allocated_quantity"] == Decimal("85")
        assert summary["remaining_quantity"] == Decimal("15")
        assert summary["allocation_percentage"] == 85.0
        assert (
            summary["allocation_status"] == ItemMatchingStatusEnum.REVIEW_REQUIRED.value
        )

    def test_insufficient_allocation(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test insufficient allocation (< 80%)"""
        strategy = RuleBasedStrategy()

        invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])

        # Only 50% available
        candidates = [
            create_test_candidate(invoice_item_id, 0.95, Decimal("50")),
        ]

        context_allocation_enabled.po_availability[str(candidates[0].po_item_id)] = (
            Decimal("50")
        )

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should allocate but mark as unmatched (< 80%)
        assert len(allocated) == 1
        assert summary["allocation_percentage"] == 50.0
        assert summary["allocation_status"] == ItemMatchingStatusEnum.UNMATCHED.value


# ==================== PRIORITY STRATEGY TESTS ====================


class TestPriorityStrategies:
    """Test different priority sorting strategies"""

    def test_best_score_priority(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test allocation prioritizes best score first"""
        strategy = RuleBasedStrategy()

        invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])

        # Create candidates with different scores
        candidates = [
            create_test_candidate(invoice_item_id, 0.85, Decimal("100")),  # Lower score
            create_test_candidate(
                invoice_item_id, 0.95, Decimal("100")
            ),  # Highest score
            create_test_candidate(
                invoice_item_id, 0.90, Decimal("100")
            ),  # Medium score
        ]

        # Set priority strategy
        context_allocation_enabled.allocation_config.priority_strategies = [
            "best_score"
        ]

        # Populate availability
        for candidate in candidates:
            context_allocation_enabled.po_availability[str(candidate.po_item_id)] = (
                candidate.po_available_quantity
            )

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should allocate highest score first (0.95)
        assert len(allocated) == 1  # Only need 1 for 100%
        assert allocated[0].match_score == 0.95
        assert allocated[0].allocation_rank == 1

    def test_largest_quantity_priority(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test allocation prioritizes largest quantity first"""
        strategy = RuleBasedStrategy()

        invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])

        candidates = [
            create_test_candidate(invoice_item_id, 0.90, Decimal("30")),  # Smallest
            create_test_candidate(invoice_item_id, 0.90, Decimal("100")),  # Largest
            create_test_candidate(invoice_item_id, 0.90, Decimal("50")),  # Medium
        ]

        # Set priority strategy
        context_allocation_enabled.allocation_config.priority_strategies = [
            "largest_quantity"
        ]

        # Populate availability
        for candidate in candidates:
            context_allocation_enabled.po_availability[str(candidate.po_item_id)] = (
                candidate.po_available_quantity
            )

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should allocate largest first (100)
        assert len(allocated) == 1
        assert allocated[0].po_available_quantity == Decimal("100")


# ==================== ALLOCATION CONSTRAINTS TESTS ====================


class TestAllocationConstraints:
    """Test allocation constraints and limits"""

    def test_max_links_per_line(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test max_links_per_line constraint"""
        strategy = RuleBasedStrategy()

        # Create 10 candidates
        candidates = [
            MatchCandidate(
                invoice_item_id=uuid.uuid4(),
                po_item_id=uuid.uuid4(),
                match_score=0.90,
                po_available_quantity=Decimal("15"),  # Each has 15
            )
            for _ in range(10)
        ]

        # Set max links to 5
        context_allocation_enabled.allocation_config.max_links_per_line = 5

        # Populate availability
        for candidate in candidates:
            context_allocation_enabled.po_availability[str(candidate.po_item_id)] = (
                candidate.po_available_quantity
            )

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should allocate max 5 links (5 x 15 = 75)
        assert len(allocated) == 5
        assert summary["total_allocated_quantity"] == Decimal("75")
        assert summary["allocation_percentage"] == 75.0

    def test_skip_oversized_po(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test skipping PO with quantity > remaining (partial consumption disabled)"""
        strategy = RuleBasedStrategy()

        candidates = [
            MatchCandidate(
                invoice_item_id=uuid.uuid4(),
                po_item_id=uuid.uuid4(),
                match_score=0.95,
                po_available_quantity=Decimal("60"),
            ),
            MatchCandidate(
                invoice_item_id=uuid.uuid4(),
                po_item_id=uuid.uuid4(),
                match_score=0.90,
                po_available_quantity=Decimal("50"),  # > remaining 40, should skip
            ),
            MatchCandidate(
                invoice_item_id=uuid.uuid4(),
                po_item_id=uuid.uuid4(),
                match_score=0.88,
                po_available_quantity=Decimal("30"),  # Should use this
            ),
        ]

        # Ensure partial consumption is disabled
        context_allocation_enabled.allocation_config.allow_partial_po_consumption = (
            False
        )

        # Populate availability
        for candidate in candidates:
            context_allocation_enabled.po_availability[str(candidate.po_item_id)] = (
                candidate.po_available_quantity
            )

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should allocate PO1 (60) and PO3 (30), skip PO2 (50)
        assert len(allocated) == 2
        assert allocated[0].po_available_quantity == Decimal("60")
        assert allocated[1].po_available_quantity == Decimal("30")
        assert summary["total_allocated_quantity"] == Decimal("90")

        # Check skipped candidate reason
        skipped = [c for c in candidates if not c.is_allocated]
        assert len(skipped) == 1
        assert "exceeds remaining" in skipped[0].allocation_reason

    def test_min_match_score_filter(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test candidates below min_match_score are filtered"""
        strategy = RuleBasedStrategy()

        candidates = [
            MatchCandidate(
                invoice_item_id=uuid.uuid4(),
                po_item_id=uuid.uuid4(),
                match_score=0.95,  # Above threshold
                po_available_quantity=Decimal("50"),
            ),
            MatchCandidate(
                invoice_item_id=uuid.uuid4(),
                po_item_id=uuid.uuid4(),
                match_score=0.60,  # Below threshold (0.65)
                po_available_quantity=Decimal("100"),
            ),
        ]

        # Set min score threshold
        context_allocation_enabled.allocation_config.min_match_score = 0.65

        # Populate availability
        for candidate in candidates:
            context_allocation_enabled.po_availability[str(candidate.po_item_id)] = (
                candidate.po_available_quantity
            )

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should only allocate high-score candidate
        assert len(allocated) == 1
        assert allocated[0].match_score == 0.95


# ==================== EDGE CASES ====================


class TestEdgeCases:
    """Test edge cases and error handling"""

    def test_zero_quantity_invoice(
        self,
        match_candidates,
        context_allocation_enabled,
    ):
        """Test handling of zero quantity invoice"""
        strategy = RuleBasedStrategy()

        invoice_item = {
            "invoice_item_id": str(uuid.uuid4()),
            "product_name": "Test",
            "quantity": 0,  # Zero quantity
            "amount_after_vat": 0,
        }

        allocated, summary = strategy._allocate_matches(
            candidates=match_candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should handle gracefully
        assert summary["total_required_quantity"] == Decimal("0")
        # Either no allocation or 100% (division by zero handled)

    def test_no_available_quantity_in_pos(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test when all POs have zero availability"""
        strategy = RuleBasedStrategy()

        candidates = [
            MatchCandidate(
                invoice_item_id=uuid.uuid4(),
                po_item_id=uuid.uuid4(),
                match_score=0.95,
                po_available_quantity=Decimal("0"),  # No availability
            ),
            MatchCandidate(
                invoice_item_id=uuid.uuid4(),
                po_item_id=uuid.uuid4(),
                match_score=0.90,
                po_available_quantity=Decimal("0"),  # No availability
            ),
        ]

        # Populate availability
        for candidate in candidates:
            context_allocation_enabled.po_availability[str(candidate.po_item_id)] = (
                Decimal("0")
            )

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should have no allocation
        assert len(allocated) == 0
        assert summary["allocation_percentage"] == 0.0
        assert (
            summary["allocation_status"] == ItemMatchingStatusEnum.NO_CANDIDATES.value
        )

    def test_empty_candidates_list(
        self,
        invoice_item,
        context_allocation_enabled,
    ):
        """Test handling of empty candidates list"""
        strategy = RuleBasedStrategy()

        allocated, summary = strategy._allocate_matches(
            candidates=[],
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should return empty allocation
        assert len(allocated) == 0
        assert (
            summary["allocation_status"] == ItemMatchingStatusEnum.NO_CANDIDATES.value
        )


# ==================== INTEGRATION TESTS ====================


class TestAllocationIntegration:
    """Integration tests combining multiple features"""

    def test_realistic_split_delivery_scenario(
        self,
        context_allocation_enabled,
    ):
        """
        Realistic scenario: Split delivery
        Invoice: 1000 units
        PO1: 600 units (best score)
        PO2: 300 units (good score)
        PO3: 100 units (acceptable score)
        """
        strategy = RuleBasedStrategy()

        invoice_item = {
            "invoice_item_id": str(uuid.uuid4()),
            "product_name": "Bulk Material",
            "quantity": 1000,
            "unit_price": 5000,
            "amount_after_vat": 5000000,
        }

        invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])

        candidates = [
            create_test_candidate(invoice_item_id, 0.95, Decimal("600")),
            create_test_candidate(invoice_item_id, 0.90, Decimal("300")),
            create_test_candidate(invoice_item_id, 0.85, Decimal("100")),
        ]

        # Populate availability
        for candidate in candidates:
            context_allocation_enabled.po_availability[str(candidate.po_item_id)] = (
                candidate.po_available_quantity
            )

        allocated, summary = strategy._allocate_matches(
            candidates=candidates,
            invoice_item=invoice_item,
            context=context_allocation_enabled,
        )

        # Should allocate all 3 POs (600 + 300 + 100 = 1000)
        assert len(allocated) == 3
        assert summary["total_allocated_quantity"] == Decimal("1000")
        assert summary["allocation_status"] == ItemMatchingStatusEnum.MATCHED.value
        assert summary["allocation_percentage"] == 100.0

        # Verify allocation order (by score)
        assert allocated[0].match_score == 0.95
        assert allocated[1].match_score == 0.90
        assert allocated[2].match_score == 0.85

        # Verify allocation amounts (proportional)
        total_amt = Decimal("5000000")
        assert allocated[0].allocated_amount == total_amt * Decimal("0.6")  # 60%
        assert allocated[1].allocated_amount == total_amt * Decimal("0.3")  # 30%
        assert allocated[2].allocated_amount == total_amt * Decimal("0.1")  # 10%
