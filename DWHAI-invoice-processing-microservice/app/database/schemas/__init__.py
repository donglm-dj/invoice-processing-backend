"""
Schemas Package

Export all schema classes for easy importing
"""

# Match Tolerance
# Match Audit and Config
from app.database.schemas.schema_match_audit_log import (
    MatchAuditLog,
    MatchAuditLogBase,
    MatchAuditLogCreate,
)

# Match Candidate
from app.database.schemas.schema_match_candidate import (
    MatchCandidate,
    MatchCandidateBase,
    MatchCandidateCreate,
    MatchCandidateUpdate,
)
from app.database.schemas.schema_match_config import (
    MatchConfig,
    MatchConfigBase,
    MatchConfigCreate,
    MatchConfigUpdate,
)

# Match GR Link
from app.database.schemas.schema_match_gr_link import (
    MatchGRLink,
    MatchGRLinkBase,
    MatchGRLinkCreate,
    MatchGRLinkUpdate,
    MatchGRLinkWithDetails,
)

# Match Mappings
from app.database.schemas.schema_match_material_map import (
    MatchMaterialMap,
    MatchMaterialMapBase,
    MatchMaterialMapCreate,
    MatchMaterialMapUpdate,
)

# Match PO Link
from app.database.schemas.schema_match_po_link import (
    MatchPOLink,
    MatchPOLinkBase,
    MatchPOLinkCreate,
    MatchPOLinkUpdate,
    MatchPOLinkWithDetails,
)

# Match Requests/Responses
from app.database.schemas.schema_match_requests import (
    MatchingRequest,
    MatchingResponse,
    MatchingSummaryResponse,
    SessionSummary,
)

# Match Result
from app.database.schemas.schema_match_result import (
    MatchResult,
    MatchResultBase,
    MatchResultCreate,
    MatchResultUpdate,
)

# Match Rule
from app.database.schemas.schema_match_rule import (
    MatchRule,
    MatchRuleBase,
    MatchRuleCreate,
    MatchRuleUpdate,
)

# Match Session
from app.database.schemas.schema_match_session import (
    MatchSession,
    MatchSessionBase,
    MatchSessionCreate,
    MatchSessionUpdate,
)
from app.database.schemas.schema_match_tolerance import (
    MatchTolerance,
    MatchToleranceBase,
    MatchToleranceCreate,
    MatchToleranceUpdate,
    MatchToleranceForRuleCreate,
)
from app.database.schemas.schema_match_vendor_map import (
    MatchVendorMap,
    MatchVendorMapBase,
    MatchVendorMapCreate,
    MatchVendorMapUpdate,
)

__all__ = [
    # Tolerance
    "MatchTolerance",
    "MatchToleranceBase",
    "MatchToleranceCreate",
    "MatchToleranceUpdate",
    "MatchToleranceForRuleCreate"
    # Rule
    "MatchRule",
    "MatchRuleBase",
    "MatchRuleCreate",
    "MatchRuleUpdate",
    # Session
    "MatchSession",
    "MatchSessionBase",
    "MatchSessionCreate",
    "MatchSessionUpdate",
    # Candidate
    "MatchCandidate",
    "MatchCandidateBase",
    "MatchCandidateCreate",
    "MatchCandidateUpdate",
    # Result
    "MatchResult",
    "MatchResultBase",
    "MatchResultCreate",
    "MatchResultUpdate",
    # PO Link
    "MatchPOLink",
    "MatchPOLinkBase",
    "MatchPOLinkCreate",
    "MatchPOLinkUpdate",
    "MatchPOLinkWithDetails",
    # GR Link
    "MatchGRLink",
    "MatchGRLinkBase",
    "MatchGRLinkCreate",
    "MatchGRLinkUpdate",
    "MatchGRLinkWithDetails",
    # Mappings
    "MatchMaterialMap",
    "MatchMaterialMapBase",
    "MatchMaterialMapCreate",
    "MatchMaterialMapUpdate",
    "MatchVendorMap",
    "MatchVendorMapBase",
    "MatchVendorMapCreate",
    "MatchVendorMapUpdate",
    # Audit and Config
    "MatchAuditLog",
    "MatchAuditLogBase",
    "MatchAuditLogCreate",
    "MatchConfig",
    "MatchConfigBase",
    "MatchConfigCreate",
    "MatchConfigUpdate",
    # Requests/Responses
    "MatchingRequest",
    "MatchingResponse",
    "MatchingSummaryResponse",
    "SessionSummary",
]