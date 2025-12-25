"""
Celery Configuration
====================
Production-ready Celery configuration for invoice matching jobs.
This file is independent and can be imported by Celery Beat/Worker.

Environment Variables:
    REDIS_HOST: Redis host (default: localhost)
    REDIS_PORT: Redis port (default: 6379)
    REDIS_DB: Redis database number (default: 0)
    REDIS_PASSWORD: Redis password (optional)
    CELERY_BROKER_URL: Full broker URL (overrides REDIS_* vars)
    CELERY_RESULT_BACKEND: Full result backend URL (overrides REDIS_* vars)
    CELERY_WORKER_CONCURRENCY: Number of worker processes (default: 4)
    TIMEZONE: Timezone for celery beat (default: Asia/Ho_Chi_Minh)
    ENVIRONMENT: Environment type (development/production/testing)
"""

import os
from datetime import timedelta

from kombu import Exchange, Queue  # type: ignore


class CeleryConfig:
    """
    Celery configuration class
    All settings follow Celery's naming convention (lowercase with underscores)
    """

    # ==================== BROKER SETTINGS ====================

    # Broker URL - Redis is recommended for production
    broker_url = os.getenv(
        "CELERY_BROKER_URL",
        f"redis://{os.getenv('REDIS_HOST', 'localhost')}:"
        f"{os.getenv('REDIS_PORT', '6379')}/{os.getenv('REDIS_DB', '0')}",
    )

    # Broker connection retry settings
    broker_connection_retry_on_startup = True
    broker_connection_retry = True
    broker_connection_max_retries = 10

    # ==================== RESULT BACKEND SETTINGS ====================

    # Result backend URL - Store task results in Redis
    # Use DB 1 for results (separate from broker)
    result_backend = os.getenv(
        "CELERY_RESULT_BACKEND",
        f"redis://{os.getenv('REDIS_HOST', 'localhost')}:"
        f"{os.getenv('REDIS_PORT', '6379')}/1",
    )

    # Result backend settings
    result_expires = int(
        os.getenv("CELERY_RESULT_EXPIRES", str(60 * 60 * 24))
    )  # 24 hours
    result_persistent = True  # Persist results to disk
    result_compression = "gzip"  # Compress large results

    # ==================== TASK SETTINGS ====================

    # Task serialization
    task_serializer = "json"
    result_serializer = "json"
    accept_content = ["json"]  # Only accept JSON serialized tasks

    # Task execution settings
    task_acks_late = True  # Acknowledge task after execution (not before)
    task_reject_on_worker_lost = True  # Reject task if worker dies
    task_track_started = True  # Track when task starts

    # Task time limits (in seconds)
    task_time_limit = int(
        os.getenv("CELERY_TASK_TIME_LIMIT", str(60 * 60))
    )  # 1 hour hard limit
    task_soft_time_limit = int(
        os.getenv("CELERY_TASK_SOFT_TIME_LIMIT", str(55 * 60))
    )  # 55 min soft limit

    # Task result settings
    task_ignore_result = False  # Store task results
    task_store_errors_even_if_ignored = True  # Store errors even if ignore_result=True

    # Task routing
    task_default_queue = "default"
    task_default_exchange = "default"
    task_default_routing_key = "default"

    # ==================== WORKER SETTINGS ====================

    # Worker concurrency
    worker_concurrency = int(os.getenv("CELERY_WORKER_CONCURRENCY", "4"))
    worker_prefetch_multiplier = (
        1  # Only fetch 1 task at a time (important for long-running tasks)
    )
    worker_max_tasks_per_child = int(
        os.getenv("CELERY_WORKER_MAX_TASKS_PER_CHILD", "50")
    )  # Restart worker after N tasks (prevent memory leaks)

    # Worker logs
    worker_log_format = "[%(asctime)s: %(levelname)s/%(processName)s] %(message)s"
    worker_task_log_format = "[%(asctime)s: %(levelname)s/%(processName)s][%(task_name)s(%(task_id)s)] %(message)s"

    # Worker heartbeat
    worker_send_task_events = True  # Send task events for monitoring
    worker_enable_remote_control = True  # Allow remote control commands

    # ==================== BEAT SCHEDULER SETTINGS ====================

    # Beat scheduler (for periodic tasks)
    beat_scheduler = "celery.beat:PersistentScheduler"  # Use persistent scheduler
    beat_schedule_filename = os.getenv(
        "CELERY_BEAT_SCHEDULE_FILE", "/tmp/celerybeat-schedule"
    )
    beat_max_loop_interval = 300  # Check for schedule changes every 5 minutes

    # Periodic task schedule (can be overridden by database-backed scheduler)
    beat_schedule = {
        # Example: Auto-matching job every 5 minutes
        "auto-matching-every-5-min": {
            "task": "app.services.jobs.tasks.matching_tasks.run_auto_matching_job",
            "schedule": timedelta(minutes=5),
            "options": {
                "queue": "matching",
                "expires": 240,  # Expire if not picked up in 4 minutes
            },
        },
        # Example: Retry failed sessions every 30 minutes
        "retry-failed-every-30-min": {
            "task": "app.services.jobs.tasks.matching_tasks.run_retry_failed_job",
            "schedule": timedelta(minutes=30),
            "options": {
                "queue": "matching",
                "expires": 1200,  # 20 minutes
            },
        },
        # Example: Cleanup old sessions daily at 2 AM
        "cleanup-daily-2am": {
            "task": "app.services.jobs.tasks.matching_tasks.run_cleanup_job",
            "schedule": timedelta(hours=24),  # Daily
            "options": {
                "queue": "maintenance",
                "expires": 3600,  # 1 hour
            },
        },
    }

    # ==================== QUEUE SETTINGS ====================

    # Define queues with different priorities
    task_queues = (
        # Default queue
        Queue("default", Exchange("default"), routing_key="default", priority=5),
        # Matching queue (for invoice matching jobs)
        Queue("matching", Exchange("matching"), routing_key="matching", priority=8),
        # High priority queue (for urgent tasks)
        Queue(
            "high_priority",
            Exchange("high_priority"),
            routing_key="high_priority",
            priority=10,
        ),
        # Maintenance queue (for cleanup, archiving, etc.)
        Queue(
            "maintenance",
            Exchange("maintenance"),
            routing_key="maintenance",
            priority=3,
        ),
        # Low priority queue (for non-urgent background tasks)
        Queue(
            "low_priority",
            Exchange("low_priority"),
            routing_key="low_priority",
            priority=1,
        ),
    )

    # Task routing rules
    task_routes = {
        # Matching tasks
        "app.services.jobs.tasks.matching_tasks.run_auto_matching_job": {
            "queue": "matching",
            "routing_key": "matching",
        },
        "app.services.jobs.tasks.matching_tasks.run_retry_failed_job": {
            "queue": "matching",
            "routing_key": "matching",
        },
        # Maintenance tasks
        "app.services.jobs.tasks.matching_tasks.run_cleanup_job": {
            "queue": "maintenance",
            "routing_key": "maintenance",
        },
        # Default: send to default queue
        "*": {
            "queue": "default",
            "routing_key": "default",
        },
    }

    # ==================== MONITORING & EVENTS ====================

    # Task events
    task_send_sent_event = True  # Send event when task is sent to broker
    worker_send_task_events = True  # Send events for task execution

    # Event settings
    event_queue_expires = 60  # Event queue expires after 60 seconds
    event_queue_ttl = 5  # Event messages TTL in seconds

    # ==================== TIMEZONE SETTINGS ====================

    timezone = os.getenv("TIMEZONE", "Asia/Ho_Chi_Minh")
    enable_utc = True  # Always use UTC internally

    # ==================== RETRY SETTINGS ====================

    # Default retry policy for tasks
    task_default_retry_delay = 180  # 3 minutes
    task_max_retries = 3

    # Retry backoff settings
    task_autoretry_for = (Exception,)  # Auto-retry on any exception
    task_retry_backoff = True  # Use exponential backoff
    task_retry_backoff_max = 600  # Max 10 minutes between retries
    task_retry_jitter = True  # Add randomness to backoff

    # ==================== SECURITY SETTINGS ====================

    # Security settings (if Redis has password)
    broker_use_ssl = os.getenv("REDIS_USE_SSL", "false").lower() == "true"
    redis_backend_use_ssl = os.getenv("REDIS_USE_SSL", "false").lower() == "true"

    # ==================== OPTIMIZATION SETTINGS ====================

    # Optimization for long-running tasks
    worker_disable_rate_limits = (
        True  # Disable rate limits (we control this at app level)
    )
    worker_pool_restarts = True  # Enable pool restarts

    # Memory management
    worker_max_memory_per_child = (
        int(os.getenv("CELERY_WORKER_MAX_MEMORY_MB", "500")) * 1024
    )  # KB


