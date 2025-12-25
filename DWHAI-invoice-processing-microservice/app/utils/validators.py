"""
Data Validation Module for Invoice Processing Service

Enhanced with better error handling, logging, and microservice patterns.
Provides comprehensive validation for all data types used in the system.
"""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Set, Union
from uuid import UUID

from app.utils.exceptions import APIValidationError, ErrorCollector
from app.utils.logging import get_logger

# Get logger for this module
logger = get_logger(__name__)

# Constants
MAX_INVOICE_NUMBER_LENGTH = 20
MAX_VENDOR_CODE_LENGTH = 10
MAX_PO_NUMBER_LENGTH = 10
MAX_MATERIAL_CODE_LENGTH = 40
MAX_PLANT_CODE_LENGTH = 4
MAX_COMPANY_CODE_LENGTH = 4
MAX_COST_CENTER_LENGTH = 10
MAX_GL_ACCOUNT_LENGTH = 10
MAX_TAX_CODE_LENGTH = 2
MAX_DOC_TYPE_LENGTH = 4

# Regex patterns
ALPHANUMERIC_PATTERN = re.compile(r'^[A-Za-z0-9]+$')
INVOICE_NUMBER_PATTERN = re.compile(r'^[A-Za-z0-9\-_/\.]+$')
MATERIAL_CODE_PATTERN = re.compile(r'^[A-Z0-9\-_\.]+$')
NUMERIC_PATTERN = re.compile(r'^[0-9]+$')
CURRENCY_CODE_PATTERN = re.compile(r'^[A-Z]{3}$')

# Common currencies (ISO 4217)
COMMON_CURRENCIES: Set[str] = {
    'USD', 'EUR', 'GBP', 'JPY', 'CAD', 'AUD', 'CHF', 'CNY', 'SEK', 'NZD',
    'MXN', 'SGD', 'HKD', 'NOK', 'KRW', 'TRY', 'RUB', 'INR', 'BRL', 'ZAR',
    'VND', 'THB', 'MYR', 'IDR', 'PHP', 'PLN', 'CZK', 'HUF', 'DKK'
}

# Valid SAP document types
VALID_SAP_DOC_TYPES: Set[str] = {
    'RE', 'KR', 'SA', 'AB', 'DR', 'DG', 'DZ', 'KA', 'KG', 'KN', 'KZ'
}

# Date formats for parsing
DATE_FORMATS = [
    '%Y-%m-%d',      # ISO format
    '%d/%m/%Y',      # DD/MM/YYYY
    '%m/%d/%Y',      # MM/DD/YYYY  
    '%d.%m.%Y',      # DD.MM.YYYY
    '%Y%m%d',        # YYYYMMDD
    '%d-%m-%Y',      # DD-MM-YYYY
    '%m-%d-%Y'       # MM-DD-YYYY
]


class ValidationError(APIValidationError):
    """Enhanced validation error with field-specific information"""
    
    def __init__(
        self, 
        field: str, 
        message: str, 
        value: Any = None,
        validation_type: str = "format",
        **kwargs
    ):
        field_errors={field: [message]}, 
        details = {
            "field": field,
            "value": str(value) if value is not None else None,
            "validation_type": validation_type
        }
        
        super().__init__(
            message=f"Validation error for field '{field}': {message}",
            field_errors={field: [message]},
            details=details,
            error_code="FIELD_VALIDATION_ERROR",
            **kwargs
        )
        
        self.field = field
        self.validation_type = validation_type


class BaseValidator:
    """Base validator class with common functionality"""
    
    @staticmethod
    def _clean_string(value: Any) -> str:
        """Clean and normalize string input"""
        if value is None:
            return ""
        return str(value).strip()
    
    @staticmethod
    def _validate_required(value: Any, field_name: str) -> None:
        """Validate that a required field is present and not empty"""
        if value is None:
            raise ValidationError(field_name, f"{field_name} cannot be None")
        
        if isinstance(value, str) and not value.strip():
            raise ValidationError(field_name, f"{field_name} cannot be empty")
    
    @staticmethod
    def _validate_length(value: str, max_length: int, field_name: str) -> None:
        """Validate string length"""
        if len(value) > max_length:
            raise ValidationError(
                field_name, 
                f"{field_name} cannot exceed {max_length} characters",
                value=value
            )
    
    @staticmethod
    def _validate_pattern(value: str, pattern: re.Pattern, field_name: str, description: str) -> None:
        """Validate string against regex pattern"""
        if not pattern.match(value):
            raise ValidationError(
                field_name,
                f"{field_name} {description}",
                value=value
            )


