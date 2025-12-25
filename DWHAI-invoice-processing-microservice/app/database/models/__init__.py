"""
Models Package

Centralized imports for all SQLAlchemy models
"""

# Import base first
from app.database.models.base import Base
from app.database.models.model_job_executions import ModelJobExecution
from app.database.models.model_job_schedules import ModelJobSchedule

# Import matching tables
from app.database.models.model_match_audit_log import ModelMatchAuditLog
from app.database.models.model_match_candidate import ModelMatchCandidate
from app.database.models.model_match_config import ModelMatchConfig
from app.database.models.model_match_gr_link import ModelMatchGRLink
from app.database.models.model_match_material_map import ModelMatchMaterialMap
from app.database.models.model_match_po_link import ModelMatchPOLink
from app.database.models.model_match_result import ModelMatchResult
from app.database.models.model_match_results_history import (
    ModelMatchResultsHistory,
)
from app.database.models.model_match_rule import ModelMatchRule
from app.database.models.model_match_session import ModelMatchSession
from app.database.models.model_match_tolerance import ModelMatchTolerance
from app.database.models.model_match_vendor_map import ModelMatchVendorMap

# Make all models available at package level
__all__ = [
    # Base
    "Base",
    # Matching
    "ModelMatchRule",
    "ModelMatchTolerance",
    "ModelMatchConfig",
    "ModelMatchMaterialMap",
    "ModelMatchVendorMap",
    "ModelMatchSession",
    "ModelMatchCandidate",
    "ModelMatchResult",
    "ModelMatchPOLink",
    "ModelMatchGRLink",
    "ModelMatchAuditLog",
    "ModelMatchResultsHistory",
    "ModelJobSchedule",
    "ModelJobExecution",
]
