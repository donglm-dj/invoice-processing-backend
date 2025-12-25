from typing import Optional, Dict, Any, Sequence
from sqlalchemy.ext.asyncio import AsyncSession

import uuid

from app.database.repositories.repository_audit import AuditRepository
from app.database.models.modelAudit import modelAuthAuditLog


class AuditService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.audit_repo = AuditRepository(db)
    
    async def log_action(
        self,
        action: str,
        status: str,
        user_id: Optional[uuid.UUID] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ) -> modelAuthAuditLog:
        """Log an authentication/authorization action"""
        log_entry = modelAuthAuditLog(
            user_id=user_id,
            action=action,
            status=status,
            ip_address=ip_address,
            user_agent=user_agent,
            details=details
        )
        
        return await self.audit_repo.create(log_entry)
    
    async def get_user_logs(
        self,
        user_id: uuid.UUID,
        skip: int = 0,
        limit: int = 100
    ) -> Sequence[modelAuthAuditLog]:
        """Get audit logs for a specific user"""
        return await self.audit_repo.get_by_user(str(user_id), skip, limit)
    
    async def get_failed_logins(
        self,
        ip_address: Optional[str] = None,
        hours: int = 24
    ) -> Sequence[modelAuthAuditLog]:
        """Get failed login attempts"""
        return await self.audit_repo.get_failed_logins(ip_address, hours)