class InvoiceDataValidator(BaseValidator):
    """Validator for invoice-specific data"""
    
    @classmethod
    def validate_invoice_number(cls, invoice_number: str) -> str:
        """Validate and normalize invoice number"""
        try:
            cls._validate_required(invoice_number, "invoice_number")
            cleaned = cls._clean_string(invoice_number)
            cls._validate_length(cleaned, MAX_INVOICE_NUMBER_LENGTH, "invoice_number")
            cls._validate_pattern(
                cleaned, 
                INVOICE_NUMBER_PATTERN, 
                "invoice_number",
                "contains invalid characters. Only alphanumeric, hyphens, underscores, slashes, and dots allowed"
            )
            
            logger.debug(f"Validated invoice number: {cleaned}")
            return cleaned
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating invoice number: {e}")
            raise ValidationError(
                "invoice_number", 
                f"Failed to validate invoice number: {str(e)}"
            )
    
    @classmethod
    def validate_vendor_code(cls, vendor_code: str) -> str:
        """Validate and normalize vendor code for SAP"""
        try:
            cls._validate_required(vendor_code, "vendor_code")
            cleaned = cls._clean_string(vendor_code).upper()
            cls._validate_length(cleaned, MAX_VENDOR_CODE_LENGTH, "vendor_code")
            cls._validate_pattern(
                cleaned, 
                ALPHANUMERIC_PATTERN, 
                "vendor_code",
                "must be alphanumeric"
            )
            
            logger.debug(f"Validated vendor code: {cleaned}")
            return cleaned
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating vendor code: {e}")
            raise ValidationError(
                "vendor_code", 
                f"Failed to validate vendor code: {str(e)}"
            )
    
    @classmethod
    def validate_amount(
        cls, 
        amount: Union[Decimal, float, str], 
        field_name: str = "amount",
        allow_negative: bool = False,
        min_value: Optional[Decimal] = None,
        max_value: Optional[Decimal] = None
    ) -> Decimal:
        """Validate monetary amount with enhanced options"""
        try:
            cls._validate_required(amount, field_name)
            
            # Convert to Decimal
            if isinstance(amount, str):
                # Remove currency symbols and whitespace
                cleaned_amount = re.sub(r'[^\d\.\-\+]', '', amount.strip())
                if not cleaned_amount:
                    raise ValidationError(field_name, f"Invalid {field_name} format")
                decimal_amount = Decimal(cleaned_amount)
            else:
                decimal_amount = Decimal(str(amount))
            
            # Validate range
            min_val = min_value or (Decimal('-999999999.99') if allow_negative else Decimal('0'))
            max_val = max_value or Decimal('999999999.99')
            
            if decimal_amount < min_val:
                raise ValidationError(field_name, f"{field_name} is below minimum value ({min_val})")
            
            if decimal_amount > max_val:
                raise ValidationError(field_name, f"{field_name} exceeds maximum value ({max_val})")
            
            # Check decimal places (max 4 for flexibility)
            if int(decimal_amount.as_tuple().exponent) < -4:
                raise ValidationError(field_name, f"{field_name} cannot have more than 4 decimal places")
            
            # Quantize to 2 decimal places for monetary amounts
            result = decimal_amount.quantize(Decimal('0.01'))
            logger.debug(f"Validated {field_name}: {result}")
            return result
            
        except InvalidOperation:
            raise ValidationError(field_name, f"Invalid {field_name} format")
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating {field_name}: {e}")
            raise ValidationError(field_name, f"Failed to validate {field_name}: {str(e)}")
    
    @classmethod
    def validate_quantity(cls, quantity: Union[Decimal, float, str]) -> Decimal:
        """Validate quantity values"""
        try:
            cls._validate_required(quantity, "quantity")
            
            if isinstance(quantity, str):
                cleaned_quantity = re.sub(r'[^\d\.\-\+]', '', quantity.strip())
                if not cleaned_quantity:
                    raise ValidationError("quantity", "Invalid quantity format")
                decimal_quantity = Decimal(cleaned_quantity)
            else:
                decimal_quantity = Decimal(str(quantity))
            
            if decimal_quantity < 0:
                raise ValidationError("quantity", "Quantity cannot be negative")
            
            if decimal_quantity > Decimal('9999999.9999'):
                raise ValidationError("quantity", "Quantity is too large")
            
            result = decimal_quantity.quantize(Decimal('0.0001'))
            logger.debug(f"Validated quantity: {result}")
            return result
            
        except InvalidOperation:
            raise ValidationError("quantity", "Invalid quantity format")
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating quantity: {e}")
            raise ValidationError("quantity", f"Failed to validate quantity: {str(e)}")
    
    @classmethod
    def validate_date(
        cls, 
        date_value: Union[str, date, datetime], 
        field_name: str = "date",
        allow_future: bool = True,
        allow_past: bool = True
    ) -> date:
        """Validate date values with enhanced options"""
        try:
            cls._validate_required(date_value, field_name)
            
            parsed_date = None
            
            if isinstance(date_value, datetime):
                parsed_date = date_value.date()
            elif isinstance(date_value, date):
                parsed_date = date_value
            elif isinstance(date_value, str):
                date_str = date_value.strip()
                
                # Try parsing with different formats
                for fmt in DATE_FORMATS:
                    try:
                        parsed_date = datetime.strptime(date_str, fmt).date()
                        break
                    except ValueError:
                        continue
                
                if parsed_date is None:
                    raise ValidationError(
                        field_name, 
                        f"Invalid {field_name} format. Expected formats: YYYY-MM-DD, DD/MM/YYYY, MM/DD/YYYY, DD.MM.YYYY, YYYYMMDD"
                    )
            else:
                raise ValidationError(field_name, f"Invalid {field_name} type")
            
            # Validate date range if specified
            today = date.today()
            if not allow_future and parsed_date > today:
                raise ValidationError(field_name, f"{field_name} cannot be in the future")
            
            if not allow_past and parsed_date < today:
                raise ValidationError(field_name, f"{field_name} cannot be in the past")
            
            logger.debug(f"Validated {field_name}: {parsed_date}")
            return parsed_date
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating {field_name}: {e}")
            raise ValidationError(field_name, f"Failed to validate {field_name}: {str(e)}")
    
    @classmethod
    def validate_currency_code(cls, currency_code: str) -> str:
        """Validate currency code (ISO 4217)"""
        try:
            cls._validate_required(currency_code, "currency_code")
            cleaned = cls._clean_string(currency_code).upper()
            
            if len(cleaned) != 3:
                raise ValidationError("currency_code", "Currency code must be 3 characters")
            
            cls._validate_pattern(
                cleaned, 
                CURRENCY_CODE_PATTERN, 
                "currency_code",
                "must be 3 uppercase letters"
            )
            
            # Log warning for uncommon currencies
            if cleaned not in COMMON_CURRENCIES:
                logger.warning(f"Using uncommon currency code: {cleaned}")
            
            logger.debug(f"Validated currency code: {cleaned}")
            return cleaned
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating currency code: {e}")
            raise ValidationError(
                "currency_code", 
                f"Failed to validate currency code: {str(e)}"
            )


