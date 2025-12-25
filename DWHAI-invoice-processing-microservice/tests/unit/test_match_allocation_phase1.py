# pytest tests/unit/test_match_allocation_phase1.py -v --tb=short
import uuid
from decimal import Decimal

from app.core.matching.line_matching.line_match_context import (
    AllocationConfig,
    AllocationStatusEnum,
    ItemMatchingStatusEnum,
    LineMatchingContext,
    LineMatchingResult,
    MatchCandidate,
    MatchingStrategy,
    MatchType,
    create_allocation_summary,
    determine_line_matching_status,
    map_allocation_status_to_matching_status,
)
from app.domain.enums import (
    AllocationReasonEnum,
)


class TestAllocationConfig:
    """Test AllocationConfig data structure"""

    def test_default_values(self):
        """Test default configuration values"""
        config = AllocationConfig()

        assert config.enabled is False  # ⚠️ Must be False by default
        assert config.max_links_per_line == 10
        assert config.priority_strategies == ["best_score", "earliest_date"]
        assert config.min_match_score == 0.65
        assert config.min_allocation_percentage == 80.0
        assert config.require_full_allocation is False
        assert config.allow_partial_po_consumption is False
        assert config.skip_fully_allocated_pos is True

    def test_custom_values(self):
        """Test custom configuration"""
        config = AllocationConfig(
            enabled=True,
            max_links_per_line=5,
            priority_strategies=["best_score"],
            min_allocation_percentage=90.0,
        )

        assert config.enabled is True
        assert config.max_links_per_line == 5
        assert config.priority_strategies == ["best_score"]
        assert config.min_allocation_percentage == 90.0

    def test_validate_success(self):
        """Test validation with valid config"""
        config = AllocationConfig(
            enabled=True,
            max_links_per_line=10,
            priority_strategies=["best_score", "earliest_date"],
        )

        errors = config.validate()
        assert len(errors) == 0

    def test_validate_invalid_max_links(self):
        """Test validation with invalid max_links"""
        config = AllocationConfig(max_links_per_line=0)

        errors = config.validate()
        assert len(errors) > 0
        assert any("max_links_per_line" in e for e in errors)

    def test_validate_invalid_strategy(self):
        """Test validation with invalid priority strategy"""
        config = AllocationConfig(priority_strategies=["invalid_strategy"])

        errors = config.validate()
        assert len(errors) > 0
        assert any("Invalid strategy" in e for e in errors)

    def test_validate_partial_consumption_not_allowed(self):
        """Test validation rejects partial PO consumption"""
        config = AllocationConfig(
            allow_partial_po_consumption=True  # Not supported yet
        )

        errors = config.validate()
        assert len(errors) > 0
        assert any("partial_po_consumption" in e.lower() for e in errors)

    def test_to_dict(self):
        """Test conversion to dictionary"""
        config = AllocationConfig(
            enabled=True,
            max_links_per_line=5,
        )

        data = config.to_dict()

        assert isinstance(data, dict)
        assert data["enabled"] is True
        assert data["max_links_per_line"] == 5
        assert "priority_strategies" in data

    def test_from_dict(self):
        """Test creation from dictionary"""
        data = {
            "enabled": True,
            "max_links_per_line": 15,
            "priority_strategies": ["largest_quantity", "best_score"],
            "min_allocation_percentage": 85.0,
        }

        config = AllocationConfig.from_dict(data)

        assert config.enabled is True
        assert config.max_links_per_line == 15
        assert config.priority_strategies == ["largest_quantity", "best_score"]
        assert config.min_allocation_percentage == 85.0


