from typing import Generic, TypeVar, Type, Optional, Sequence, Protocol, Any  
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

class HasID(Protocol):
    id: Any 

ModelType = TypeVar("ModelType", bound=HasID)

class BaseRepository(Generic[ModelType]):
    """Base repository with common async CRUD operations"""
    
    def __init__(self, model: Type[ModelType], db: AsyncSession):
        self.model = model
        self.db = db
    
    async def get_by_id(self, id: Any) -> Optional[ModelType]:
        """Get entity by ID"""
        result = await self.db.execute(
            select(self.model).where(self.model.id == id)
        )
        return result.scalar_one_or_none()
    
    async def get_all(self, skip: int = 0, limit: int = 100) -> Sequence[ModelType]:
        """Get all entities with pagination"""
        result = await self.db.execute(
            select(self.model).offset(skip).limit(limit)
        )
        return result.scalars().all()
    
    async def create(self, obj: ModelType) -> ModelType:
        """Create new entity"""
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return obj
    
    async def update(self, obj: ModelType) -> ModelType:
        """Update existing entity"""
        await self.db.commit()
        await self.db.refresh(obj)
        return obj
    
    async def delete(self, id: Any) -> bool:
        """Delete entity by ID"""
        obj = await self.get_by_id(id)
        if obj:
            await self.db.delete(obj)
            await self.db.commit()
            return True
        return False
    
    async def count(self) -> int:
        """Count all entities"""
        result = await self.db.execute(
            select(func.count()).select_from(self.model)
        )
        return result.scalar() or 0