class PurchaseOrderValidator(BaseValidator):
    """Validator for purchase order data"""
    
    @classmethod
    def validate_po_number(cls, po_number: str) -> str:
        """Validate and normalize PO number for SAP"""
        try:
            cls._validate_required(po_number, "po_number")
            cleaned = cls._clean_string(po_number)
            cls._validate_length(cleaned, MAX_PO_NUMBER_LENGTH, "po_number")
            cls._validate_pattern(
                cleaned, 
                NUMERIC_PATTERN, 
                "po_number",
                "must be numeric"
            )
            
            # Pad with leading zeros for SAP
            result = cleaned.zfill(10)
            logger.debug(f"Validated PO number: {result}")
            return result
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating PO number: {e}")
            raise ValidationError("po_number", f"Failed to validate PO number: {str(e)}")
    
    @classmethod
    def validate_po_item(cls, po_item: Union[str, int]) -> str:
        """Validate PO line item number"""
        try:
            cls._validate_required(po_item, "po_item")
            
            item_number = int(po_item)
            if item_number <= 0 or item_number > 99999:
                raise ValidationError("po_item", "PO item must be between 1 and 99999")
            
            # Pad to 5 digits for SAP
            result = str(item_number).zfill(5)
            logger.debug(f"Validated PO item: {result}")
            return result
            
        except (ValueError, TypeError):
            raise ValidationError("po_item", "PO item must be a valid number")
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating PO item: {e}")
            raise ValidationError("po_item", f"Failed to validate PO item: {str(e)}")
    
    @classmethod
    def validate_material_code(cls, material_code: str) -> str:
        """Validate material/product code"""
        try:
            cls._validate_required(material_code, "material_code")
            cleaned = cls._clean_string(material_code).upper()
            cls._validate_length(cleaned, MAX_MATERIAL_CODE_LENGTH, "material_code")
            cls._validate_pattern(
                cleaned, 
                MATERIAL_CODE_PATTERN, 
                "material_code",
                "contains invalid characters"
            )
            
            logger.debug(f"Validated material code: {cleaned}")
            return cleaned
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating material code: {e}")
            raise ValidationError(
                "material_code", 
                f"Failed to validate material code: {str(e)}"
            )
    
    @classmethod
    def validate_plant_code(cls, plant_code: str) -> str:
        """Validate plant code for SAP"""
        try:
            cls._validate_required(plant_code, "plant_code")
            cleaned = cls._clean_string(plant_code).upper()
            cls._validate_length(cleaned, MAX_PLANT_CODE_LENGTH, "plant_code")
            cls._validate_pattern(
                cleaned, 
                ALPHANUMERIC_PATTERN, 
                "plant_code",
                "must be alphanumeric"
            )
            
            logger.debug(f"Validated plant code: {cleaned}")
            return cleaned
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating plant code: {e}")
            raise ValidationError("plant_code", f"Failed to validate plant code: {str(e)}")