# ==================== HELPER FUNCTIONS ====================


def get_celery_config_dict() -> dict:
    """
    Get Celery configuration as dictionary

    Returns:
        Dict with Celery configuration

    Usage:
        from app.config.celery_config import get_celery_config_dict
        config = get_celery_config_dict()
    """
    return {
        key: value
        for key, value in vars(CeleryConfig).items()
        if not key.startswith("_") and not callable(value)
    }


def print_celery_config() -> None:
    """
    Print Celery configuration (for debugging)

    Usage:
        from app.config.celery_config import print_celery_config
        print_celery_config()
    """
    print("=" * 60)
    print("Celery Configuration")
    print("=" * 60)
    for key, value in get_celery_config_dict().items():
        # Mask sensitive values
        if "password" in key.lower() or "secret" in key.lower():
            value = "***MASKED***"
        print(f"{key}: {value}")
    print("=" * 60)


# ==================== ENVIRONMENT-SPECIFIC CONFIGS ====================


class DevelopmentCeleryConfig(CeleryConfig):
    """Development-specific Celery configuration"""

    worker_concurrency = 2
    task_always_eager = False  # Set True to execute tasks synchronously (for testing)
    task_eager_propagates = True
    worker_prefetch_multiplier = 1


class ProductionCeleryConfig(CeleryConfig):
    """Production-specific Celery configuration"""

    worker_concurrency = int(os.getenv("CELERY_WORKER_CONCURRENCY", "8"))
    task_always_eager = False
    worker_max_tasks_per_child = 100
    task_time_limit = 3600  # 1 hour
    task_soft_time_limit = 3300  # 55 minutes


class TestingCeleryConfig(CeleryConfig):
    """Testing-specific Celery configuration"""

    task_always_eager = True  # Execute tasks synchronously in tests
    task_eager_propagates = True
    broker_url = "memory://"
    result_backend = "cache+memory://"


def get_config_for_environment(env: str = "") -> type:
    """
    Get Celery configuration class based on environment

    Args:
        env: Environment name (development/production/testing)

    Returns:
        Configuration class

    Usage:
        from app.config.celery_config import get_config_for_environment
        Config = get_config_for_environment('production')
    """
    if env is None or env == "":
        env = os.getenv("ENVIRONMENT", "development")

    configs = {
        "development": DevelopmentCeleryConfig,
        "production": ProductionCeleryConfig,
        "testing": TestingCeleryConfig,
    }

    return configs.get(env.lower(), CeleryConfig)


# ==================== MAIN (For testing) ====================

if __name__ == "__main__":
    """
    Test configuration loading

    Run: python -m app.config.celery_config
    """
    print_celery_config()
