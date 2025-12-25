from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    """Base class for all database models"""
    pass

# Import all models here for Alembic
def import_models():
    from app.database.models.modelUser import modelUser  # noqa
    from app.database.models.modelToken import (  # noqa
        modelRefreshToken,
        modelPasswordResetToken,
        modelEmailVerificationToken
    )
    from app.database.models.modelAudit import modelAuthAuditLog  # noqa