class SAPDataValidator(BaseValidator):
    """Validator for SAP-specific data formats"""
    
    @classmethod
    def validate_company_code(cls, company_code: str) -> str:
        """Validate SAP company code"""
        try:
            cls._validate_required(company_code, "company_code")
            cleaned = cls._clean_string(company_code).upper()
            cls._validate_length(cleaned, MAX_COMPANY_CODE_LENGTH, "company_code")
            cls._validate_pattern(
                cleaned, 
                ALPHANUMERIC_PATTERN, 
                "company_code",
                "must be alphanumeric"
            )
            
            logger.debug(f"Validated company code: {cleaned}")
            return cleaned
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating company code: {e}")
            raise ValidationError(
                "company_code", 
                f"Failed to validate company code: {str(e)}"
            )
    
    @classmethod
    def validate_document_type(cls, doc_type: str) -> str:
        """Validate SAP document type"""
        try:
            cls._validate_required(doc_type, "document_type")
            cleaned = cls._clean_string(doc_type).upper()
            cls._validate_length(cleaned, MAX_DOC_TYPE_LENGTH, "document_type")
            
            # Log warning for unknown document types but allow them
            if cleaned not in VALID_SAP_DOC_TYPES:
                logger.warning(f"Using unknown SAP document type: {cleaned}")
            
            logger.debug(f"Validated document type: {cleaned}")
            return cleaned
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating document type: {e}")
            raise ValidationError(
                "document_type", 
                f"Failed to validate document type: {str(e)}"
            )
    
    @classmethod
    def validate_gl_account(cls, gl_account: str) -> str:
        """Validate GL account number"""
        try:
            cls._validate_required(gl_account, "gl_account")
            cleaned = cls._clean_string(gl_account)
            cls._validate_length(cleaned, MAX_GL_ACCOUNT_LENGTH, "gl_account")
            cls._validate_pattern(
                cleaned, 
                NUMERIC_PATTERN, 
                "gl_account",
                "must be numeric"
            )
            
            # Pad with leading zeros for SAP
            result = cleaned.zfill(10)
            logger.debug(f"Validated GL account: {result}")
            return result
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating GL account: {e}")
            raise ValidationError("gl_account", f"Failed to validate GL account: {str(e)}")
    
    @classmethod
    def validate_cost_center(cls, cost_center: str) -> str:
        """Validate cost center"""
        try:
            cls._validate_required(cost_center, "cost_center")
            cleaned = cls._clean_string(cost_center).upper()
            cls._validate_length(cleaned, MAX_COST_CENTER_LENGTH, "cost_center")
            cls._validate_pattern(
                cleaned, 
                ALPHANUMERIC_PATTERN, 
                "cost_center",
                "must be alphanumeric"
            )
            
            logger.debug(f"Validated cost center: {cleaned}")
            return cleaned
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating cost center: {e}")
            raise ValidationError("cost_center", f"Failed to validate cost center: {str(e)}")
    
    @classmethod
    def validate_tax_code(cls, tax_code: Optional[str]) -> str:
        """Validate tax code (optional field)"""
        try:
            if not tax_code:
                return ""  # Tax code can be empty
            
            cleaned = cls._clean_string(tax_code).upper()
            cls._validate_length(cleaned, MAX_TAX_CODE_LENGTH, "tax_code")
            cls._validate_pattern(
                cleaned, 
                ALPHANUMERIC_PATTERN, 
                "tax_code",
                "must be alphanumeric"
            )
            
            logger.debug(f"Validated tax code: {cleaned}")
            return cleaned
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating tax code: {e}")
            raise ValidationError("tax_code", f"Failed to validate tax code: {str(e)}")


