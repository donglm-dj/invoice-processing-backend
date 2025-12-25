"""
Repositories Package

Export all repository classes for easy importing
"""

from app.database.repositories.repository_match_audit_log import (
    MatchAuditLogRepository,
)
from app.database.repositories.repository_match_candidate import (
    MatchCandidateRepository,
)
from app.database.repositories.repository_match_config import MatchConfigRepository
from app.database.repositories.repository_match_gr_link import MatchGRLinkRepository
from app.database.repositories.repository_match_material_map import (
    MatchMaterialMapRepository,
)
from app.database.repositories.repository_match_po_link import MatchPOLinkRepository
from app.database.repositories.repository_match_result import MatchResultRepository
from app.database.repositories.repository_match_rule import MatchRuleRepository
from app.database.repositories.repository_match_session import MatchSessionRepository
from app.database.repositories.repository_match_tolerance import (
    MatchToleranceRepository,
)
from app.database.repositories.repository_match_vendor_map import (
    MatchVendorMapRepository,
)

__all__ = [
    "MatchRuleRepository",
    "MatchToleranceRepository",
    "MatchSessionRepository",
    "MatchCandidateRepository",
    "MatchResultRepository",
    "MatchPOLinkRepository",
    "MatchGRLinkRepository",
    "MatchMaterialMapRepository",
    "MatchVendorMapRepository",
    "MatchAuditLogRepository",
    "MatchConfigRepository",
]