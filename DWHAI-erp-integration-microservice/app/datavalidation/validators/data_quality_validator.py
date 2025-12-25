from typing import Any, Dict, List

from app.datavalidation.validation_result import ValidationResult


class DataQualityValidator:
    """Validates data quality aspects like completeness, accuracy"""
    
    async def validate(
        self,
        data: List[Dict[str, Any]],
        rules: Dict[str, Any]
    ) -> ValidationResult:
        
        errors: List[str] = []
        warnings: List[str] = []
        metrics: Dict[str, Any] = {}
        
        # Check for required fields
        required_fields: List[str] = rules.get("required_fields", [])
        null_counts: Dict[str, int] = {}
        
        for record_idx, record in enumerate(data):
            for field in required_fields:
                if field not in record or record[field] is None or record[field] == "":
                    errors.append(f"Record {record_idx}: Missing required field '{field}'")
                    null_counts[field] = null_counts.get(field, 0) + 1
        
        # Check data types
        field_types: Dict[str, Any] = rules.get("field_types", {})
        for record_idx, record in enumerate(data):
            for field, expected_type in field_types.items():
                if field in record and record[field] is not None:
                    if not isinstance(record[field], expected_type):
                        errors.append(f"Record {record_idx}: Field '{field}' should be {expected_type.__name__}")
        
        # Check data ranges
        field_ranges: Dict[str, Dict[str, Any]] = rules.get("field_ranges", {})
        for record_idx, record in enumerate(data):
            for field, range_config in field_ranges.items():
                if field in record and record[field] is not None:
                    value = record[field]
                    min_val = range_config.get("min")
                    max_val = range_config.get("max")
                    
                    if min_val is not None and value < min_val:
                        errors.append(f"Record {record_idx}: Field '{field}' below minimum {min_val}")
                    if max_val is not None and value > max_val:
                        errors.append(f"Record {record_idx}: Field '{field}' above maximum {max_val}")
        
        # Calculate metrics
        metrics = {
            "total_records": len(data),
            "null_field_counts": null_counts,
            "completeness_rate": (
                1 - (sum(null_counts.values()) / (len(data) * len(required_fields)))
                if required_fields else 1
            )
        }
        
        return ValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            metrics=metrics
        )
