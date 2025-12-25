from typing import Any, Dict, Iterable, Optional, Sequence, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class AutoMapper:
    @staticmethod
    def map(
        src: BaseModel, dst_class: Type[T], field_mapping: Dict[str, str] | None = None
    ) -> T:
        """
        Map từ một BaseModel sang một BaseModel khác.
        """
        field_mapping = field_mapping or {}
        src_dict = src.model_dump()

        mapped_data: Dict[str, Any] = {}
        for field in dst_class.model_fields.keys():
            if field in src_dict:
                mapped_data[field] = src_dict[field]
            else:
                for src_field, dst_field in field_mapping.items():
                    if dst_field == field and src_field in src_dict:
                        mapped_data[field] = src_dict[src_field]

        return dst_class(**mapped_data)

    @staticmethod
    def map_list(
        src_list: Sequence[BaseModel],
        dst_class: Type[T],
        field_mapping: Dict[str, str] | None = None,
    ) -> list[T]:
        """
        Map từ một danh sách BaseModel sang danh sách BaseModel khác.
        """
        return [AutoMapper.map(item, dst_class, field_mapping) for item in src_list]

    @staticmethod
    def map_from_dict(
        src_dict: Dict[str, Any],
        dst_class: Type[T],
        field_mapping: Dict[str, str] | None = None,
    ) -> T:
        """
        Map từ một dict sang BaseModel.
        """
        field_mapping = field_mapping or {}

        mapped_data: Dict[str, Any] = {}
        for field in dst_class.model_fields.keys():
            if field in src_dict:
                mapped_data[field] = src_dict[field]
            else:
                for src_field, dst_field in field_mapping.items():
                    if dst_field == field and src_field in src_dict:
                        mapped_data[field] = src_dict[src_field]

        return dst_class(**mapped_data)

    @staticmethod
    def map_list_from_dict(
        src_list: Iterable[Dict[str, Any]],
        dst_class: Type[T],
        field_mapping: Dict[str, str] | None = None,
    ) -> list[T]:
        """
        Map từ một danh sách dict sang danh sách BaseModel.
        """
        return [
            AutoMapper.map_from_dict(item, dst_class, field_mapping)
            for item in src_list
        ]

    @staticmethod
    def map_with_defaults(
        src: Any, target_cls: Type[T], defaults: Optional[dict[str, Any]] = None
    ) -> T:
        """Map object sang schema target_cls, có gán giá trị mặc định"""
        if defaults is None:
            defaults = {}

        # Nếu src là SQLAlchemy model → ép sang dict
        if not isinstance(src, BaseModel):
            src_data = {c.name: getattr(src, c.name) for c in src.__table__.columns}
        else:
            src_data = src.model_dump()

        data = {**src_data, **defaults}
        return target_cls(**data)
