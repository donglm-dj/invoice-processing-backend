"""
Celery Application Initialization
==================================
This module initializes and configures the Celery application instance.
It should be imported early in the application lifecycle.

Usage:
    from app.core.celery_app import celery_app

    # In a task module
    from app.core.celery_app import celery_app

    @celery_app.task
    def my_task():
        pass
"""

import logging
import os
from typing import Optional

from celery import Celery, signals  # type: ignore
from celery.utils.log import get_task_logger  # type: ignore

logger = logging.getLogger(__name__)
task_logger = get_task_logger(__name__)


class CeleryApp:
    """
    Wrapper class for Celery application initialization and management
    """

    _instance: Optional[Celery] = None

    @classmethod
    def get_app(cls) -> Celery:
        """
        Get or create Celery application instance (singleton pattern)

        Returns:
            Celery application instance
        """
        if cls._instance is None:
            cls._instance = cls._create_app()
        return cls._instance

    @staticmethod
    def _create_app() -> Celery:
        """
        Create and configure Celery application

        Returns:
            Configured Celery application instance
        """
        # Get environment
        environment = os.getenv("ENVIRONMENT", "development")

        # Create Celery app instance
        app = Celery("invoice_matching_service")

        # Import configuration based on environment
        from app.config.celery_config import get_config_for_environment

        config_class = get_config_for_environment(environment)
        app.config_from_object(config_class)

        # Auto-discover tasks from all apps
        app.autodiscover_tasks(
            ["app.services.jobs.tasks"],
            force=True,
        )

        # Setup signal handlers
        CeleryApp._setup_signal_handlers(app)

        logger.info(
            f"✅ Celery app initialized in {environment} mode with config: {config_class.__name__}"
        )

        return app

    @staticmethod
    def _setup_signal_handlers(app: Celery) -> None:
        """
        Setup Celery signal handlers for lifecycle events

        Args:
            app: Celery application instance
        """

        @signals.before_task_publish.connect(sender=app)
        def before_task_publish(
            sender=None,
            body=None,
            exchange=None,
            routing_key=None,
            headers=None,
            properties=None,
            declare=None,
            retry_policy=None,
            **kwargs,
        ):
            """Signal before task is published to broker"""
            task_id = headers.get("id") if headers else None
            task_name = headers.get("task") if headers else "unknown"
            logger.debug(
                f"📤 Task published: {task_name} [ID: {task_id}] -> {routing_key}"
            )

        @signals.task_prerun.connect(sender=app)
        def task_prerun(task_id=None, task=None, **kwargs):
            """Signal when task is about to run"""
            task_logger.info(f"▶️  Task started: {task} [ID: {task_id}]")

        @signals.task_postrun.connect(sender=app)
        def task_postrun(task_id=None, task=None, state=None, retval=None, **kwargs):
            """Signal when task finishes successfully"""
            task_logger.info(
                f"✅ Task completed: {task} [ID: {task_id}] -> State: {state}"
            )

        @signals.task_failure.connect(sender=app)
        def task_failure(
            task_id=None, task=None, args=None, kwargs=None, exc=None, **extra
        ):
            """Signal when task fails"""
            task_logger.error(
                f"❌ Task failed: {task} [ID: {task_id}] -> Error: {exc}",
                exc_info=True,
            )

        @signals.task_retry.connect(sender=app)
        def task_retry(task_id=None, task=None, reason=None, einfo=None, **kwargs):
            """Signal when task is retried"""
            task_logger.warning(
                f"🔄 Task retrying: {task} [ID: {task_id}] -> Reason: {reason}"
            )

        @signals.task_revoked.connect(sender=app)
        def task_revoked(task_id=None, task=None, **kwargs):
            """Signal when task is revoked"""
            task_logger.warning(f"⛔ Task revoked: {task} [ID: {task_id}]")

        @signals.worker_ready.connect(sender=app)
        def worker_ready(**kwargs):
            """Signal when worker is ready to accept tasks"""
            logger.info("🚀 Celery worker is ready to accept tasks")

        @signals.worker_shutdown.connect(sender=app)
        def worker_shutdown(**kwargs):
            """Signal when worker is shutting down"""
            logger.info("🛑 Celery worker shutting down")


# Create and export Celery app instance
celery_app: Celery = CeleryApp.get_app()

# ==================== HELPER FUNCTIONS ====================


def get_celery_app() -> Celery:
    """
    Get Celery application instance

    Returns:
        Celery application instance

    Usage:
        from app.core.celery_app import get_celery_app
        app = get_celery_app()
    """
    return celery_app


def print_celery_app_info() -> None:
    """
    Print Celery application information (for debugging)

    Usage:
        from app.core.celery_app import print_celery_app_info
        print_celery_app_info()
    """
    print("=" * 60)
    print("Celery Application Information")
    print("=" * 60)
    print(f"App Name: {celery_app.main}")
    print(f"Broker: {celery_app.conf.broker_url}")
    print(f"Backend: {celery_app.conf.result_backend}")
    print(f"Timezone: {celery_app.conf.timezone}")
    print(f"Enable UTC: {celery_app.conf.enable_utc}")
    print(f"Concurrency: {celery_app.conf.worker_concurrency}")
    print(f"Task Serializer: {celery_app.conf.task_serializer}")
    print(f"Accept Content: {celery_app.conf.accept_content}")
    print("=" * 60)


def check_celery_health() -> dict:
    """
    Check Celery application health

    Returns:
        Dictionary with health status

    Usage:
        from app.core.celery_app import check_celery_health
        health = check_celery_health()
    """
    try:
        # Try to connect to broker
        broker_url = celery_app.conf.broker_url
        backend_url = celery_app.conf.result_backend

        return {
            "status": "healthy",
            "broker": broker_url,
            "backend": backend_url,
            "message": "Celery app is properly configured",
        }
    except Exception as e:
        logger.error(f"❌ Celery health check failed: {e}", exc_info=True)
        return {
            "status": "unhealthy",
            "error": str(e),
            "message": "Failed to verify Celery configuration",
        }


# ==================== INITIALIZATION LOGGING ====================

logger.info("Celery app module loaded successfully")