class TestMatchCandidate:
    """Test MatchCandidate with new allocation fields"""

    def test_default_allocation_fields(self):
        """Test default values for new allocation fields"""
        candidate = MatchCandidate(
            invoice_item_id=uuid.uuid4(),
            po_item_id=uuid.uuid4(),
            match_score=0.95,
        )

        # New fields should have defaults
        assert candidate.allocation_rank == 0
        assert candidate.is_allocated is False
        assert candidate.allocation_reason == ""
        assert candidate.po_available_quantity is None
        assert candidate.po_allocated_quantity is None

    def test_allocation_fields(self):
        """Test setting allocation fields"""
        candidate = MatchCandidate(
            invoice_item_id=uuid.uuid4(),
            po_item_id=uuid.uuid4(),
            match_score=0.95,
            allocation_rank=1,
            is_allocated=True,
            allocation_reason=AllocationReasonEnum.ALLOCATED_SUCCESS.value,
            po_available_quantity=Decimal("100"),
            po_allocated_quantity=Decimal("60"),
        )

        assert candidate.allocation_rank == 1
        assert candidate.is_allocated is True
        assert candidate.allocation_reason == "allocated_successfully"
        assert candidate.po_available_quantity == Decimal("100")
        assert candidate.po_allocated_quantity == Decimal("60")

    def test_to_dict(self):
        """Test conversion to dictionary"""
        candidate = MatchCandidate(
            invoice_item_id=uuid.uuid4(),
            po_item_id=uuid.uuid4(),
            match_score=0.95,
            allocation_rank=1,
            is_allocated=True,
            po_allocated_quantity=Decimal("50"),
        )

        data = candidate.to_dict()

        assert isinstance(data, dict)
        assert "allocation_rank" in data
        assert "is_allocated" in data
        assert "po_allocated_quantity" in data
        assert data["allocation_rank"] == 1
        assert data["is_allocated"] is True


class TestLineMatchingContext:
    """Test LineMatchingContext with new fields"""

    def test_default_allocation_config(self):
        """Test default allocation config in context"""
        context = LineMatchingContext(
            matching_type=MatchType.TWO_WAY,
            strategy=MatchingStrategy.RULE_BASED,
            rule_id=uuid.uuid4(),
        )

        # Should have default allocation config
        assert isinstance(context.allocation_config, AllocationConfig)
        assert context.allocation_config.enabled is False  # Default disabled

    def test_custom_allocation_config(self):
        """Test custom allocation config"""
        config = AllocationConfig(
            enabled=True,
            max_links_per_line=5,
        )

        context = LineMatchingContext(
            matching_type=MatchType.TWO_WAY,
            strategy=MatchingStrategy.RULE_BASED,
            rule_id=uuid.uuid4(),
            allocation_config=config,
        )

        assert context.allocation_config.enabled is True
        assert context.allocation_config.max_links_per_line == 5

    def test_po_availability_cache(self):
        """Test PO availability cache"""
        po_availability = {
            "po_item_1": Decimal("100"),
            "po_item_2": Decimal("50"),
        }

        context = LineMatchingContext(
            matching_type=MatchType.TWO_WAY,
            strategy=MatchingStrategy.RULE_BASED,
            rule_id=uuid.uuid4(),
            po_availability=po_availability,
        )

        assert len(context.po_availability) == 2
        assert context.get_po_availability("po_item_1") == Decimal("100")
        assert context.get_po_availability("po_item_2") == Decimal("50")
        assert context.get_po_availability("not_exist") == Decimal("0")

    def test_validate_success(self):
        """Test validation with valid context"""
        context = LineMatchingContext(
            matching_type=MatchType.TWO_WAY,
            strategy=MatchingStrategy.RULE_BASED,
            rule_id=uuid.uuid4(),
        )

        errors = context.validate()
        assert len(errors) == 0

    def test_validate_propagates_allocation_errors(self):
        """Test that allocation config errors are included"""
        config = AllocationConfig(
            max_links_per_line=0,  # Invalid
        )

        context = LineMatchingContext(
            matching_type=MatchType.TWO_WAY,
            strategy=MatchingStrategy.RULE_BASED,
            rule_id=uuid.uuid4(),
            allocation_config=config,
        )

        errors = context.validate()
        assert len(errors) > 0
        assert any("max_links" in e.lower() for e in errors)


