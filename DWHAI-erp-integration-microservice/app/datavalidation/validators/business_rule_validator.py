# app/datavalidation/validators/business_rule_validator.py
import re
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional, cast

from app.datavalidation.validation_result import ValidationResult  # type: ignore


class BusinessRuleValidator:
    """Validates business logic rules and constraints"""

    def __init__(self) -> None:
        self.custom_rules: Dict[str, Callable[[Dict[str, Any], int], bool]] = {}

    async def validate(self, data: List[Dict[str, Any]], rules: Dict[str, Any]) -> ValidationResult:
        errors: List[str] = []
        warnings: List[str] = []
        metrics: Dict[str, Any] = {}

        if not data:
            warnings.append("No data provided for business rule validation")
            return ValidationResult(
                is_valid=True,
                errors=errors,
                warnings=warnings,
                metrics={"total_records": 0, "rules_checked": 0}
            )

        rules_checked = 0

        # Validate conditional rules
        conditional_rules: List[Dict[str, Any]] = rules.get("conditional_rules", [])
        rules_checked += len(conditional_rules)
        self._validate_conditional_rules(data, conditional_rules, errors)

        # Validate cross-field relationships
        relationship_rules: List[Dict[str, Any]] = rules.get("relationship_rules", [])
        rules_checked += len(relationship_rules)
        self._validate_relationship_rules(data, relationship_rules, errors)

        # Validate format patterns
        format_rules: Dict[str, Dict[str, str]] = rules.get("format_rules", {})
        rules_checked += len(format_rules)
        self._validate_format_rules(data, format_rules, errors)

        # Validate date/time rules
        date_rules: Dict[str, Dict[str, Any]] = rules.get("date_rules", {})
        rules_checked += len(date_rules)
        self._validate_date_rules(data, date_rules, errors)

        # Validate custom business logic
        custom_rules: List[Dict[str, Any]] = rules.get("custom_rules", [])
        rules_checked += len(custom_rules)
        self._validate_custom_rules(data, custom_rules, errors, warnings)

        # Validate lookup/reference integrity
        lookup_rules: Dict[str, Dict[str, Any]] = rules.get("lookup_rules", {})
        rules_checked += len(lookup_rules)
        self._validate_lookup_rules(data, lookup_rules, errors, warnings)

        metrics = self._calculate_metrics(data, errors, warnings, rules_checked)

        return ValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            metrics=metrics
        )

    def _validate_conditional_rules(
        self,
        data: List[Dict[str, Any]],
        conditional_rules: List[Dict[str, Any]],
        errors: List[str]
    ) -> None:
        for record_idx, record in enumerate(data):
            for rule in conditional_rules:
                condition_field = cast(Optional[str], rule.get("condition_field"))
                required_field = cast(Optional[str], rule.get("required_field"))

                if not condition_field or not required_field:
                    continue

                condition_value: Any = rule.get("condition_value")
                condition_operator: str = cast(str, rule.get("condition_operator", "equals"))
                required_value: Any = rule.get("required_value")
                rule_name: str = cast(str, rule.get("name", f"Conditional rule {conditional_rules.index(rule)}"))

                if self._evaluate_condition(record, condition_field, condition_value, condition_operator):
                    if not self._check_requirement(record, required_field, required_value):
                        errors.append(
                            f"Record {record_idx}: {rule_name} failed - "
                            f"When {condition_field}={condition_value}, {required_field} is required"
                        )

    def _validate_relationship_rules(
        self,
        data: List[Dict[str, Any]],
        relationship_rules: List[Dict[str, Any]],
        errors: List[str]
    ) -> None:
        for record_idx, record in enumerate(data):
            for rule in relationship_rules:
                field1 = cast(Optional[str], rule.get("field1"))
                field2 = cast(Optional[str], rule.get("field2"))
                relationship = cast(Optional[str], rule.get("relationship"))

                if not field1 or not field2 or not relationship:
                    continue

                rule_name: str = cast(str, rule.get("name", f"Relationship rule {relationship_rules.index(rule)}"))

                if field1 in record and field2 in record:
                    value1 = record[field1]
                    value2 = record[field2]

                    if not self._check_relationship(value1, value2, relationship):
                        errors.append(
                            f"Record {record_idx}: {rule_name} failed - "
                            f"{field1} ({value1}) should be {relationship} {field2} ({value2})"
                        )

    def _validate_format_rules(
        self,
        data: List[Dict[str, Any]],
        format_rules: Dict[str, Dict[str, str]],
        errors: List[str]
    ) -> None:
        for record_idx, record in enumerate(data):
            for field, rule_config in format_rules.items():
                if field in record and record[field] is not None:
                    value = str(record[field])
                    pattern = rule_config.get("pattern")
                    rule_name = rule_config.get("name", f"Format rule for {field}")

                    if pattern and not re.match(pattern, value):
                        errors.append(
                            f"Record {record_idx}: {rule_name} failed - "
                            f"Field '{field}' value '{value}' doesn't match required pattern"
                        )

    def _validate_date_rules(
        self,
        data: List[Dict[str, Any]],
        date_rules: Dict[str, Dict[str, Any]],
        errors: List[str]
    ) -> None:
        for record_idx, record in enumerate(data):
            for field, rule_config in date_rules.items():
                if field in record and record[field] is not None:
                    date_value = self._parse_date(record[field])
                    if date_value is None:
                        continue

                    if rule_config.get("must_be_future") and date_value <= datetime.now().date():
                        errors.append(f"Record {record_idx}: Field '{field}' must be a future date")

                    if rule_config.get("must_be_past") and date_value >= datetime.now().date():
                        errors.append(f"Record {record_idx}: Field '{field}' must be a past date")

                    min_date = self._parse_date(rule_config.get("min_date"))
                    max_date = self._parse_date(rule_config.get("max_date"))

                    if min_date and date_value < min_date:
                        errors.append(f"Record {record_idx}: Field '{field}' is before minimum date {min_date}")

                    if max_date and date_value > max_date:
                        errors.append(f"Record {record_idx}: Field '{field}' is after maximum date {max_date}")

    def _validate_custom_rules(
        self,
        data: List[Dict[str, Any]],
        custom_rules: List[Dict[str, Any]],
        errors: List[str],
        warnings: List[str]
    ) -> None:
        for record_idx, record in enumerate(data):
            for rule in custom_rules:
                rule_name: str = cast(str, rule.get("name", f"Custom rule {custom_rules.index(rule)}"))
                rule_function = rule.get("function")
                severity: str = cast(str, rule.get("severity", "error"))

                if rule_function and callable(rule_function):
                    try:
                        result = rule_function(record, record_idx)
                        if not result:
                            message = f"Record {record_idx}: {rule_name} failed"
                            if severity == "warning":
                                warnings.append(message)
                            else:
                                errors.append(message)
                    except Exception as e:
                        errors.append(f"Record {record_idx}: Error executing {rule_name}: {str(e)}")
                elif rule_name in self.custom_rules:
                    try:
                        result = self.custom_rules[rule_name](record, record_idx)
                        if not result:
                            message = f"Record {record_idx}: {rule_name} failed"
                            if severity == "warning":
                                warnings.append(message)
                            else:
                                errors.append(message)
                    except Exception as e:
                        errors.append(f"Record {record_idx}: Error executing {rule_name}: {str(e)}")

    def _validate_lookup_rules(
        self,
        data: List[Dict[str, Any]],
        lookup_rules: Dict[str, Dict[str, Any]],
        errors: List[str],
        warnings: List[str]
    ) -> None:
        for record_idx, record in enumerate(data):
            for field, rule_config in lookup_rules.items():
                if field in record and record[field] is not None:
                    value = record[field]
                    valid_values = rule_config.get("valid_values", [])
                    case_sensitive: bool = bool(rule_config.get("case_sensitive", True))
                    severity: str = cast(str, rule_config.get("severity", "error"))

                    if valid_values:
                        if case_sensitive:
                            is_valid = value in valid_values
                        else:
                            is_valid = str(value).lower() in [str(v).lower() for v in valid_values]

                        if not is_valid:
                            message = f"Record {record_idx}: Field '{field}' value '{value}' not in valid list"
                            if severity == "warning":
                                warnings.append(message)
                            else:
                                errors.append(message)

    def _evaluate_condition(
        self,
        record: Dict[str, Any],
        field: str,
        value: Any,
        operator: str
    ) -> bool:
        if field not in record:
            return False

        record_value = record[field]

        if operator == "equals":
            return record_value == value
        elif operator == "not_equals":
            return record_value != value
        elif operator == "greater_than":
            return record_value > value
        elif operator == "less_than":
            return record_value < value
        elif operator == "greater_equal":
            return record_value >= value
        elif operator == "less_equal":
            return record_value <= value
        elif operator == "contains":
            return value in str(record_value)
        elif operator == "not_contains":
            return value not in str(record_value)

        return False

    def _check_requirement(
        self,
        record: Dict[str, Any],
        field: str,
        required_value: Optional[Any] = None
    ) -> bool:
        if field not in record:
            return False

        value = record[field]
        if value is None or (isinstance(value, str) and value.strip() == ""):
            return False

        if required_value is not None:
            return value == required_value

        return True

    def _check_relationship(self, value1: Any, value2: Any, relationship: str) -> bool:
        try:
            if relationship == "greater_than":
                return value1 > value2
            elif relationship == "less_than":
                return value1 < value2
            elif relationship == "greater_equal":
                return value1 >= value2
            elif relationship == "less_equal":
                return value1 <= value2
            elif relationship == "equals":
                return value1 == value2
            elif relationship == "not_equals":
                return value1 != value2
        except (TypeError, ValueError):
            return False

        return False

    def _parse_date(self, date_value: Any) -> Optional[date]:
        if isinstance(date_value, date):
            return date_value
        elif isinstance(date_value, datetime):
            return date_value.date()
        elif isinstance(date_value, str):
            formats = ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y-%m-%d %H:%M:%S"]
            for fmt in formats:
                try:
                    return datetime.strptime(date_value, fmt).date()
                except ValueError:
                    continue

        return None

    def _calculate_metrics(
        self,
        data: List[Dict[str, Any]],
        errors: List[str],
        warnings: List[str],
        rules_checked: int
    ) -> Dict[str, Any]:
        total_records = len(data)
        return {
            "total_records": total_records,
            "rules_checked": rules_checked,
            "total_errors": len(errors),
            "total_warnings": len(warnings),
            "error_rate": round(len(errors) / total_records, 4) if total_records > 0 else 0,
            "warning_rate": round(len(warnings) / total_records, 4) if total_records > 0 else 0,
            "compliance_rate": round(1 - (len(errors) / total_records), 4) if total_records > 0 else 1
        }

    def register_custom_rule(self, name: str, rule_function: Callable[[Dict[str, Any], int], bool]) -> None:
        self.custom_rules[name] = rule_function

    def unregister_custom_rule(self, name: str) -> None:
        if name in self.custom_rules:
            del self.custom_rules[name]
