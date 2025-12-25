# ============================================================================
# FILE: app/services/service_match_config.py
# ============================================================================
"""
Match Config Service
"""

from typing import List, Optional

from sqlalchemy.orm import Session

from app.database.repositories.repository_match_config import MatchConfigRepository
from app.database.schemas import MatchConfig, MatchConfigCreate, MatchConfigUpdate
from app.utils.exceptions import NotFoundError, ValidationError


class MatchConfigService:
    """Business logic for match configuration"""

    def __init__(self, db: Session):
        self.repository = MatchConfigRepository(db)

    def create_config(
        self, config_data: MatchConfigCreate, created_by: str
    ) -> MatchConfig:
        """Create new configuration"""
        db_config = self.repository.create(config_data, created_by)
        return MatchConfig.model_validate(db_config)

    def get_config_by_key(self, config_key: str) -> MatchConfig:
        """Get configuration by key"""
        db_config = self.repository.get_by_key(config_key)
        if not db_config:
            raise NotFoundError(f"Configuration not found: {config_key}")
        return MatchConfig.model_validate(db_config)

    def get_config_value(self, config_key: str) -> Optional[str]:
        """Get configuration value by key"""
        db_config = self.repository.get_by_key(config_key)
        return db_config.config_value if db_config else None

    def update_config(
        self, config_key: str, config_data: MatchConfigUpdate, updated_by: str
    ) -> MatchConfig:
        """Update configuration"""
        db_config = self.repository.update(config_key, config_data, updated_by)
        if not db_config:
            raise NotFoundError(f"Configuration not found: {config_key}")
        return MatchConfig.model_validate(db_config)

    def delete_config(self, config_key: str, deleted_by: str) -> bool:
        """Delete configuration"""
        result = self.repository.delete(config_key, deleted_by)
        if not result:
            raise NotFoundError(f"Configuration not found: {config_key}")
        return result

    def list_all_configs(self) -> List[MatchConfig]:
        """List all configurations"""
        db_configs = self.repository.list_all()
        return [MatchConfig.model_validate(config) for config in db_configs]

    def bulk_update_configs(
        self, configs: List[dict], updated_by: str
    ) -> List[MatchConfig]:
        """Bulk update configurations"""
        results = []
        for config in configs:
            config_key = config.get("config_key")
            
            # Validate config_key exists
            if not config_key or not isinstance(config_key, str):
                raise ValidationError(
                    f"Invalid or missing config_key in bulk update: {config}"
                )
            
            # Remove config_key from dict before creating MatchConfigUpdate
            config_update_data = {
                k: v for k, v in config.items() if k != "config_key"
            }
            config_data = MatchConfigUpdate(**config_update_data)
            
            updated = self.repository.update(config_key, config_data, updated_by)
            if updated:
                results.append(MatchConfig.model_validate(updated))
        
        return results