"""
Base Repository Module

Base classes and utilities for repositories
"""

from typing import Generic, TypeVar

from sqlalchemy.orm import Session

from app.utils.logging import get_logger

ModelType = TypeVar("ModelType")


class BaseRepository(Generic[ModelType]):
    """Base repository with common functionality"""
    
    def __init__(self, db: Session, model_class: type[ModelType]):
        self.db = db
        self.model_class = model_class
        self.logger = get_logger(self.__class__.__name__)
    
    def _handle_integrity_error(self, operation: str, error: Exception):
        """Handle integrity errors consistently"""
        self.db.rollback()
        self.logger.error(f"Failed to {operation}: {str(error)}")
        from app.utils.exceptions import DataAccessError
        raise DataAccessError(f"Failed to {operation}: {str(error)}")
    
    def _handle_not_found(self, identifier: str):
        """Handle not found errors consistently"""
        from app.utils.exceptions import NotFoundError
        raise NotFoundError(f"{self.model_class.__name__} not found: {identifier}")