class BusinessRuleValidator(BaseValidator):
    """Validator for business rules and matching logic"""
    
    @classmethod
    def validate_tolerance_percentage(
        cls, 
        tolerance: Union[float, Decimal, str],
        min_value: float = 0.0,
        max_value: float = 100.0
    ) -> Decimal:
        """Validate tolerance percentage"""
        try:
            if isinstance(tolerance, str):
                tolerance_decimal = Decimal(tolerance.strip())
            else:
                tolerance_decimal = Decimal(str(tolerance))
            
            if tolerance_decimal < Decimal(str(min_value)):
                raise ValidationError("tolerance", f"Tolerance cannot be less than {min_value}%")
            
            if tolerance_decimal > Decimal(str(max_value)):
                raise ValidationError("tolerance", f"Tolerance cannot exceed {max_value}%")
            
            result = tolerance_decimal.quantize(Decimal('0.01'))
            logger.debug(f"Validated tolerance percentage: {result}%")
            return result
            
        except (InvalidOperation, ValueError):
            raise ValidationError("tolerance", "Invalid tolerance format")
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating tolerance percentage: {e}")
            raise ValidationError("tolerance", f"Failed to validate tolerance: {str(e)}")
    
    @classmethod
    def validate_tolerance_amount(cls, tolerance: Union[Decimal, float, str]) -> Decimal:
        """Validate tolerance amount"""
        try:
            if isinstance(tolerance, str):
                tolerance_decimal = Decimal(tolerance.strip())
            else:
                tolerance_decimal = Decimal(str(tolerance))
            
            if tolerance_decimal < 0:
                raise ValidationError("tolerance_amount", "Tolerance amount cannot be negative")
            
            if tolerance_decimal > Decimal('999999.99'):
                raise ValidationError("tolerance_amount", "Tolerance amount is too large")
            
            result = tolerance_decimal.quantize(Decimal('0.01'))
            logger.debug(f"Validated tolerance amount: {result}")
            return result
            
        except (InvalidOperation, ValueError):
            raise ValidationError("tolerance_amount", "Invalid tolerance amount format")
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating tolerance amount: {e}")
            raise ValidationError(
                "tolerance_amount", 
                f"Failed to validate tolerance amount: {str(e)}"
            )
    
    @classmethod
    def validate_matching_priority(cls, priority: Union[int, str]) -> int:
        """Validate matching rule priority"""
        try:
            priority_int = int(priority)
            
            if priority_int < 1 or priority_int > 10:
                raise ValidationError("priority", "Priority must be between 1 and 10")
            
            logger.debug(f"Validated matching priority: {priority_int}")
            return priority_int
            
        except (ValueError, TypeError):
            raise ValidationError("priority", "Priority must be a valid integer")
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating priority: {e}")
            raise ValidationError("priority", f"Failed to validate priority: {str(e)}")
    
    @classmethod
    def validate_matching_score_threshold(
        cls, 
        threshold: Union[float, Decimal, str]
    ) -> Decimal:
        """Validate matching score threshold"""
        try:
            if isinstance(threshold, str):
                threshold_decimal = Decimal(threshold.strip())
            else:
                threshold_decimal = Decimal(str(threshold))
            
            if threshold_decimal < 0 or threshold_decimal > 100:
                raise ValidationError(
                    "score_threshold", 
                    "Score threshold must be between 0 and 100"
                )
            
            result = threshold_decimal.quantize(Decimal('0.01'))
            logger.debug(f"Validated score threshold: {result}")
            return result
            
        except (InvalidOperation, ValueError):
            raise ValidationError("score_threshold", "Invalid score threshold format")
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating score threshold: {e}")
            raise ValidationError(
                "score_threshold", 
                f"Failed to validate score threshold: {str(e)}"
            )

    @classmethod
    def validate_rule_code(cls, rule_code: Union[str, None]) -> str:
        """Validate business rule code"""
        try:
            if rule_code is None:
                raise ValidationError("rule_code", "Rule code cannot be empty")
            
            if isinstance(rule_code, str):
                rule_code = rule_code.strip()
            else:
                rule_code = str(rule_code).strip()
            
            if not rule_code:
                raise ValidationError("rule_code", "Rule code cannot be empty")
            
            # Check length constraints
            if len(rule_code) < 3:
                raise ValidationError("rule_code", "Rule code must be at least 3 characters long")
            
            if len(rule_code) > 50:
                raise ValidationError("rule_code", "Rule code cannot exceed 50 characters")
            
            # Check format - alphanumeric with underscores and hyphens allowed
            import re
            if not re.match(r'^[A-Za-z0-9_-]+$', rule_code):
                raise ValidationError(
                    "rule_code", 
                    "Rule code can only contain letters, numbers, underscores, and hyphens"
                )
            
            # Must start with a letter
            if not rule_code[0].isalpha():
                raise ValidationError("rule_code", "Rule code must start with a letter")
            
            # Convert to uppercase for consistency
            result = rule_code.upper()
            logger.debug(f"Validated rule code: {result}")
            return result
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating rule code: {e}")
            raise ValidationError("rule_code", f"Failed to validate rule code: {str(e)}")
    
class DataIntegrityValidator(BaseValidator):
    """Validator for data integrity checks"""
    
    @classmethod
    def validate_required_fields(
        cls, 
        data: Dict[str, Any], 
        required_fields: List[str]
    ) -> bool:
        """Validate that all required fields are present and not None/empty"""
        missing_fields = []
        
        for field in required_fields:
            if field not in data:
                missing_fields.append(field)
            elif data[field] is None:
                missing_fields.append(field)
            elif isinstance(data[field], str) and not data[field].strip():
                missing_fields.append(field)
        
        if missing_fields:
            raise ValidationError(
                "required_fields", 
                f"Missing required fields: {', '.join(missing_fields)}"
            )
        
        logger.debug(f"All required fields present: {required_fields}")
        return True
    
    @classmethod
    def validate_uuid(cls, uuid_value: Union[str, UUID], field_name: str = "uuid") -> UUID:
        """Validate UUID format"""
        try:
            cls._validate_required(uuid_value, field_name)
            
            if isinstance(uuid_value, UUID):
                return uuid_value
            
            result = UUID(str(uuid_value).strip())
            logger.debug(f"Validated {field_name}: {result}")
            return result
            
        except (ValueError, AttributeError):
            raise ValidationError(field_name, f"Invalid {field_name} format")
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating {field_name}: {e}")
            raise ValidationError(field_name, f"Failed to validate {field_name}: {str(e)}")
    
    @classmethod
    def validate_status_transition(
        cls, 
        current_status: str, 
        new_status: str, 
        valid_transitions: Dict[str, List[str]],
        entity_type: str = "entity"
    ) -> bool:
        """Validate status transition is allowed"""
        try:
            if current_status not in valid_transitions:
                raise ValidationError(
                    "status_transition", 
                    f"Unknown current status: {current_status}",
                    validation_type="business_rule"
                )
            
            if new_status not in valid_transitions[current_status]:
                raise ValidationError(
                    "status_transition", 
                    f"Invalid {entity_type} status transition from {current_status} to {new_status}",
                    validation_type="business_rule"
                )
            
            logger.debug(f"Validated status transition: {current_status} -> {new_status}")
            return True
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating status transition: {e}")
            raise ValidationError(
                "status_transition", 
                f"Failed to validate status transition: {str(e)}"
            )
    
    @classmethod
    def validate_line_item_consistency(
        cls, 
        invoice_total: Decimal, 
        line_items: List[Dict[str, Any]],
        tolerance: Decimal = Decimal('0.01')
    ) -> bool:
        """Validate that line items sum equals invoice total"""
        try:
            line_total = sum(
                Decimal(str(item.get('amount', 0))) 
                for item in line_items
            )
            
            difference = abs(invoice_total - line_total)
            if difference > tolerance:
                raise ValidationError(
                    "line_item_consistency", 
                    f"Line items total ({line_total}) does not match invoice total ({invoice_total}). Difference: {difference}",
                    validation_type="consistency_check"
                )
            
            logger.debug(
                f"Validated line item consistency: {line_total} vs {invoice_total} "
                f"(diff: {difference})"
            )
            return True
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating line item consistency: {e}")
            raise ValidationError(
                "line_item_consistency", 
                f"Failed to validate line item consistency: {str(e)}"
            )
    
    @classmethod
    def validate_quantity_consistency(
        cls, 
        po_quantity: Decimal, 
        gr_quantity: Optional[Decimal], 
        invoice_quantity: Decimal
    ) -> bool:
        """Validate quantity consistency across PO, GR, and Invoice"""
        try:
            # Invoice quantity should not exceed PO quantity
            if invoice_quantity > po_quantity:
                raise ValidationError(
                    "quantity_consistency", 
                    f"Invoice quantity ({invoice_quantity}) exceeds PO quantity ({po_quantity})",
                    validation_type="consistency_check"
                )
            
            # Invoice quantity should not exceed GR quantity (for 3-way matching)
            if gr_quantity is not None and invoice_quantity > gr_quantity:
                raise ValidationError(
                    "quantity_consistency", 
                    f"Invoice quantity ({invoice_quantity}) exceeds GR quantity ({gr_quantity})",
                    validation_type="consistency_check"
                )
            
            logger.debug(
                f"Validated quantity consistency: Invoice={invoice_quantity}, "
                f"PO={po_quantity}, GR={gr_quantity}"
            )
            return True
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating quantity consistency: {e}")
            raise ValidationError(
                "quantity_consistency", 
                f"Failed to validate quantity consistency: {str(e)}"
            )


