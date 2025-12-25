# app/api/dependencies.py

"""
FastAPI dependency injection
"""

from typing import AsyncGenerator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_manager
from app.repositories.repository_invoice import InvoiceRepository
from app.services.business_checker import BusinessStatusService
from app.services.captcha_solver import CaptchaSolverService
from app.services.invoice_verifier import InvoiceVerificationService
from app.services.selenium_manager import SeleniumManager
from app.utils.logger import setup_logger

logger = setup_logger(__name__)


# ==================== Database Dependencies ====================


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Dependency to get database session

    Usage in routes:
        @app.get("/invoices")
        async def get_invoices(session: AsyncSession = Depends(get_db_session)):
            ...
    """
    async with db_manager.get_session() as session:
        yield session


async def get_invoice_repository(
    session: AsyncSession = Depends(get_db_session),
) -> InvoiceRepository:
    """
    Dependency to get invoice repository

    Usage in routes:
        @app.get("/invoices")
        async def get_invoices(repo: InvoiceRepository = Depends(get_invoice_repository)):
            ...
    """
    return InvoiceRepository(session)


# ==================== Service Dependencies ====================


def get_captcha_solver_service() -> CaptchaSolverService:
    """
    Dependency to get captcha solver service

    Usage in routes:
        async def verify(solver: CaptchaSolverService = Depends(get_captcha_solver_service)):
            ...
    """
    return CaptchaSolverService()


async def get_selenium_manager() -> AsyncGenerator[SeleniumManager, None]:
    """
    Dependency to get Selenium manager with automatic cleanup

    Usage in routes:
        async def verify(selenium: SeleniumManager = Depends(get_selenium_manager)):
            ...
    """
    manager = SeleniumManager()
    try:
        await manager.initialize()
        yield manager
    finally:
        await manager.cleanup()


async def get_invoice_verification_service(
    selenium_manager: SeleniumManager = Depends(get_selenium_manager),
    captcha_solver: CaptchaSolverService = Depends(get_captcha_solver_service),
    invoice_repository: InvoiceRepository = Depends(get_invoice_repository),
) -> InvoiceVerificationService:
    """
    Dependency to get invoice verification service

    Usage in routes:
        async def verify(
            service: InvoiceVerificationService = Depends(get_invoice_verification_service)
        ):
            ...
    """
    return InvoiceVerificationService(
        selenium_manager=selenium_manager,
        captcha_solver=captcha_solver,
        invoice_repository=invoice_repository,
    )


async def get_business_checker_service(
    selenium_manager: SeleniumManager = Depends(get_selenium_manager),
    captcha_solver: CaptchaSolverService = Depends(get_captcha_solver_service),
) -> BusinessStatusService:
    """
    Dependency to get business status checker service

    Usage in routes:
        async def check(
            service: BusinessStatusService = Depends(get_business_checker_service)
        ):
            ...
    """
    return BusinessStatusService(
        selenium_manager=selenium_manager, captcha_solver=captcha_solver
    )
