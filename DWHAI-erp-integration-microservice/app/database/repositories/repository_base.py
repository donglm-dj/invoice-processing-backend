from typing import Any, Dict, Generic, List, Optional, Type, TypeVar, Union

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.database.models.base import BaseORM

T = TypeVar("T", bound=BaseORM)


class BaseRepository(Generic[T]):
    def __init__(self, db: Session, model: Type[T]):
        self.db = db
        self.model = model
        self.logger = get_logger(self.__class__.__name__)

    def get(self, id: int) -> Optional[T]:
        try:
            return self.db.query(self.model).filter(self.model.id == id).first()
        except SQLAlchemyError as e:
            self.logger.error(
                f"Error getting {self.model.__name__} by id {id}: {str(e)}"
            )
            raise

    def get_by_field(self, field_name: str, value: Any) -> Optional[T]:
        try:
            field = getattr(self.model, field_name)
            return self.db.query(self.model).filter(field == value).first()
        except (AttributeError, SQLAlchemyError) as e:
            self.logger.error(
                f"Error getting {self.model.__name__} by {field_name}={value}: {str(e)}"
            )
            raise

    def get_all(self, skip: int = 0, limit: int = 100) -> List[T]:
        try:
            return self.db.query(self.model).offset(skip).limit(limit).all()
        except SQLAlchemyError as e:
            self.logger.error(f"Error getting all {self.model.__name__}: {str(e)}")
            raise

    def select_fields(
        self, records: List[Any], fields: Optional[Union[str, List[str]]]
    ):
        """
        Lọc dữ liệu chỉ lấy các trường cần thiết (nếu có fields).
        - Hỗ trợ cả string ("field1,field2") và list ["field1", "field2"]
        """
        if not fields:
            return records

        # Chuẩn hóa fields -> List[str]
        if isinstance(fields, str):
            selected_fields = [f.strip() for f in fields.split(",") if f.strip()]
        else:
            selected_fields = [f.strip() for f in fields if isinstance(f, str)]

        results = []
        for record in records:
            data = record.__dict__
            results.append({k: data.get(k) for k in selected_fields if k in data})

        return results

    def create(self, obj_in: Dict[str, Any]) -> T:
        try:
            db_obj = self.model(**obj_in)
            self.db.add(db_obj)
            self.db.commit()
            self.db.refresh(db_obj)
            self.logger.info(f"Created {self.model.__name__} with id {db_obj.id}")
            return db_obj
        except SQLAlchemyError as e:
            self.db.rollback()
            self.logger.error(f"Error creating {self.model.__name__}: {str(e)}")
            raise

    def bulk_create(self, objects: List[Dict[str, Any]]) -> List[T]:
        try:
            db_objects = [self.model(**obj) for obj in objects]
            self.db.add_all(db_objects)
            self.db.commit()
            self.logger.info(
                f"Bulk created {len(db_objects)} {self.model.__name__} objects"
            )
            return db_objects
        except SQLAlchemyError as e:
            self.db.rollback()
            self.logger.error(f"Error bulk creating {self.model.__name__}: {str(e)}")
            raise

    def update(self, db_obj: T, obj_in: Dict[str, Any]) -> T:
        try:
            for field, value in obj_in.items():
                setattr(db_obj, field, value)
            self.db.commit()
            self.db.refresh(db_obj)
            self.logger.info(f"Updated {self.model.__name__} with id {db_obj.id}")
            return db_obj
        except SQLAlchemyError as e:
            self.db.rollback()
            self.logger.error(f"Error updating {self.model.__name__}: {str(e)}")
            raise