class FileValidator(BaseValidator):
    """Validator for file uploads and processing"""
    
    @classmethod
    def validate_file_extension(
        cls, 
        filename: str, 
        allowed_extensions: List[str]
    ) -> str:
        """Validate file extension"""
        try:
            cls._validate_required(filename, "filename")
            cleaned_filename = cls._clean_string(filename)
            
            if '.' not in cleaned_filename:
                raise ValidationError("file_extension", "File must have an extension")
            
            file_extension = cleaned_filename.lower().split('.')[-1]
            allowed_lower = [ext.lower() for ext in allowed_extensions]
            
            if file_extension not in allowed_lower:
                raise ValidationError(
                    "file_extension", 
                    f"File extension '{file_extension}' not allowed. "
                    f"Allowed: {', '.join(allowed_extensions)}"
                )
            
            logger.debug(f"Validated file extension: {file_extension}")
            return cleaned_filename
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating file extension: {e}")
            raise ValidationError(
                "file_extension", 
                f"Failed to validate file extension: {str(e)}"
            )
    
    @classmethod
    def validate_file_size(
        cls, 
        file_size: int, 
        max_size_mb: int = 10
    ) -> bool:
        """Validate file size"""
        try:
            if file_size <= 0:
                raise ValidationError("file_size", "File size must be greater than 0")
            
            max_size_bytes = max_size_mb * 1024 * 1024
            if file_size > max_size_bytes:
                raise ValidationError(
                    "file_size", 
                    f"File size ({file_size:,} bytes) exceeds maximum allowed size ({max_size_mb} MB)"
                )
            
            logger.debug(f"Validated file size: {file_size:,} bytes")
            return True
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating file size: {e}")
            raise ValidationError("file_size", f"Failed to validate file size: {str(e)}")
    
    @classmethod
    def validate_csv_headers(
        cls, 
        headers: List[str], 
        required_headers: List[str]
    ) -> bool:
        """Validate CSV file headers"""
        try:
            missing_headers = []
            normalized_headers = [header.strip().lower() for header in headers]
            
            for required in required_headers:
                if required.lower() not in normalized_headers:
                    missing_headers.append(required)
            
            if missing_headers:
                raise ValidationError(
                    "csv_headers", 
                    f"Missing required CSV headers: {', '.join(missing_headers)}"
                )
            
            logger.debug(f"Validated CSV headers: {len(headers)} headers found")
            return True
            
        except ValidationError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating CSV headers: {e}")
            raise ValidationError("csv_headers", f"Failed to validate CSV headers: {str(e)}")


# Status transition definitions
INVOICE_STATUS_TRANSITIONS = {
    'pending': ['processing', 'cancelled'],
    'processing': ['matched', 'failed', 'cancelled'],
    'matched': ['posted', 'failed'],
    'posted': [],
    'failed': ['pending', 'cancelled'],
    'cancelled': []
}

POSTING_STATUS_TRANSITIONS = {
    'queued': ['processing', 'cancelled'],
    'processing': ['posted', 'failed', 'retry'],
    'posted': [],
    'failed': ['retry', 'cancelled'],
    'retry': ['processing', 'cancelled'],
    'cancelled': []
}

