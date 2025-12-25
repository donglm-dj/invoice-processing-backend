# ms4_dataPersistance/core/ms4_exception.py
class ValidationError(Exception):
    """Custom exception for validation errors"""
    pass

class DatabaseError(Exception):
    """Custom exception for database operations"""
    pass

class ExternalServiceError(Exception):
    """Custom exception for external service errors"""
    pass