from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List

from app.core.logger import get_logger
from app.datavalidation.validators.business_rule_validator import BusinessRuleValidator
from app.datavalidation.validators.data_quality_validator import DataQualityValidator
from app.datavalidation.validators.schema_validator import SchemaValidator


@dataclass
class ValidationResult:
    is_valid: bool
    errors: List[str]
    warnings: List[str]
    metrics: Dict[str, Any]


class DataQualityEngine:
    def __init__(self):
        self.logger = get_logger(self.__class__.__name__)
        self.validators = {
            "data_quality": DataQualityValidator(),
            "business_rules": BusinessRuleValidator(),
            "schema": SchemaValidator()
        }
    
    async def validate(self, data: List[Dict[str, Any]], rules: Dict[str, Any]) -> ValidationResult:
        """Run comprehensive data validation"""
        all_errors: List[str] = []
        all_warnings: List[str] = []
        metrics: Dict[str, Any] = {
            "total_records": len(data),
            "validation_start": datetime.now(timezone.utc),
            "validator_results": {}
        }
        
        try:
            # Run each validator
            for validator_name, validator in self.validators.items():
                validator_rules = rules.get(validator_name, {})
                
                if validator_rules:
                    self.logger.info(f"Running {validator_name} validation")
                    result = await validator.validate(data, validator_rules)
                    
                    all_errors.extend(result.errors)
                    all_warnings.extend(result.warnings)
                    metrics["validator_results"][validator_name] = result.metrics
            
            metrics["validation_end"] = datetime.now(timezone.utc)
            metrics["total_errors"] = len(all_errors)
            metrics["total_warnings"] = len(all_warnings)
            
            is_valid = len(all_errors) == 0
            
            return ValidationResult(
                is_valid=is_valid,
                errors=all_errors,
                warnings=all_warnings,
                metrics=metrics
            )
            
        except Exception as e:
            self.logger.error(f"Validation engine failed: {str(e)}")
            return ValidationResult(
                is_valid=False,
                errors=[f"Validation engine error: {str(e)}"],
                warnings=[],
                metrics=metrics
            )
