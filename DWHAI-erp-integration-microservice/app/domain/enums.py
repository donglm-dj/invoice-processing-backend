from enum import Enum


class ActiveStatus(str, Enum):
    """Active status enum for consistent values"""

    ACTIVE = "Y"
    INACTIVE = "N"


class SourceSystem(str, Enum):
    """Source system enum for data tracking"""

    MANUAL = "manual"
    SAP = "sap"
    ORACLE = "oracle"
    API = "api"
    BATCH = "batch"


class JobType(str, Enum):
    PIPELINE = "pipeline"
    SENDMAIL = "sendmail"


class JobExecutionType(str, Enum):
    MANUAL = "manual"
    SCHEDULED = "scheduled"


class IngestionPipelineName(str, Enum):
    PURCHASE_ORDER = "ingestion_purchase_order"
    GOODS_RECEIPT = "ingestion_goods_receipt"
    MATERIAL = "ingestion_material"
    VENDOR = "ingestion_vendor"


class TransformPipelineName(str, Enum):
    PURCHASE_ORDER = "transform_purchase_order"
    GOODS_RECEIPT = "transform_goods_receipt"
    MATERIAL = "transform_material"
    VENDOR = "transform_vendor"


class PostingPipelineName(str, Enum):
    INVOICE = "posting_invoice"


class MatchingTypeEnum(str, Enum):
    TWO_WAY = "2way"
    THREE_WAY = "3way"


class ToleranceTypeEnum(str, Enum):
    PERCENTAGE = "percentage"
    ABSOLUTE = "absolute"
    EXACT = "exact"


class SessionStatusEnum(str, Enum):
    INITIATED = "initiated"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ApprovalTypeEnum(str, Enum):
    """Enum for approval type values"""

    AUTO = "auto"
    MANUAL = "manual"
    HYBRID = "hybrid"


class ApprovalStatusEnum(str, Enum):
    """Header-level approval status only"""

    PENDING = "pending"
    APPROVED = "approved"
    REVIEW_REQUIRED = "review_required"
    REJECTED = "rejected"


class ItemMatchingStatusEnum(str, Enum):
    """Item-level matching status"""

    PENDING = "pending"
    MATCHED = "matched"
    UNMATCHED = "unmatched"
    REVIEW_REQUIRED = "review_required"
    REJECTED = "rejected"
    PARTIAL_MATCH = "partial_match"


class HeaderMatchingStatusEnum(str, Enum):
    """Calculated header-level matching status"""

    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    FULLY_MATCHED = "fully_matched"
    PARTIALLY_MATCHED = "partially_matched"
    UNMATCHED = "unmatched"


class MatchTypeEnum(str, Enum):
    AUTO = "auto"
    MANUAL = "manual"
    SUGGESTED = "suggested"


class ReviewPriorityEnum(str, Enum):
    """Enum for review priority values"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"
    CRITICAL = "critical"


class PostingStatusEnum(str, Enum):
    """SAP posting status"""

    NOT_POSTED = "not_posted"
    POSTED = "posted"
    FAILED = "failed"
    PENDING = "pending"
