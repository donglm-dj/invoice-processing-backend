from typing import Optional, Sequence
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime, timedelta

from app.database.repositories.base import BaseRepository
from app.database.models.modelAudit import modelAuthAuditLog

class AuditRepository(BaseRepository[modelAuthAuditLog]):
    def __init__(self, db: AsyncSession):
        super().__init__(modelAuthAuditLog, db)
    
    async def get_by_user(
        self,
        user_id: str,
        skip: int = 0,
        limit: int = 100
    ) -> Sequence[modelAuthAuditLog]:
        """Get audit logs for a specific user"""
        result = await self.db.execute(
            select(modelAuthAuditLog)
            .where(modelAuthAuditLog.user_id == user_id)
            .order_by(modelAuthAuditLog.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        return result.scalars().all()
    
    async def get_by_action(
        self,
        action: str,
        skip: int = 0,
        limit: int = 100
    ) -> Sequence[modelAuthAuditLog]:
        """Get audit logs by action type"""
        result = await self.db.execute(
            select(modelAuthAuditLog)
            .where(modelAuthAuditLog.action == action)
            .order_by(modelAuthAuditLog.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        return result.scalars().all()
    
    async def get_failed_logins(
        self,
        ip_address: Optional[str] = None,
        hours: int = 24
    ) -> Sequence[modelAuthAuditLog]:
        """Get failed login attempts"""
        query = select(modelAuthAuditLog).where(
            modelAuthAuditLog.action == "LOGIN_FAILED",
            modelAuthAuditLog.created_at >= datetime.utcnow() - timedelta(hours=hours)
        )
        
        if ip_address:
            query = query.where(modelAuthAuditLog.ip_address == ip_address)
        
        result = await self.db.execute(
            query.order_by(modelAuthAuditLog.created_at.desc())
        )
        return result.scalars().all()