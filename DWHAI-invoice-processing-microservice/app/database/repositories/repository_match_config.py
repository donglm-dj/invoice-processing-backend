# app/database/repositories/repository_match_config.py
"""
Match Config Repository
"""

from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.model_match_config import ModelMatchConfig
from app.database.schemas import MatchConfigCreate, MatchConfigUpdate
from app.utils.exceptions import DataAccessError, NotFoundError


class MatchConfigRepository:
    """Repository for match configuration"""

    def __init__(self, db: Session):
        self.db = db

    def get_by_key(self, config_key: str) -> Optional[ModelMatchConfig]:
        """Get configuration by key"""
        return (
            self.db.query(ModelMatchConfig)
            .filter(
                ModelMatchConfig.config_key == config_key,
                ModelMatchConfig.is_active.is__(True),
            )
            .first()
        )

    def create(
        self, config_data: MatchConfigCreate, created_by: str
    ) -> ModelMatchConfig:
        """Create new configuration"""
        try:
            db_config = ModelMatchConfig(
                **config_data.model_dump(), 
                created_by=created_by, 
                updated_by=created_by
            )

            self.db.add(db_config)
            self.db.commit()
            self.db.refresh(db_config)
            return db_config

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to create config: {str(e)}")

    def update(
        self, config_key: str, config_data: MatchConfigUpdate, updated_by: str
    ) -> Optional[ModelMatchConfig]:
        """Update configuration"""
        try:
            db_config = self.get_by_key(config_key)
            if not db_config:
                raise NotFoundError(f"Configuration not found: {config_key}")

            update_data = config_data.model_dump(exclude_unset=True)
            for field, value in update_data.items():
                setattr(db_config, field, value)

            db_config.updated_by = updated_by
            db_config.updated_at = func.current_timestamp()

            self.db.commit()
            self.db.refresh(db_config)
            return db_config

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to update config: {str(e)}")

    def list_all(self) -> List[ModelMatchConfig]:
        """List all configurations"""
        return (
            self.db.query(ModelMatchConfig)
            .filter(ModelMatchConfig.is_active.is_(True))
            .order_by(ModelMatchConfig.config_key)
            .all()
        )

    def delete(self, config_key: str, deleted_by: str) -> bool:
        """Soft delete configuration"""
        try:
            db_config = self.get_by_key(config_key)
            if not db_config:
                return False

            db_config.is_active = False
            db_config.updated_by = deleted_by

            self.db.commit()
            return True

        except Exception as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to delete config: {str(e)}")