MATCHING_SESSION_STATUS_TRANSITIONS = {
    'created': ['running', 'cancelled'],
    'running': ['completed', 'failed', 'cancelled'],
    'completed': [],
    'failed': ['created'],
    'cancelled': []
}


# High-level validation functions
def validate_invoice_data(invoice_data: Dict[str, Any]) -> Dict[str, Any]:
    """Comprehensive invoice data validation"""
    logger.info("Starting comprehensive invoice data validation")
    
    error_collector = ErrorCollector()
    validated_data: dict[str, Any] = {}
    
    try:
        # Required fields validation
        required_fields = [
            'invoice_number', 'vendor_code', 'invoice_date', 'total_amount'
        ]
        DataIntegrityValidator.validate_required_fields(invoice_data, required_fields)
        
        # Validate individual fields
        try:
            validated_data['invoice_number'] = InvoiceDataValidator.validate_invoice_number(
                invoice_data['invoice_number']
            )
        except ValidationError as e:
            error_collector.add_error(e)
        
        try:
            validated_data['vendor_code'] = InvoiceDataValidator.validate_vendor_code(
                invoice_data['vendor_code']
            )
        except ValidationError as e:
            error_collector.add_error(e)
        
        try:
            validated_data['invoice_date'] = InvoiceDataValidator.validate_date(
                invoice_data['invoice_date'], 'invoice_date'
            ).isoformat()
        except ValidationError as e:
            error_collector.add_error(e)
        
        try:
            validated_data['total_amount'] = InvoiceDataValidator.validate_amount(
                invoice_data['total_amount'], 'total_amount'
            )
        except ValidationError as e:
            error_collector.add_error(e)
        
        # Optional fields
        if 'currency_code' in invoice_data and invoice_data['currency_code']:
            try:
                validated_data['currency_code'] = InvoiceDataValidator.validate_currency_code(
                    invoice_data['currency_code']
                )
            except ValidationError as e:
                error_collector.add_error(e)
        
        if 'due_date' in invoice_data and invoice_data['due_date']:
            try:
                validated_data['due_date'] = InvoiceDataValidator.validate_date(
                    invoice_data['due_date'], 'due_date'
                )
            except ValidationError as e:
                error_collector.add_error(e)
        
        # Validate line items if present
        if 'line_items' in invoice_data and invoice_data['line_items']:
            validated_line_items = []
            for i, item in enumerate(invoice_data['line_items']):
                try:
                    validated_item = validate_invoice_line_item(item, i + 1)
                    validated_line_items.append(validated_item)
                except ValidationError as e:
                    error_collector.add_error(e)
            
            if validated_line_items:
                validated_data['line_items'] = validated_line_items
                
                # Check line items consistency only if we have valid total amount
                if 'total_amount' in validated_data:
                    try:
                        DataIntegrityValidator.validate_line_item_consistency(
                            validated_data['total_amount'], 
                            validated_line_items
                        )
                    except ValidationError as e:
                        error_collector.add_error(e)
        
        # Raise collected errors if any
        error_collector.raise_if_errors("Invoice data validation failed")
        
        logger.info(f"Successfully validated invoice data: {validated_data.get('invoice_number')}")
        return validated_data
    
    except Exception as e:
        if isinstance(e, (ValidationError, APIValidationError)):
            raise
        logger.error(f"Unexpected error during invoice validation: {e}")
        raise ValidationError("general", f"Invoice validation failed: {str(e)}")


def validate_invoice_line_item(
    item_data: Dict[str, Any], 
    line_number: int
) -> Dict[str, Any]:
    """Validate invoice line item data"""
    logger.debug(f"Validating invoice line item {line_number}")
    
    validated_item: dict[str, Any] = {"line_number": line_number}
    
    try:
        # Required line item fields
        required_fields = ['amount']
        DataIntegrityValidator.validate_required_fields(item_data, required_fields)
        
        validated_item['amount'] = InvoiceDataValidator.validate_amount(
            item_data['amount'], f'line_{line_number}_amount'
        )
        
        # Optional fields
        if 'quantity' in item_data and item_data['quantity'] is not None:
            validated_item['quantity'] = InvoiceDataValidator.validate_quantity(
                item_data['quantity']
            )
        
        if 'description' in item_data and item_data['description']:
            description = str(item_data['description']).strip()
            if len(description) > 255:
                raise ValidationError(
                    f'line_{line_number}_description', 
                    "Description cannot exceed 255 characters"
                )
            validated_item['description'] = description
        
        if 'material_code' in item_data and item_data['material_code']:
            validated_item['material_code'] = PurchaseOrderValidator.validate_material_code(
                item_data['material_code']
            )
        
        logger.debug(f"Successfully validated line item {line_number}")
        return validated_item
    
    except ValidationError:
        raise
    except Exception as e:
        logger.error(f"Unexpected error validating line item {line_number}: {e}")
        raise ValidationError(
            f"line_{line_number}", 
            f"Line item validation error: {str(e)}"
        )


