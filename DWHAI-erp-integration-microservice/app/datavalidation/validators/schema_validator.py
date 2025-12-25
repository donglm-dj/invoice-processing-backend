# app/datavalidation/validators/schema_validator.py
import json
from typing import Any, Dict, List, Set

from app.datavalidation.validation_result import ValidationResult  # type: ignore


class SchemaValidator:
    """Validates data structure and schema compliance"""
    
    def __init__(self):
        self.supported_types = {
            "string": str,
            "integer": int,
            "float": float,
            "boolean": bool,
            "list": list,
            "dict": dict,
            "number": (int, float)
        }
    
    async def validate(self, data: List[Dict[str, Any]], schema: Dict[str, Any]) -> ValidationResult:
        errors: List[str] = []
        warnings: List[str] = []
        metrics: Dict[str, Any] = {}
        
        if not data:
            warnings.append("No data provided for schema validation")
            return ValidationResult(
                is_valid=True,
                errors=errors,
                warnings=warnings,
                metrics={"total_records": 0, "fields_validated": 0}
            )
        
        # Get schema configuration
        schema_fields = schema.get("fields", {})
        strict_mode = schema.get("strict_mode", False)
        allow_extra_fields = schema.get("allow_extra_fields", True)
        
        for record_idx, record in enumerate(data):
            self._validate_record_schema(
                record, record_idx, schema_fields, strict_mode, 
                allow_extra_fields, errors, warnings
            )
        
        # Validate overall schema consistency
        self._validate_schema_consistency(data, schema_fields, warnings)
        
        # Calculate metrics
        metrics = self._calculate_metrics(data, schema_fields, errors, warnings)
        
        return ValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            metrics=metrics
        )
    
    def _validate_record_schema(
        self,
        record: Dict[str, Any],
        record_idx: int,
        schema_fields: Dict[str, Dict[str, Any]],
        strict_mode: bool,
        allow_extra_fields: bool,
        errors: List[str],
        warnings: List[str]
    ) -> None:
        # Check required fields
        for field_name, field_config in schema_fields.items():
            required = field_config.get("required", False)
            
            if required and (field_name not in record or record[field_name] is None):
                errors.append(f"Record {record_idx}: Required field '{field_name}' is missing")
                continue
            
            if field_name in record:
                self._validate_field_schema(record, record_idx, field_name, field_config, errors)
        
        # Check for extra fields if not allowed
        if not allow_extra_fields:
            schema_field_names = set(schema_fields.keys())
            record_field_names = set(record.keys())
            extra_fields = record_field_names - schema_field_names
            
            for extra_field in extra_fields:
                if strict_mode:
                    errors.append(f"Record {record_idx}: Unexpected field '{extra_field}' not in schema")
                else:
                    warnings.append(f"Record {record_idx}: Extra field '{extra_field}' found")
    
    def _validate_field_schema(
        self,
        record: Dict[str, Any],
        record_idx: int,
        field_name: str,
        field_config: Dict[str, Any],
        errors: List[str]
    ) -> None:
        value = record[field_name]
        
        if value is None:
            return
        
        expected_type = field_config.get("type")
        if expected_type and not self._check_type(value, expected_type):
            errors.append(
                f"Record {record_idx}: Field '{field_name}' should be {expected_type}, "
                f"got {type(value).__name__}"
            )
            return
        
        self._validate_field_constraints(record, record_idx, field_name, field_config, value, errors)
    
    def _validate_field_constraints(
        self,
        record: Dict[str, Any],
        record_idx: int,
        field_name: str,
        field_config: Dict[str, Any],
        value: Any,
        errors: List[str]
    ) -> None:
        if isinstance(value, str):
            min_length = field_config.get("min_length")
            max_length = field_config.get("max_length")
            
            if min_length is not None and len(value) < min_length:
                errors.append(
                    f"Record {record_idx}: Field '{field_name}' length {len(value)} "
                    f"is below minimum {min_length}"
                )
            
            if max_length is not None and len(value) > max_length:
                errors.append(
                    f"Record {record_idx}: Field '{field_name}' length {len(value)} "
                    f"exceeds maximum {max_length}"
                )
        
        if isinstance(value, (int, float)):
            minimum = field_config.get("minimum")
            maximum = field_config.get("maximum")
            
            if minimum is not None and value < minimum:
                errors.append(
                    f"Record {record_idx}: Field '{field_name}' value {value} "
                    f"is below minimum {minimum}"
                )
            
            if maximum is not None and value > maximum:
                errors.append(
                    f"Record {record_idx}: Field '{field_name}' value {value} "
                    f"exceeds maximum {maximum}"
                )
        
        if isinstance(value, list):
            min_items = field_config.get("min_items")
            max_items = field_config.get("max_items")
            
            if min_items is not None and len(value) < min_items:
                errors.append(
                    f"Record {record_idx}: Field '{field_name}' has {len(value)} items, "
                    f"minimum required is {min_items}"
                )
            
            if max_items is not None and len(value) > max_items:
                errors.append(
                    f"Record {record_idx}: Field '{field_name}' has {len(value)} items, "
                    f"maximum allowed is {max_items}"
                )
            
            item_type = field_config.get("item_type")
            if item_type:
                for item_idx, item in enumerate(value):
                    if not self._check_type(item, item_type):
                        errors.append(
                            f"Record {record_idx}: Field '{field_name}' item {item_idx} "
                            f"should be {item_type}, got {type(item).__name__}"
                        )
        
        choices = field_config.get("choices")
        if choices and value not in choices:
            errors.append(
                f"Record {record_idx}: Field '{field_name}' value '{value}' "
                f"not in allowed choices: {choices}"
            )
    
    def _validate_schema_consistency(
        self,
        data: List[Dict[str, Any]],
        schema_fields: Dict[str, Dict[str, Any]],
        warnings: List[str]
    ) -> None:
        if len(data) > 1:
            first_record_keys = set(data[0].keys())
            
            for record_idx, record in enumerate(data[1:], 1):
                record_keys = set(record.keys())
                
                missing_keys = first_record_keys - record_keys
                extra_keys = record_keys - first_record_keys
                
                if missing_keys:
                    warnings.append(
                        f"Record {record_idx}: Missing fields compared to first record: "
                        f"{', '.join(missing_keys)}"
                    )
                
                if extra_keys:
                    warnings.append(
                        f"Record {record_idx}: Extra fields compared to first record: "
                        f"{', '.join(extra_keys)}"
                    )
        
        for field_name, field_config in schema_fields.items():
            if field_config.get("consistent_across_records", False):
                values = [record.get(field_name) for record in data if field_name in record]
                unique_values = set(values)
                
                if len(unique_values) > 1:
                    warnings.append(
                        f"Field '{field_name}' should be consistent across records, "
                        f"found {len(unique_values)} different values: {list(unique_values)[:5]}"
                    )
    
    def _check_type(self, value: Any, expected_type: str) -> bool:
        if expected_type in self.supported_types:
            type_class = self.supported_types[expected_type]
            return isinstance(value, type_class)
        return True
    
    def _calculate_metrics(
        self,
        data: List[Dict[str, Any]],
        schema_fields: Dict[str, Dict[str, Any]],
        errors: List[str],
        warnings: List[str]
    ) -> Dict[str, Any]:
        total_records = len(data)
        
        expected_fields = set(schema_fields.keys())
        actual_fields: Set[str] = set()   # <-- thêm type annotation
        
        for record in data:
            actual_fields.update(record.keys())
        
        field_coverage = len(expected_fields & actual_fields) / len(expected_fields) if expected_fields else 1
        
        type_errors = [e for e in errors if "should be" in e and "got" in e]
        type_compliance = 1 - (len(type_errors) / total_records) if total_records > 0 else 1
        
        return {
            "total_records": total_records,
            "fields_validated": len(schema_fields),
            "total_errors": len(errors),
            "total_warnings": len(warnings),
            "field_coverage_rate": round(field_coverage, 4),
            "type_compliance_rate": round(type_compliance, 4),
            "schema_compliance_rate": round(1 - (len(errors) / total_records), 4) if total_records > 0 else 1,
            "expected_fields": list(expected_fields),
            "actual_fields": list(actual_fields),
            "missing_schema_fields": list(expected_fields - actual_fields),
            "extra_fields": list(actual_fields - expected_fields)
        }
    
    def generate_schema_from_data(self, data: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not data:
            return {"fields": {}}
        
        schema_fields: Dict[str, Dict[str, Any]] = {}
        
        for record in data:
            for field_name, value in record.items():
                if field_name not in schema_fields:
                    schema_fields[field_name] = {
                        "type": self._infer_type(value),
                        "required": False,
                        "nullable": value is None
                    }
                else:
                    if value is None:
                        schema_fields[field_name]["nullable"] = True
        
        total_records = len(data)
        field_counts: Dict[str, int] = {}   # <-- thêm type annotation
        
        for record in data:
            for field_name in record.keys():
                field_counts[field_name] = field_counts.get(field_name, 0) + 1
        
        for field_name, count in field_counts.items():
            if count == total_records:
                schema_fields[field_name]["required"] = True
        
        return {
            "fields": schema_fields,
            "strict_mode": False,
            "allow_extra_fields": True
        }
    
    def _infer_type(self, value: Any) -> str:
        if value is None:
            return "string"
        elif isinstance(value, bool):
            return "boolean"
        elif isinstance(value, int):
            return "integer"
        elif isinstance(value, float):
            return "float"
        elif isinstance(value, list):
            return "list"
        elif isinstance(value, dict):
            return "dict"
        else:
            return "string"
    
    async def validate_json_schema(self, data: List[Dict[str, Any]], json_schema: str) -> ValidationResult:
        """Now async (để dùng await self.validate)"""
        try:
            schema = json.loads(json_schema)
            return await self.validate(data, self._convert_json_schema(schema))
        except json.JSONDecodeError as e:
            return ValidationResult(
                is_valid=False,
                errors=[f"Invalid JSON Schema: {str(e)}"],
                warnings=[],
                metrics={}
            )
    
    def _convert_json_schema(self, json_schema: Dict[str, Any]) -> Dict[str, Any]:
        schema_fields: Dict[str, Dict[str, Any]] = {}
        
        properties = json_schema.get("properties", {})
        required_fields = set(json_schema.get("required", []))
        
        for field_name, field_def in properties.items():
            field_type = field_def.get("type", "string")
            
            schema_fields[field_name] = {
                "type": field_type,
                "required": field_name in required_fields,
                "nullable": field_def.get("nullable", True)
            }
            
            if "minimum" in field_def:
                schema_fields[field_name]["minimum"] = field_def["minimum"]
            if "maximum" in field_def:
                schema_fields[field_name]["maximum"] = field_def["maximum"]
            if "minLength" in field_def:
                schema_fields[field_name]["min_length"] = field_def["minLength"]
            if "maxLength" in field_def:
                schema_fields[field_name]["max_length"] = field_def["maxLength"]
            if "enum" in field_def:
                schema_fields[field_name]["choices"] = field_def["enum"]
        
        return {
            "fields": schema_fields,
            "strict_mode": json_schema.get("additionalProperties", True) is False,
            "allow_extra_fields": json_schema.get("additionalProperties", True) is not False
        }
