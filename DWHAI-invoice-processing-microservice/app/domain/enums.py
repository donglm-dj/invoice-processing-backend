# app/domain/enums.py

from __future__ import annotations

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
    NO_CANDIDATES_FOUND = "no_candidates_found"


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
    NO_CANDIDATES = "no_candidates"
    FAILED = "failed"
    PROCESSING_ERROR = "processing_error"


class HeaderMatchingStatusEnum(str, Enum):
    """Calculated header-level matching status"""

    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    FULLY_MATCHED = "fully_matched"
    PARTIALLY_MATCHED = "partially_matched"
    UNMATCHED = "unmatched"
    NO_CANDIDATES_FOUND = "no_candidates_found"
    FAILED = "failed"


# ==================== NEW ENUMS FOR 1-N ALLOCATION ====================


class AllocationStatusEnum(str, Enum):
    """
    Allocation status for invoice line items.

    More granular than ItemMatchingStatusEnum for allocation scenarios.
    Maps to ItemMatchingStatusEnum:
    - FULLY_ALLOCATED → MATCHED
    - PARTIALLY_ALLOCATED → REVIEW_REQUIRED
    - NOT_ALLOCATED → UNMATCHED
    - NO_CANDIDATES → NO_CANDIDATES
    """

    FULLY_ALLOCATED = "fully_allocated"  # 100% quantity allocated
    PARTIALLY_ALLOCATED = "partially_allocated"  # 80-99% allocated
    NOT_ALLOCATED = "not_allocated"  # 0-79% allocated
    NO_CANDIDATES = "no_candidates"  # No PO candidates found


class AllocationPriorityStrategy(str, Enum):
    """
    Priority strategies for PO allocation ordering.
    Applied in sequence: primary, secondary, tertiary...
    """

    BEST_SCORE = "best_score"  # Highest match score first
    EARLIEST_DATE = "earliest_date"  # Earliest PO date first (FIFO)
    LATEST_DATE = "latest_date"  # Latest PO date first (LIFO)
    LARGEST_QUANTITY = "largest_quantity"  # Largest available qty first
    SMALLEST_QUANTITY = "smallest_quantity"  # Smallest qty first (exact fit)


class AllocationReasonEnum(str, Enum):
    """Reasons why a PO candidate was/wasn't allocated"""

    # Success reasons
    ALLOCATED_SUCCESS = "allocated_successfully"

    # Skip reasons
    MAX_LINKS_REACHED = "max_links_reached"
    PO_QTY_EXCEEDS_REMAINING = "po_qty_exceeds_remaining"
    PO_FULLY_ALLOCATED = "po_fully_allocated"
    SCORE_BELOW_THRESHOLD = "score_below_threshold"
    PARTIAL_CONSUMPTION_NOT_ALLOWED = "partial_consumption_not_allowed"

    # Error reasons
    ALLOCATION_ERROR = "allocation_error"
    INSUFFICIENT_DATA = "insufficient_data"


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


class JobType(str, Enum):
    """Enum cho các loại job có thể schedule"""

    AUTO_MATCHING = "auto_matching"
    RETRY_FAILED = "retry_failed"
    CLEANUP = "cleanup"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def list_values(cls) -> list[str]:
        """Lấy danh sách tất cả job types"""
        return [item.value for item in cls]


class JobFrequencyEnum(str, Enum):
    """Job schedule frequencies"""

    ONCE = "once"
    HOURLY = "hourly"
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    CUSTOM_CRON = "custom_cron"


