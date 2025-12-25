# tests/test_phase3_context_creation.py

from decimal import Decimal

import pytest

from app.core.matching.line_matching.line_match_context import (
    build_po_availability_cache,
    parse_allocation_config,
)


class TestPhase3ContextCreation:
    """Test Phase 3: Context creation with allocation support"""

    def test_build_po_availability_cache_simple(self):
        """Test building PO availability cache with simple data"""
        # Arrange
        po_headers = {
            "po-001": {
                "po_id": "po-001",
                "po_number": "PO-001",
                "items": [
                    {
                        "po_item_id": "item-001",
                        "order_quantity": 100,
                        "material_number": "MAT-001",
                    },
                    {
                        "po_item_id": "item-002",
                        "order_quantity": 50,
                        "material_number": "MAT-002",
                    },
                ],
            },
            "po-002": {
                "po_id": "po-002",
                "po_number": "PO-002",
                "items": [
                    {
                        "po_item_id": "item-003",
                        "order_quantity": 200,
                        "material_number": "MAT-003",
                    },
                ],
            },
        }

        # Act
        po_availability = build_po_availability_cache(po_headers)

        # Assert
        assert len(po_availability) == 3
        assert po_availability["item-001"] == Decimal("100")
        assert po_availability["item-002"] == Decimal("50")
        assert po_availability["item-003"] == Decimal("200")

    def test_build_po_availability_cache_empty(self):
        """Test with empty PO headers"""
        po_availability = build_po_availability_cache({})
        assert len(po_availability) == 0

    def test_build_po_availability_cache_invalid_quantity(self):
        """Test handling invalid order_quantity"""
        po_headers = {
            "po-001": {
                "po_id": "po-001",
                "items": [
                    {"po_item_id": "item-001", "order_quantity": "invalid"},
                    {"po_item_id": "item-002", "order_quantity": None},
                    {"po_item_id": "item-003", "order_quantity": 100},
                ],
            },
        }

        po_availability = build_po_availability_cache(po_headers)

        assert po_availability["item-001"] == Decimal("0")
        assert po_availability["item-002"] == Decimal("0")
        assert po_availability["item-003"] == Decimal("100")

    def test_parse_allocation_config_defaults(self):
        """Test parsing allocation config with defaults"""
        # Arrange
        config_dict = {}

        # Act
        allocation_config = parse_allocation_config(config_dict)

        # Assert
        assert allocation_config.enabled == False  # Safe default
        assert allocation_config.max_links_per_line == 10
        assert allocation_config.priority_strategies == ["best_score"]
        assert allocation_config.min_match_score == 0.65
        assert allocation_config.min_allocation_percentage == 80.0

    def test_parse_allocation_config_full(self):
        """Test parsing full allocation config"""
        # Arrange
        config_dict = {
            "enabled": True,
            "max_links_per_line": 5,
            "priority_strategies": ["best_score", "earliest_date"],
            "min_match_score": 0.70,
            "min_allocation_percentage": 85.0,
            "require_full_allocation": True,
            "allow_partial_po_consumption": True,
        }

        # Act
        allocation_config = parse_allocation_config(config_dict)

        # Assert
        assert allocation_config.enabled == True
        assert allocation_config.max_links_per_line == 5
        assert "best_score" in allocation_config.priority_strategies
        assert "earliest_date" in allocation_config.priority_strategies
        assert allocation_config.min_match_score == 0.70
        assert allocation_config.min_allocation_percentage == 85.0

    def test_parse_allocation_config_invalid_values(self):
        """Test handling invalid config values"""
        # Arrange
        config_dict = {
            "max_links_per_line": 100,  # Too high
            "priority_strategies": ["invalid_strategy", "best_score"],
            "min_match_score": 2.0,  # Invalid range
            "min_allocation_percentage": 150.0,  # Invalid range
        }

        # Act
        allocation_config = parse_allocation_config(config_dict)

        # Assert - should use safe defaults
        assert allocation_config.max_links_per_line == 10
        assert allocation_config.priority_strategies == ["best_score"]
        assert allocation_config.min_match_score == 0.65
        assert allocation_config.min_allocation_percentage == 80.0


class TestEngineContextBuilding:
    """Test engine's context building with allocation"""

    @pytest.mark.asyncio
    async def test_build_po_headers_dict_from_context(
        self, matching_engine, mock_context
    ):
        """Test building po_headers from batch context"""
        # Arrange
        po_candidates = []  # Not needed when context available
        po_items = []  # Not needed when context available

        # Mock context to return PO data
        mock_context.get_all_po_headers.return_value = [
            {
                "po_id": "po-001",
                "po_number": "PO-001",
                "vendor_code": "V001",
            }
        ]
        mock_context.get_po_items_for_po.return_value = [
            {"po_item_id": "item-001", "order_quantity": 100}
        ]

        # Act
        po_headers = matching_engine._build_po_headers_dict(
            po_candidates, po_items, mock_context
        )

        # Assert
        assert len(po_headers) == 1
        assert "po-001" in po_headers
        assert len(po_headers["po-001"]["items"]) == 1

    @pytest.mark.asyncio
    async def test_build_po_headers_dict_from_candidates(self, matching_engine):
        """Test building po_headers from candidates (no context)"""
        # Arrange
        po_candidates = [
            {
                "po_id": "po-001",
                "po_number": "PO-001",
                "vendor_code": "V001",
            }
        ]
        po_items = [
            {
                "po_id": "po-001",
                "po_item_id": "item-001",
                "order_quantity": 100,
            }
        ]

        # Act
        po_headers = matching_engine._build_po_headers_dict(
            po_candidates, po_items, context=None
        )

        # Assert
        assert len(po_headers) == 1
        assert "po-001" in po_headers
        assert len(po_headers["po-001"]["items"]) == 1
        assert po_headers["po-001"]["items"][0]["po_item_id"] == "item-001"


@pytest.fixture
def matching_engine(db_session, erp_client):
    """Create matching engine for testing"""
    from app.core.matching.candidate.candidate_finder import CandidateFinder
    from app.core.matching.candidate.candidate_ranker import CandidateRanker
    from app.core.matching.engine import create_matching_engine
    from app.core.matching.line_matching.line_matcher import LineMatcher

    candidate_finder = CandidateFinder(erp_client, filters=[])
    candidate_ranker = CandidateRanker(scorer=None)
    line_matcher = LineMatcher()

    return create_matching_engine(
        erp_client=erp_client,
        candidate_finder=candidate_finder,
        candidate_ranker=candidate_ranker,
        line_matcher=line_matcher,
        db_session=db_session,
    )


@pytest.fixture
def mock_context():
    """Create mock MatchingProcessContext"""
    from unittest.mock import MagicMock

    return MagicMock()