def validate_purchase_order_data(po_data: Dict[str, Any]) -> Dict[str, Any]:
    """Comprehensive PO data validation"""
    logger.info("Starting comprehensive PO data validation")
    
    error_collector = ErrorCollector()
    validated_data: dict[str, Any] = {}
    
    try:
        # Required fields
        required_fields = ['po_number', 'vendor_code', 'total_amount']
        DataIntegrityValidator.validate_required_fields(po_data, required_fields)
        
        # Validate individual fields
        try:
            validated_data['po_number'] = PurchaseOrderValidator.validate_po_number(
                po_data['po_number']
            )
        except ValidationError as e:
            error_collector.add_error(e)
        
        try:
            validated_data['vendor_code'] = InvoiceDataValidator.validate_vendor_code(
                po_data['vendor_code']
            )
        except ValidationError as e:
            error_collector.add_error(e)
        
        try:
            validated_data['total_amount'] = InvoiceDataValidator.validate_amount(
                po_data['total_amount'], 'total_amount'
            )
        except ValidationError as e:
            error_collector.add_error(e)
        
        # Optional fields
        if 'po_date' in po_data and po_data['po_date']:
            try:
                validated_data['po_date'] = InvoiceDataValidator.validate_date(
                    po_data['po_date'], 'po_date'
                )
            except ValidationError as e:
                error_collector.add_error(e)
        
        if 'currency_code' in po_data and po_data['currency_code']:
            try:
                validated_data['currency_code'] = InvoiceDataValidator.validate_currency_code(
                    po_data['currency_code']
                )
            except ValidationError as e:
                error_collector.add_error(e)
        
        if 'company_code' in po_data and po_data['company_code']:
            try:
                validated_data['company_code'] = SAPDataValidator.validate_company_code(
                    po_data['company_code']
                )
            except ValidationError as e:
                error_collector.add_error(e)
        
        if 'plant_code' in po_data and po_data['plant_code']:
            try:
                validated_data['plant_code'] = PurchaseOrderValidator.validate_plant_code(
                    po_data['plant_code']
                )
            except ValidationError as e:
                error_collector.add_error(e)
        
        # Raise collected errors if any
        error_collector.raise_if_errors("PO data validation failed")
        
        logger.info(f"Successfully validated PO data: {validated_data.get('po_number')}")
        return validated_data
    
    except Exception as e:
        if isinstance(e, (ValidationError, APIValidationError)):
            raise
        logger.error(f"Unexpected error during PO validation: {e}")
        raise ValidationError("general", f"PO validation failed: {str(e)}")


def validate_matching_rule_data(rule_data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate matching rule configuration"""
    logger.info("Starting matching rule validation")
    
    error_collector = ErrorCollector()
    validated_data: dict[str, Any] = {}
    
    try:
        # Required fields
        required_fields = ['rule_name', 'rule_type', 'priority']
        DataIntegrityValidator.validate_required_fields(rule_data, required_fields)
        
        # Basic validations
        try:
            rule_name = str(rule_data['rule_name']).strip()
            if not rule_name or len(rule_name) > 100:
                raise ValidationError("rule_name", "Rule name must be 1-100 characters")
            validated_data['rule_name'] = rule_name
        except ValidationError as e:
            error_collector.add_error(e)
        
        try:
            rule_type = str(rule_data['rule_type']).strip().upper()
            valid_rule_types = ['2WAY', '3WAY', 'CUSTOM']
            if rule_type not in valid_rule_types:
                raise ValidationError(
                    "rule_type", 
                    f"Rule type must be one of: {', '.join(valid_rule_types)}"
                )
            validated_data['rule_type'] = rule_type
        except ValidationError as e:
            error_collector.add_error(e)
        
        try:
            validated_data['priority'] = BusinessRuleValidator.validate_matching_priority(
                rule_data['priority']
            )
        except ValidationError as e:
            error_collector.add_error(e)
        
        # Optional tolerance settings
        tolerance_fields = [
            'amount_tolerance_percentage',
            'quantity_tolerance_percentage'
        ]
        
        for field in tolerance_fields:
            if field in rule_data and rule_data[field] is not None:
                try:
                    validated_data[field] = BusinessRuleValidator.validate_tolerance_percentage(
                        rule_data[field]
                    )
                except ValidationError as e:
                    error_collector.add_error(e)
        
        if 'amount_tolerance_absolute' in rule_data and rule_data['amount_tolerance_absolute'] is not None:
            try:
                validated_data['amount_tolerance_absolute'] = BusinessRuleValidator.validate_tolerance_amount(
                    rule_data['amount_tolerance_absolute']
                )
            except ValidationError as e:
                error_collector.add_error(e)
        
        if 'auto_approval_threshold' in rule_data and rule_data['auto_approval_threshold'] is not None:
            try:
                validated_data['auto_approval_threshold'] = BusinessRuleValidator.validate_matching_score_threshold(
                    rule_data['auto_approval_threshold']
                )
            except ValidationError as e:
                error_collector.add_error(e)
        
        # Raise collected errors if any
        error_collector.raise_if_errors("Matching rule validation failed")
        
        logger.info(f"Successfully validated matching rule: {validated_data.get('rule_name')}")
        return validated_data
    
    except Exception as e:
        if isinstance(e, (ValidationError, APIValidationError)):
            raise
        logger.error(f"Unexpected error during matching rule validation: {e}")
        raise ValidationError("general", f"Matching rule validation failed: {str(e)}")