class TestLineMatchingResult:
    """Test LineMatchingResult with new allocation fields"""

    def test_default_allocated_matches(self):
        """Test default allocated matches list"""
        result = LineMatchingResult(
            invoice_item_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
        )

        # Should have empty list by default
        assert isinstance(result.allocated_matches, list)
        assert len(result.allocated_matches) == 0

    def test_multiple_allocated_matches(self):
        """Test with multiple allocated matches"""
        match1 = MatchCandidate(
            invoice_item_id=uuid.uuid4(),
            po_item_id=uuid.uuid4(),
            match_score=0.95,
            is_allocated=True,
            po_allocated_quantity=Decimal("60"),
        )
        match2 = MatchCandidate(
            invoice_item_id=uuid.uuid4(),
            po_item_id=uuid.uuid4(),
            match_score=0.90,
            is_allocated=True,
            po_allocated_quantity=Decimal("40"),
        )

        result = LineMatchingResult(
            invoice_item_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            allocated_matches=[match1, match2],
            best_match=match1,
        )

        assert len(result.allocated_matches) == 2
        assert result.num_po_links == 2
        assert result.has_match is True

    def test_allocation_summary(self):
        """Test allocation summary field"""
        summary = {
            "total_allocated_quantity": Decimal("90"),
            "allocation_percentage": 90.0,
            "num_po_links": 2,
        }

        result = LineMatchingResult(
            invoice_item_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            allocation_summary=summary,
        )

        assert result.allocation_summary["allocation_percentage"] == 90.0
        assert result.allocation_summary["num_po_links"] == 2

    def test_to_dict(self):
        """Test conversion to dictionary"""
        result = LineMatchingResult(
            invoice_item_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            allocated_matches=[],
            allocation_summary={"num_po_links": 0},
        )

        data = result.to_dict()

        assert isinstance(data, dict)
        assert "allocated_matches" in data
        assert "allocation_summary" in data
        assert isinstance(data["allocated_matches"], list)


class TestBatchMatchingResult:
    """Test BatchMatchingResult with new properties"""

    def test_partially_matched_lines_count(self):
        """Test counting partially matched lines"""
        line1 = LineMatchingResult(
            invoice_item_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            matching_status=ItemMatchingStatusEnum.MATCHED.value,
            allocated_matches=[
                MatchCandidate(
                    invoice_item_id=uuid.uuid4(),
                    match_score=0.95,
                )
            ],
        )
        line2 = LineMatchingResult(
            invoice_item_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            matching_status=ItemMatchingStatusEnum.REVIEW_REQUIRED.value,
            allocated_matches=[
                MatchCandidate(
                    invoice_item_id=uuid.uuid4(),
                    match_score=0.85,
                )
            ],
        )
        line3 = LineMatchingResult(
            invoice_item_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            matching_status=ItemMatchingStatusEnum.UNMATCHED.value,
        )

        from app.core.matching.line_matching.line_match_context import (
            BatchMatchingResult,
        )

        batch = BatchMatchingResult(
            invoice_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            line_results=[line1, line2, line3],
            processing_time_seconds=1.0,
        )

        assert batch.total_lines == 3
        assert batch.matched_lines == 1
        assert batch.partially_matched_lines == 1
        assert batch.unmatched_lines == 1

    def test_total_po_links(self):
        """Test total PO links calculation"""
        line1 = LineMatchingResult(
            invoice_item_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            allocated_matches=[
                MatchCandidate(invoice_item_id=uuid.uuid4(), match_score=0.95),
                MatchCandidate(invoice_item_id=uuid.uuid4(), match_score=0.90),
            ],
        )
        line2 = LineMatchingResult(
            invoice_item_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            allocated_matches=[
                MatchCandidate(invoice_item_id=uuid.uuid4(), match_score=0.88),
            ],
        )

        from app.core.matching.line_matching.line_match_context import (
            BatchMatchingResult,
        )

        batch = BatchMatchingResult(
            invoice_id=uuid.uuid4(),
            matching_type=MatchType.TWO_WAY,
            strategy_used=MatchingStrategy.RULE_BASED,
            line_results=[line1, line2],
            processing_time_seconds=1.0,
        )

        assert batch.total_po_links == 3  # 2 + 1
        assert batch.avg_links_per_line == 1.5  # 3 / 2


