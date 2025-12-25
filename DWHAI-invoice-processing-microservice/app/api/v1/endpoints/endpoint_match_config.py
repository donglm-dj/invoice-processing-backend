# ============================================================================
# FILE: app/api/v1/endpoints/endpoint_match_config.py
# ============================================================================
"""
Match Config API Endpoints
"""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_database
from app.database.schemas import MatchConfig, MatchConfigCreate, MatchConfigUpdate
from app.services.service_match_config import MatchConfigService
from app.utils.exceptions import DataAccessError, NotFoundError

router = APIRouter(prefix="/matching/configs", tags=["Matching Configs"])


@router.post(
    "/",
    response_model=MatchConfig,
    status_code=status.HTTP_201_CREATED,
    summary="Create Match Config",
)
def create_config(
    config_data: MatchConfigCreate,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Create a new match configuration.

    Parameters:
    - **config_key**: Unique configuration key
    - **config_value**: Configuration value
    - **config_description**: Optional description
    - **config_type**: Type of configuration (string, number, boolean, json)
    """
    try:
        service = MatchConfigService(db)
        return service.create_config(config_data, current_user)
    except DataAccessError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/{config_key}",
    response_model=MatchConfig,
    summary="Get Match Config by Key",
)
def get_config(
    config_key: str,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Get configuration by key.
    """
    try:
        service = MatchConfigService(db)
        return service.get_config_by_key(config_key)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/{config_key}/value",
    response_model=str,
    summary="Get Config Value",
)
def get_config_value(
    config_key: str,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Get configuration value only.
    """
    try:
        service = MatchConfigService(db)
        value = service.get_config_value(config_key)
        if value is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Configuration not found: {config_key}",
            )
        return value
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/",
    response_model=List[MatchConfig],
    summary="List All Configs",
)
def list_configs(
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    List all active match configurations.
    """
    try:
        service = MatchConfigService(db)
        return service.list_all_configs()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.put(
    "/{config_key}",
    response_model=MatchConfig,
    summary="Update Match Config",
)
def update_config(
    config_key: str,
    config_data: MatchConfigUpdate,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Update existing match configuration.
    """
    try:
        service = MatchConfigService(db)
        return service.update_config(config_key, config_data, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except DataAccessError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.delete(
    "/{config_key}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Match Config",
)
def delete_config(
    config_key: str,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Soft delete match configuration.
    """
    try:
        service = MatchConfigService(db)
        service.delete_config(config_key, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.post(
    "/bulk-update",
    response_model=List[MatchConfig],
    summary="Bulk Update Configs",
)
def bulk_update_configs(
    configs: List[dict],
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Bulk update multiple configurations.

    Expected format:
    ```json
    [
        {
            "config_key": "key1",
            "config_value": "value1",
            "config_description": "desc1"
        },
        ...
    ]
    ```
    """
    try:
        service = MatchConfigService(db)
        return service.bulk_update_configs(configs, current_user)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )
