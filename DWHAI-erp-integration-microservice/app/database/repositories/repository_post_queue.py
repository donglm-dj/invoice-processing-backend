"""
Posting Repository Module - Refactored

Repository pattern implementation for posting queue and SAP integration operations

"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import desc, func, or_, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.database.models.main.service_post_queue import (
    ModelPostQueue,
    ModelPostQueueAttempt,
    ModelPostQueueItem,
)
from app.schemas.main.schema_post_queue import (
    PostQueueAttemptCreate,
    PostQueueAttemptUpdate,
    PostQueueCreate,
)
from app.utils.exceptions import DataAccessError, NotFoundError


class PostingRepository:
    """Repository for posting queue operations"""

    def __init__(self, db: Session):
        self.db = db

    # PostQueue CRUD operations
    def create_post_queue(self, post_queue_data, user_id: str) -> ModelPostQueue:
        """Create a new post queue entry"""
        try:
            if hasattr(post_queue_data, "dict"):
                queue_dict = post_queue_data.dict()
            else:
                queue_dict = post_queue_data

            queue_dict["created_by"] = user_id

            db_post_queue = ModelPostQueue(**queue_dict)
            self.db.add(db_post_queue)
            self.db.flush()
            self.db.refresh(db_post_queue)
            return db_post_queue
        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to create post queue: {str(e)}")
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(f"Database error creating post queue: {str(e)}")

    def get_post_queue_by_id(self, queue_id: UUID) -> Optional[ModelPostQueue]:
        """Get post queue by ID"""
        try:
            return (
                self.db.query(ModelPostQueue)
                .options(joinedload(ModelPostQueue.items))
                .filter(
                    ModelPostQueue.queue_id == queue_id,
                    ModelPostQueue.is_active.is_(True),
                )
                .first()
            )
        except SQLAlchemyError as e:
            raise DataAccessError(f"Database error getting post queue: {str(e)}")

    async def get_queue_by_id(self, queue_id: str) -> Optional[ModelPostQueue]:
        """Async version of get_post_queue_by_id for queue service compatibility"""
        try:
            queue_uuid = UUID(queue_id)
            return self.get_post_queue_by_id(queue_uuid)
        except (ValueError, TypeError):
            raise DataAccessError(f"Invalid queue ID format: {queue_id}")
        except Exception as e:
            raise DataAccessError(f"Error getting queue: {str(e)}")

    def get_post_queue_by_invoice_id(self, invoice_id: UUID) -> List[ModelPostQueue]:
        """Get post queues by invoice ID"""
        try:
            return (
                self.db.query(ModelPostQueue)
                .options(joinedload(ModelPostQueue.items))
                .filter(
                    ModelPostQueue.invoice_id == invoice_id,
                    ModelPostQueue.is_active.is_(True),
                )
                .order_by(desc(ModelPostQueue.created_at))
                .all()
            )
        except SQLAlchemyError as e:
            raise DataAccessError(
                f"Database error getting post queues by invoice: {str(e)}"
            )

    def get_post_queue_by_session_id(self, session_id: UUID) -> List[ModelPostQueue]:
        """Get post queues by session ID"""
        try:
            return (
                self.db.query(ModelPostQueue)
                .options(joinedload(ModelPostQueue.items))
                .filter(
                    ModelPostQueue.session_id == session_id,
                    ModelPostQueue.is_active.is_(True),
                )
                .order_by(desc(ModelPostQueue.created_at))
                .all()
            )
        except SQLAlchemyError as e:
            raise DataAccessError(
                f"Database error getting post queues by session: {str(e)}"
            )

    def get_post_queues_by_status(
        self, status: str, limit: int = 100, priority_order: bool = True
    ) -> List[ModelPostQueue]:
        """Get post queues by status with optional priority ordering"""
        try:
            query = (
                self.db.query(ModelPostQueue)
                .options(joinedload(ModelPostQueue.items))
                .filter(
                    ModelPostQueue.posting_status == status,
                    ModelPostQueue.is_active.is_(True),
                )
            )

            if priority_order:
                query = query.order_by(
                    ModelPostQueue.posting_priority, ModelPostQueue.queued_at
                )
            else:
                query = query.order_by(ModelPostQueue.queued_at)

            return query.limit(limit).all()
        except SQLAlchemyError as e:
            raise DataAccessError(
                f"Database error getting post queues by status: {str(e)}"
            )

    def get_ready_to_retry_queues(self) -> List[ModelPostQueue]:
        """Get post queues ready for retry"""
        try:
            current_time = datetime.now(timezone.utc)
            return (
                self.db.query(ModelPostQueue)
                .options(joinedload(ModelPostQueue.items))
                .filter(
                    ModelPostQueue.posting_status == "retry",
                    ModelPostQueue.is_active.is_(True),
                    or_(
                        ModelPostQueue.next_retry_at.is_(None),
                        ModelPostQueue.next_retry_at <= current_time,
                    ),
                    ModelPostQueue.retry_count < ModelPostQueue.max_retry,
                )
                .order_by(ModelPostQueue.posting_priority, ModelPostQueue.next_retry_at)
                .all()
            )
        except SQLAlchemyError as e:
            raise DataAccessError(f"Database error getting retry queues: {str(e)}")

    def update_post_queue(self, queue_id: UUID, update_data) -> ModelPostQueue:
        """Update post queue"""
        try:
            db_post_queue = self.get_post_queue_by_id(queue_id)
            if not db_post_queue:
                raise NotFoundError(f"Post queue not found: {queue_id}")

            if hasattr(update_data, "dict"):
                update_dict = update_data.dict(exclude_unset=True)
            else:
                update_dict = update_data
            update_dict["updated_at"] = datetime.now(timezone.utc)

            for field, value in update_dict.items():
                setattr(db_post_queue, field, value)

            self.db.flush()
            self.db.refresh(db_post_queue)
            return db_post_queue
        except NotFoundError:
            raise
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(f"Database error updating post queue: {str(e)}")

    async def update_queue(
        self, queue_id: str, update_data: Dict[str, Any]
    ) -> ModelPostQueue:
        """Async version of update_post_queue for queue service compatibility"""
        try:
            queue_uuid = UUID(queue_id)
            db_post_queue = self.get_post_queue_by_id(queue_uuid)
            if not db_post_queue:
                raise NotFoundError(f"Post queue not found: {queue_id}")

            update_data["updated_at"] = datetime.now(timezone.utc)

            for field, value in update_data.items():
                if hasattr(db_post_queue, field):
                    setattr(db_post_queue, field, value)

            self.db.flush()
            self.db.refresh(db_post_queue)
            return db_post_queue
        except (ValueError, TypeError):
            raise DataAccessError(f"Invalid queue ID format: {queue_id}")
        except NotFoundError:
            raise
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(f"Database error updating post queue: {str(e)}")

    def update_posting_status(
        self,
        queue_id: UUID,
        status: str,
        sap_response: Optional[str] = None,
        sap_error_code: Optional[str] = None,
        sap_document_number: Optional[str] = None,
        updated_by: str = "system",
    ) -> ModelPostQueue:
        """Update posting status with SAP response"""
        try:
            db_post_queue = self.get_post_queue_by_id(queue_id)
            if not db_post_queue:
                raise NotFoundError(f"Post queue not found: {queue_id}")

            db_post_queue.__setattr__("posting_status", status)
            db_post_queue.__setattr__("updated_by", updated_by)
            db_post_queue.__setattr__("updated_at", datetime.now(timezone.utc))

            if sap_response:
                setattr(db_post_queue, "sap_response_message", sap_response)
            if sap_error_code:
                setattr(db_post_queue, "sap_error_code", sap_error_code)
            if sap_document_number:
                setattr(db_post_queue, "sap_document_number", sap_document_number)

            # Update timing fields based on status
            if status == "processing":
                setattr(
                    db_post_queue, "processing_started_at", datetime.now(timezone.utc)
                )
            elif status in ["posted", "failed", "cancelled"]:
                db_post_queue.completed_at = func.current_timestamp()  # type: ignore
            elif status == "retry":
                db_post_queue.retry_count = (db_post_queue.retry_count or 0) + 1
                # Set next retry time (exponential backoff)
                retry_delay = min(
                    300 * (2 ** (db_post_queue.retry_count or 1)), 3600
                )  # Max 1 hour
                db_post_queue.next_retry_at = datetime.now(timezone.utc) + timedelta(
                    seconds=retry_delay
                )

            self.db.flush()
            self.db.refresh(db_post_queue)
            return db_post_queue
        except NotFoundError:
            raise
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(f"Database error updating posting status: {str(e)}")

    def delete_post_queue(self, queue_id: UUID, deleted_by: str = "system") -> bool:
        """Soft delete post queue"""
        try:
            db_post_queue = self.get_post_queue_by_id(queue_id)
            if not db_post_queue:
                raise NotFoundError(f"Post queue not found: {queue_id}")

            db_post_queue.is_active = False
            db_post_queue.updated_by = deleted_by
            db_post_queue.updated_at = datetime.now(timezone.utc)

            # Soft delete associated items
            for item in db_post_queue.items:
                item.is_active = False
                item.updated_by = deleted_by
                item.updated_at = datetime.now(timezone.utc)

            self.db.flush()
            return True
        except NotFoundError:
            raise
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(f"Database error deleting post queue: {str(e)}")

    # PostQueueItem CRUD operations
    def create_post_queue_item(
        self, item_data, queue_id: UUID, user_id: str
    ) -> ModelPostQueueItem:
        """Create a new post queue item"""
        try:
            if hasattr(item_data, "dict"):
                item_dict = item_data.dict()
            else:
                item_dict = item_data
            item_dict["queue_id"] = queue_id
            item_dict["created_by"] = user_id

            db_item = ModelPostQueueItem(**item_dict)
            self.db.add(db_item)
            self.db.flush()
            self.db.refresh(db_item)
            return db_item
        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to create post queue item: {str(e)}")
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(f"Database error creating post queue item: {str(e)}")

    def create_post_queue_items_bulk(
        self, items_data: List, queue_id: UUID, user_id: str
    ) -> List[ModelPostQueueItem]:
        """Create multiple post queue items in bulk"""
        try:
            db_items = []
            for item_data in items_data:
                if hasattr(item_data, "dict"):
                    item_dict = item_data.dict()
                else:
                    item_dict = item_data
                item_dict["queue_id"] = queue_id
                db_items.append(ModelPostQueueItem(**item_dict, created_by=user_id))

            self.db.add_all(db_items)
            self.db.flush()

            for item in db_items:
                self.db.refresh(item)

            return db_items
        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(
                f"Failed to create post queue items in bulk: {str(e)}"
            )
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(
                f"Database error creating post queue items in bulk: {str(e)}"
            )

    def get_post_queue_item_by_id(self, item_id: UUID) -> Optional[ModelPostQueueItem]:
        """Get post queue item by ID"""
        try:
            return (
                self.db.query(ModelPostQueueItem)
                .filter(
                    ModelPostQueueItem.queue_item_id == item_id,
                    ModelPostQueueItem.is_active.is_(True),
                )
                .first()
            )
        except SQLAlchemyError as e:
            raise DataAccessError(f"Database error getting post queue item: {str(e)}")

    def get_post_queue_items_by_queue_id(
        self, queue_id: UUID
    ) -> List[ModelPostQueueItem]:
        """Get all items for a specific queue"""
        try:
            return (
                self.db.query(ModelPostQueueItem)
                .filter(
                    ModelPostQueueItem.queue_id == queue_id,
                    ModelPostQueueItem.is_active.is_(True),
                )
                .order_by(ModelPostQueueItem.line_number)
                .all()
            )
        except SQLAlchemyError as e:
            raise DataAccessError(f"Database error getting post queue items: {str(e)}")

    def update_post_queue_item(self, item_id: UUID, update_data) -> ModelPostQueueItem:
        """Update post queue item"""
        try:
            db_item = self.get_post_queue_item_by_id(item_id)
            if not db_item:
                raise NotFoundError(f"Post queue item not found: {item_id}")

            if hasattr(update_data, "dict"):
                update_dict = update_data.dict(exclude_unset=True)
            else:
                update_dict = update_data
            update_dict["updated_at"] = datetime.now(timezone.utc)

            for field, value in update_dict.items():
                setattr(db_item, field, value)

            self.db.flush()
            self.db.refresh(db_item)
            return db_item
        except NotFoundError:
            raise
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(f"Database error updating post queue item: {str(e)}")

    def update_item_posting_status(
        self,
        item_id: UUID,
        status: str,
        sap_line_response: Optional[str] = None,
        sap_line_item: Optional[int] = None,
        updated_by: str = "system",
    ) -> ModelPostQueueItem:
        """Update item posting status"""
        try:
            db_item = self.get_post_queue_item_by_id(item_id)
            if not db_item:
                raise NotFoundError(f"Post queue item not found: {item_id}")

            db_item.line_posting_status = status
            db_item.updated_by = updated_by
            db_item.updated_at = datetime.now(timezone.utc)

            if sap_line_response:
                db_item.sap_line_response = sap_line_response
            if sap_line_item:
                db_item.sap_line_item = sap_line_item

            self.db.flush()
            self.db.refresh(db_item)
            return db_item
        except NotFoundError:
            raise
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(
                f"Database error updating item posting status: {str(e)}"
            )

    # Additional methods for queue service compatibility
    async def get_pending_queues(self, limit: int = 100) -> List[ModelPostQueue]:
        """Get queues pending for processing"""
        try:
            return (
                self.db.query(ModelPostQueue)
                .options(joinedload(ModelPostQueue.items))
                .filter(
                    ModelPostQueue.posting_status.in_(["queued", "retry"]),
                    ModelPostQueue.is_active.is_(True),
                )
                .order_by(ModelPostQueue.posting_priority, ModelPostQueue.queued_at)
                .limit(limit)
                .all()
            )
        except SQLAlchemyError as e:
            raise DataAccessError(f"Database error getting pending queues: {str(e)}")

    async def mark_queue_as_processing(self, queue_id: str) -> ModelPostQueue:
        """Mark queue as processing"""
        return await self.update_queue(
            queue_id,
            {
                "posting_status": "processing",
                "processing_started_at": datetime.now(timezone.utc),
            },
        )

    async def mark_queue_as_completed(
        self, queue_id: str, sap_document_number: Optional[str] = None
    ) -> ModelPostQueue:
        """Mark queue as completed"""
        update_data = {
            "posting_status": "posted",
            "completed_at": datetime.now(timezone.utc),
        }
        if sap_document_number:
            update_data["sap_document_number"] = sap_document_number

        return await self.update_queue(queue_id, update_data)

    async def mark_queue_as_failed(
        self, queue_id: str, error_message: str, error_code: Optional[str] = None
    ) -> ModelPostQueue:
        """Mark queue as failed"""
        update_data = {
            "posting_status": "failed",
            "completed_at": datetime.now(timezone.utc),
            "sap_response_message": error_message,
        }
        if error_code:
            update_data["sap_error_code"] = error_code

        return await self.update_queue(queue_id, update_data)

    # Simplified query operations
    def get_failed_queues_for_analysis(self, limit: int = 100) -> List[ModelPostQueue]:
        """Get failed queues for error analysis"""
        try:
            return (
                self.db.query(ModelPostQueue)
                .options(joinedload(ModelPostQueue.items))
                .filter(
                    ModelPostQueue.posting_status == "failed",
                    ModelPostQueue.is_active.is_(True),
                )
                .order_by(desc(ModelPostQueue.updated_at))
                .limit(limit)
                .all()
            )
        except SQLAlchemyError as e:
            raise DataAccessError(f"Database error getting failed queues: {str(e)}")

    def get_long_running_queues(self, hours_threshold: int = 2) -> List[ModelPostQueue]:
        """Get queues that have been processing for too long"""
        try:
            threshold_time = datetime.now(timezone.utc) - timedelta(
                hours=hours_threshold
            )
            return (
                self.db.query(ModelPostQueue)
                .options(joinedload(ModelPostQueue.items))
                .filter(
                    ModelPostQueue.posting_status == "processing",
                    ModelPostQueue.processing_started_at < threshold_time,
                    ModelPostQueue.is_active.is_(True),
                )
                .order_by(ModelPostQueue.processing_started_at)
                .all()
            )
        except SQLAlchemyError as e:
            raise DataAccessError(
                f"Database error getting long running queues: {str(e)}"
            )

    def get_queues_by_priority(
        self, priority: int, status: Optional[str] = None
    ) -> List[ModelPostQueue]:
        """Get queues by priority level"""
        try:
            query = (
                self.db.query(ModelPostQueue)
                .options(joinedload(ModelPostQueue.items))
                .filter(
                    ModelPostQueue.posting_priority == priority,
                    ModelPostQueue.is_active.is_(True),
                )
            )

            if status:
                query = query.filter(ModelPostQueue.posting_status == status)

            return query.order_by(ModelPostQueue.queued_at).all()
        except SQLAlchemyError as e:
            raise DataAccessError(
                f"Database error getting queues by priority: {str(e)}"
            )

    # Bulk operations
    def update_queues_status_bulk(
        self, queue_ids: List[UUID], status: str, updated_by: str = "system"
    ) -> int:
        """Update status for multiple queues"""
        try:
            updated_count = (
                self.db.query(ModelPostQueue)
                .filter(
                    ModelPostQueue.queue_id.in_(queue_ids),
                    ModelPostQueue.is_active.is_(True),
                )
                .update(
                    {
                        "posting_status": status,
                        "updated_by": updated_by,
                        "updated_at": datetime.now(timezone.utc),
                    },
                    synchronize_session=False,
                )
            )
            self.db.flush()
            return updated_count
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(
                f"Database error updating queues status in bulk: {str(e)}"
            )

    def delete_old_completed_queues(self, days_old: int = 30) -> int:
        """Soft delete old completed queues"""
        try:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_old)
            deleted_count = (
                self.db.query(ModelPostQueue)
                .filter(
                    ModelPostQueue.posting_status.in_(["posted", "cancelled"]),
                    ModelPostQueue.completed_at < cutoff_date,
                    ModelPostQueue.is_active.is_(True),
                )
                .update(
                    {
                        "is_active": "N",
                        "updated_by": "system",
                        "updated_at": datetime.now(timezone.utc),
                    },
                    synchronize_session=False,
                )
            )

            # Also soft delete associated items
            self.db.execute(
                text(
                    """
                UPDATE post_queue_items 
                SET is_active = 'N', updated_by = 'system', updated_at = :now
                WHERE queue_id IN (
                    SELECT queue_id FROM post_queue 
                    WHERE posting_status IN ('posted', 'cancelled')
                    AND completed_at < :cutoff_date
                    AND is_active = 'N'
                )
                """
                ),
                {"now": datetime.now(timezone.utc), "cutoff_date": cutoff_date},
            )

            self.db.flush()
            return deleted_count
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(
                f"Database error deleting old completed queues: {str(e)}"
            )

    def reset_stuck_processing_queues(self, hours_threshold: int = 4) -> int:
        """Reset queues stuck in processing status"""
        try:
            threshold_time = datetime.now(timezone.utc) - timedelta(
                hours=hours_threshold
            )
            reset_count = (
                self.db.query(ModelPostQueue)
                .filter(
                    ModelPostQueue.posting_status == "processing",
                    ModelPostQueue.processing_started_at < threshold_time,
                    ModelPostQueue.is_active.is_(True),
                )
                .update(
                    {
                        "posting_status": "retry",
                        "processing_started_at": None,
                        "next_retry_at": datetime.now(timezone.utc)
                        + timedelta(minutes=5),
                        "updated_by": "system",
                        "updated_at": datetime.now(timezone.utc),
                    },
                    synchronize_session=False,
                )
            )
            self.db.flush()
            return reset_count
        except SQLAlchemyError as e:
            self.db.rollback()
            raise DataAccessError(
                f"Database error resetting stuck processing queues: {str(e)}"
            )

    # Thêm vào class PostQueueRepository
    async def create_queue_with_attempt(
        self, queue_data: PostQueueCreate, attempt_data: PostQueueAttemptCreate
    ) -> ModelPostQueue:
        """Create queue and initial attempt in transaction"""
        try:
            # Create queue
            db_queue = ModelPostQueue(**queue_data.dict())
            self.db.add(db_queue)
            self.db.flush()

            # Create initial attempt
            attempt_data.queue_id = db_queue.queue_id
            db_attempt = ModelPostQueueAttempt(**attempt_data.dict())
            self.db.add(db_attempt)

            self.db.commit()
            self.db.refresh(db_queue)
            return db_queue

        except Exception as e:
            self.db.rollback()
            raise e

    async def get_queue_with_attempts(self, queue_id: UUID) -> Optional[ModelPostQueue]:
        """Get queue with all attempts"""
        return (
            self.db.query(ModelPostQueue)
            .options(joinedload(ModelPostQueue.attempts))
            .filter(ModelPostQueue.queue_id == queue_id)
            .first()
        )

    async def increment_retry_count(self, queue_id: UUID) -> Optional[ModelPostQueue]:
        """Increment retry count for a queue"""
        db_queue = (
            self.db.query(ModelPostQueue)
            .filter(ModelPostQueue.queue_id == queue_id)
            .first()
        )

        if db_queue:
            db_queue.retry_count += 1
            self.db.commit()
            self.db.refresh(db_queue)

        return db_queue

    async def get_failed_queues_for_retry(
        self, max_retry: int = 3
    ) -> List[ModelPostQueue]:
        """Get queues that failed and can be retried"""
        return (
            self.db.query(ModelPostQueue)
            .filter(
                ModelPostQueue.posting_status == "failed",
                ModelPostQueue.retry_count < max_retry,
                ModelPostQueue.is_active.is_(True),
            )
            .all()
        )

    # Thêm vào class PostQueueItemRepository
    async def get_items_by_queue_with_status(
        self, queue_id: UUID, status: Optional[str] = None
    ) -> List[ModelPostQueueItem]:
        """Get queue items by status"""
        query = self.db.query(ModelPostQueueItem).filter(
            ModelPostQueueItem.queue_id == queue_id
        )

        if status:
            query = query.filter(ModelPostQueueItem.line_posting_status == status)

        return query.order_by(ModelPostQueueItem.line_number).all()

    async def update_items_status(
        self, queue_id: UUID, status: str, updated_by: str
    ) -> int:
        """Bulk update status for all items in a queue"""
        updated_count = (
            self.db.query(ModelPostQueueItem)
            .filter(ModelPostQueueItem.queue_id == queue_id)
            .update(
                {
                    "line_posting_status": status,
                    "updated_by": updated_by,
                    "updated_at": func.current_timestamp(),
                }
            )
        )

        self.db.commit()
        return updated_count


class PostQueueAttemptRepository:
    """Repository for managing post queue attempts"""

    def __init__(self, db: Session):
        self.db = db

    async def create_attempt(
        self, attempt_data: PostQueueAttemptCreate
    ) -> ModelPostQueueAttempt:
        """Create a new post queue attempt"""
        db_attempt = ModelPostQueueAttempt(**attempt_data.dict())
        self.db.add(db_attempt)
        self.db.commit()
        self.db.refresh(db_attempt)
        return db_attempt

    async def get_attempt_by_id(
        self, attempt_id: UUID
    ) -> Optional[ModelPostQueueAttempt]:
        """Get attempt by ID"""
        return (
            self.db.query(ModelPostQueueAttempt)
            .filter(ModelPostQueueAttempt.attempt_id == attempt_id)
            .first()
        )

    async def get_attempts_by_queue(
        self, queue_id: UUID
    ) -> List[ModelPostQueueAttempt]:
        """Get all attempts for a specific queue"""
        return (
            self.db.query(ModelPostQueueAttempt)
            .filter(ModelPostQueueAttempt.queue_id == queue_id)
            .order_by(ModelPostQueueAttempt.attempt_no.desc())
            .all()
        )

    async def update_attempt(
        self, attempt_id: UUID, update_data: PostQueueAttemptUpdate
    ) -> Optional[ModelPostQueueAttempt]:
        """Update attempt"""
        db_attempt = (
            self.db.query(ModelPostQueueAttempt)
            .filter(ModelPostQueueAttempt.attempt_id == attempt_id)
            .first()
        )

        if db_attempt:
            for field, value in update_data.dict(exclude_unset=True).items():
                setattr(db_attempt, field, value)
            self.db.commit()
            self.db.refresh(db_attempt)

        return db_attempt

    async def get_latest_attempt(
        self, queue_id: UUID
    ) -> Optional[ModelPostQueueAttempt]:
        """Get the latest attempt for a queue"""
        return (
            self.db.query(ModelPostQueueAttempt)
            .filter(ModelPostQueueAttempt.queue_id == queue_id)
            .order_by(ModelPostQueueAttempt.attempt_no.desc())
            .first()
        )