class TestHelperFunctions:
    """Test helper functions"""

    def test_determine_line_matching_status_fully_allocated(self):
        """Test status for fully allocated (100%)"""
        config = AllocationConfig()
        status = determine_line_matching_status(
            allocated_qty=Decimal("100"),
            required_qty=Decimal("100"),
            config=config,
        )

        assert status == ItemMatchingStatusEnum.MATCHED.value

    def test_determine_line_matching_status_partially_allocated(self):
        """Test status for partially allocated (80-99%)"""
        config = AllocationConfig(min_allocation_percentage=80.0)
        status = determine_line_matching_status(
            allocated_qty=Decimal("90"),
            required_qty=Decimal("100"),
            config=config,
        )

        assert status == ItemMatchingStatusEnum.REVIEW_REQUIRED.value

    def test_determine_line_matching_status_not_allocated(self):
        """Test status for insufficient allocation (<80%)"""
        config = AllocationConfig(min_allocation_percentage=80.0)
        status = determine_line_matching_status(
            allocated_qty=Decimal("50"),
            required_qty=Decimal("100"),
            config=config,
        )

        assert status == ItemMatchingStatusEnum.UNMATCHED.value

    def test_determine_line_matching_status_no_allocation(self):
        """Test status for no allocation (0%)"""
        config = AllocationConfig()
        status = determine_line_matching_status(
            allocated_qty=Decimal("0"),
            required_qty=Decimal("100"),
            config=config,
        )

        assert status == ItemMatchingStatusEnum.NO_CANDIDATES.value

    def test_map_allocation_status(self):
        """Test mapping allocation status to matching status"""
        assert (
            map_allocation_status_to_matching_status(
                AllocationStatusEnum.FULLY_ALLOCATED
            )
            == ItemMatchingStatusEnum.MATCHED
        )
        assert (
            map_allocation_status_to_matching_status(
                AllocationStatusEnum.PARTIALLY_ALLOCATED
            )
            == ItemMatchingStatusEnum.REVIEW_REQUIRED
        )
        assert (
            map_allocation_status_to_matching_status(AllocationStatusEnum.NOT_ALLOCATED)
            == ItemMatchingStatusEnum.UNMATCHED
        )
        assert (
            map_allocation_status_to_matching_status(AllocationStatusEnum.NO_CANDIDATES)
            == ItemMatchingStatusEnum.NO_CANDIDATES
        )

    def test_create_allocation_summary(self):
        """Test creating allocation summary"""
        invoice_item = {
            "invoice_item_id": str(uuid.uuid4()),
            "quantity": 100,
            "amount_after_vat": 1000000,
        }

        match1 = MatchCandidate(
            invoice_item_id=uuid.uuid4(),
            po_item_id=uuid.uuid4(),
            match_score=0.95,
            is_allocated=True,
            po_allocated_quantity=Decimal("60"),
            allocated_amount=Decimal("600000"),
        )
        match2 = MatchCandidate(
            invoice_item_id=uuid.uuid4(),
            po_item_id=uuid.uuid4(),
            match_score=0.90,
            is_allocated=True,
            po_allocated_quantity=Decimal("30"),
            allocated_amount=Decimal("300000"),
        )

        skipped = MatchCandidate(
            invoice_item_id=uuid.uuid4(),
            po_item_id=uuid.uuid4(),
            match_score=0.85,
            is_allocated=False,
            allocation_reason=AllocationReasonEnum.PO_QTY_EXCEEDS_REMAINING.value,
        )

        config = AllocationConfig(priority_strategies=["best_score", "earliest_date"])

        summary = create_allocation_summary(
            allocated_matches=[match1, match2],
            invoice_item=invoice_item,
            config=config,
            all_candidates=[match1, match2, skipped],
        )

        assert summary["total_required_quantity"] == Decimal("100")
        assert summary["total_allocated_quantity"] == Decimal("90")
        assert summary["remaining_quantity"] == Decimal("10")
        assert summary["allocation_percentage"] == 90.0
        assert summary["num_po_links"] == 2
        assert summary["is_fully_allocated"] is False
        assert summary["skipped_candidates"] == 1
        assert (
            AllocationReasonEnum.PO_QTY_EXCEEDS_REMAINING.value
            in summary["skipped_reasons"]
        )
