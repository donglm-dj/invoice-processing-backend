# app/services/post_queue_attempt_service.py

from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from app.core.logger import get_logger
from app.database.connection import get_db
from app.database.repositories.repository_post_queue import PostQueueAttemptRepository
from app.schemas.main.schema_post_queue import (
    PostQueueAttemptCreate,
    PostQueueAttemptResponse,
    PostQueueAttemptSummary,
    PostQueueAttemptUpdate,
)
from app.utils.exceptions import DataAccessError, NotFoundError


class PostQueueAttemptService:
    """Service for managing post queue attempts logging"""

    def __init__(self):
        self.logger = get_logger(self.__class__.__name__)

    async def create_attempt(
        self, attempt_data: PostQueueAttemptCreate
    ) -> PostQueueAttemptResponse:
        """Create a new posting attempt log"""
        db = next(get_db())
        try:
            repo = PostQueueAttemptRepository(db)

            # Auto-set attempt_at if not provided
            if not hasattr(attempt_data, "attempt_at"):
                attempt_data.attempt_at = datetime.now(timezone.utc)

            db_attempt = await repo.create_attempt(attempt_data)

            self.logger.info(
                f"Created attempt log {db_attempt.attempt_id} for queue {attempt_data.queue_id}"
            )

            return PostQueueAttemptResponse.model_validate(
                db_attempt, from_attributes=True
            )

        except Exception as e:
            self.logger.error(f"Error creating attempt: {str(e)}")
            raise DataAccessError(f"Failed to create attempt: {str(e)}")
        finally:
            db.close()

    async def get_attempt_by_id(
        self, attempt_id: UUID
    ) -> Optional[PostQueueAttemptResponse]:
        """Get attempt by ID"""
        db = next(get_db())
        try:
            repo = PostQueueAttemptRepository(db)
            db_attempt = await repo.get_attempt_by_id(attempt_id)

            if not db_attempt:
                return None

            return PostQueueAttemptResponse.model_validate(
                db_attempt, from_attributes=True
            )

        except Exception as e:
            self.logger.error(f"Error getting attempt {attempt_id}: {str(e)}")
            raise DataAccessError(f"Failed to get attempt: {str(e)}")
        finally:
            db.close()

    async def get_attempts_by_queue(
        self, queue_id: UUID
    ) -> List[PostQueueAttemptSummary]:
        """Get all attempts for a queue"""
        db = next(get_db())
        try:
            repo = PostQueueAttemptRepository(db)
            db_attempts = await repo.get_attempts_by_queue(queue_id)

            result = []
            for attempt in db_attempts:
                summary = PostQueueAttemptSummary(
                    attempt_id=attempt.attempt_id,
                    queue_id=attempt.queue_id,
                    attempt_no=attempt.attempt_no,
                    status=attempt.status,
                    attempt_at=attempt.attempt_at,
                    error_message=attempt.error_message,
                )
                result.append(summary)

            return result

        except Exception as e:
            self.logger.error(f"Error getting attempts for queue {queue_id}: {str(e)}")
            raise DataAccessError(f"Failed to get attempts: {str(e)}")
        finally:
            db.close()

    async def update_attempt(
        self, attempt_id: UUID, update_data: PostQueueAttemptUpdate
    ) -> PostQueueAttemptResponse:
        """Update attempt status and response"""
        db = next(get_db())
        try:
            repo = PostQueueAttemptRepository(db)

            db_attempt = await repo.update_attempt(attempt_id, update_data)

            if not db_attempt:
                raise NotFoundError(f"Attempt {attempt_id} not found")

            self.logger.info(
                f"Updated attempt {attempt_id} status to {update_data.status}"
            )

            return PostQueueAttemptResponse.model_validate(
                db_attempt, from_attributes=True
            )

        except NotFoundError:
            raise
        except Exception as e:
            self.logger.error(f"Error updating attempt {attempt_id}: {str(e)}")
            raise DataAccessError(f"Failed to update attempt: {str(e)}")
        finally:
            db.close()

    async def get_latest_attempt(
        self, queue_id: UUID
    ) -> Optional[PostQueueAttemptSummary]:
        """Get the latest attempt for a queue"""
        db = next(get_db())
        try:
            repo = PostQueueAttemptRepository(db)
            db_attempt = await repo.get_latest_attempt(queue_id)

            if not db_attempt:
                return None

            return PostQueueAttemptSummary(
                attempt_id=db_attempt.attempt_id,
                queue_id=db_attempt.queue_id,
                attempt_no=db_attempt.attempt_no,
                status=db_attempt.status,
                attempt_at=db_attempt.attempt_at,
                error_message=db_attempt.error_message,
            )

        except Exception as e:
            self.logger.error(
                f"Error getting latest attempt for queue {queue_id}: {str(e)}"
            )
            raise DataAccessError(f"Failed to get latest attempt: {str(e)}")
        finally:
            db.close()

    async def get_next_attempt_number(self, queue_id: UUID) -> int:
        """Get next attempt number for a queue"""
        db = next(get_db())
        try:
            repo = PostQueueAttemptRepository(db)
            latest_attempt = await repo.get_latest_attempt(queue_id)

            return (latest_attempt.attempt_no + 1) if latest_attempt else 1

        except Exception as e:
            self.logger.error(f"Error getting next attempt number: {str(e)}")
            return 1
        finally:
            db.close()
