"""
Custom exceptions for the application
"""

from typing import Optional


class BaseServiceException(Exception):
    """Base exception for all service exceptions"""

    def __init__(self, message: str, details: Optional[dict] = None):
        self.message = message
        self.details = details or {}
        super().__init__(self.message)


class DatabaseException(BaseServiceException):
    """Database related exceptions"""

    pass


class SeleniumException(BaseServiceException):
    """Selenium/Browser automation exceptions"""

    pass


class CaptchaSolvingException(BaseServiceException):
    """Captcha solving exceptions"""

    pass


class InvoiceNotFoundException(BaseServiceException):
    """Invoice not found in database"""

    pass


class VerificationFailedException(BaseServiceException):
    """Invoice verification failed"""

    pass


class BusinessStatusCheckException(BaseServiceException):
    """Business status check failed"""

    pass


class ExternalServiceException(BaseServiceException):
    """External service (GDT, OpenAI) exceptions"""

    pass


class RetryExhaustedException(BaseServiceException):
    """Max retry attempts exceeded"""

    pass