class JobStatus(str, Enum):
    """Enum cho trạng thái execution của job"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRY = "retry"
    CANCELLED = "cancelled"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def is_terminal_state(cls, status: JobStatus | str) -> bool:
        """Kiểm tra xem trạng thái có phải là terminal"""
        status_value = status.value if isinstance(status, cls) else status
        terminal_states = {cls.COMPLETED.value, cls.FAILED.value, cls.CANCELLED.value}
        return status_value in terminal_states

    @classmethod
    def is_active_state(cls, status: JobStatus | str) -> bool:
        """Kiểm tra xem job đang chạy/pending"""
        status_value = status.value if isinstance(status, cls) else status
        active_states = {cls.PENDING.value, cls.RUNNING.value, cls.RETRY.value}
        return status_value in active_states

    @classmethod
    def list_values(cls) -> list[str]:
        """Lấy danh sách tất cả job statuses"""
        return [item.value for item in cls]


class JobPriority(int, Enum):
    """Enum cho mức độ ưu tiên của job"""

    LOW = 1
    NORMAL = 5
    HIGH = 8
    CRITICAL = 10

    def __int__(self) -> int:
        return self.value

    @classmethod
    def list_values(cls) -> list[int]:
        """Lấy danh sách tất cả priority levels"""
        return [item.value for item in cls]


class JobQueue(str, Enum):
    """Enum cho các queue trong Celery"""

    DEFAULT = "default"
    MATCHING = "matching"
    HIGH_PRIORITY = "high_priority"
    MAINTENANCE = "maintenance"
    LOW_PRIORITY = "low_priority"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def list_values(cls) -> list[str]:
        """Lấy danh sách tất cả queues"""
        return [item.value for item in cls]

    @classmethod
    def get_queue_for_job_type(cls, job_type: JobType | str) -> JobQueue:
        """Lấy queue phù hợp cho một job type"""
        job_type_value = job_type.value if isinstance(job_type, JobType) else job_type

        queue_mapping = {
            JobType.AUTO_MATCHING.value: cls.MATCHING,
            JobType.RETRY_FAILED.value: cls.MATCHING,
            JobType.CLEANUP.value: cls.MAINTENANCE,
        }

        return queue_mapping.get(job_type_value, cls.DEFAULT)


class RetryStrategy(str, Enum):
    """Enum cho retry strategy"""

    NO_RETRY = "no_retry"
    EXPONENTIAL_BACKOFF = "exponential_backoff"
    LINEAR_BACKOFF = "linear_backoff"
    FIXED_DELAY = "fixed_delay"

    def __str__(self) -> str:
        return self.value


class JobTriggerType(str, Enum):
    """Enum cho cách trigger job"""

    SCHEDULED = "scheduled"
    MANUAL = "manual"
    EVENT_BASED = "event_based"
    API = "api"

    def __str__(self) -> str:
        return self.value


class JobResultCode(str, Enum):
    """Enum cho result code của job"""

    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success"
    TIMEOUT = "timeout"
    VALIDATION_ERROR = "validation_error"
    PROCESSING_ERROR = "processing_error"
    EXTERNAL_ERROR = "external_error"
    CANCELLED = "cancelled"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def is_success(cls, code: JobResultCode | str) -> bool:
        """Kiểm tra xem result code có phải success"""
        code_value = code.value if isinstance(code, cls) else code
        success_codes = {cls.SUCCESS.value, cls.PARTIAL_SUCCESS.value}
        return code_value in success_codes


def get_job_type_description(job_type: JobType | str) -> str:
    """Lấy mô tả của job type"""
    descriptions = {
        JobType.AUTO_MATCHING.value: "Tự động match hóa đơn với PO",
        JobType.RETRY_FAILED.value: "Retry các session match failed",
        JobType.CLEANUP.value: "Xóa/archive dữ liệu cũ",
    }

    job_type_value = job_type.value if isinstance(job_type, JobType) else job_type
    return descriptions.get(job_type_value, "Unknown job type")


class GRMovementType(str, Enum):
    """SAP Goods Receipt Movement Types"""

    # Receipts (Positive)
    GR_FOR_PO = "101"
    GR_INTO_BLOCKED_STOCK = "103"
    GR_VENDOR_CONSIGNMENT = "105"
    GR_FREE_GOODS = "108"
    REVERSAL_RETURN_DELIVERY = "123"

    # Reversals (Negative)
    REVERSAL_GR = "102"
    REVERSAL_BLOCKED = "104"
    REVERSAL_CONSIGNMENT = "106"
    REVERSAL_FREE_GOODS = "109"
    RETURN_DELIVERY = "122"

    @classmethod
    def is_reversal(cls, movement_type: str) -> bool:
        """Check if movement type is reversal (negative)"""
        REVERSAL_TYPES = {
            cls.REVERSAL_GR.value,
            cls.REVERSAL_BLOCKED.value,
            cls.REVERSAL_CONSIGNMENT.value,
            cls.REVERSAL_FREE_GOODS.value,
            cls.RETURN_DELIVERY.value,
        }
        return movement_type in REVERSAL_TYPES

    @classmethod
    def is_receipt(cls, movement_type: str) -> bool:
        """Check if movement type is receipt (positive)"""
        RECEIPT_TYPES = {
            cls.GR_FOR_PO.value,
            cls.GR_INTO_BLOCKED_STOCK.value,
            cls.GR_VENDOR_CONSIGNMENT.value,
            cls.GR_FREE_GOODS.value,
            cls.REVERSAL_RETURN_DELIVERY.value,
        }
        return movement_type in RECEIPT_TYPES
