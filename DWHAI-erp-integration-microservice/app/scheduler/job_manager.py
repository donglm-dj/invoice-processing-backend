# app/scheduler/job_manager.py
import uuid
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

import yaml

# APScheduler imports with type ignore
from apscheduler.jobstores.redis import RedisJobStore  # type: ignore
from apscheduler.schedulers.asyncio import AsyncIOScheduler  # type: ignore
from apscheduler.triggers.cron import CronTrigger  # type: ignore
from apscheduler.triggers.date import DateTrigger  # type: ignore
from apscheduler.triggers.interval import IntervalTrigger  # type: ignore

from app.core.config import settings
from app.core.logger import get_logger
from app.pipelines.pipeline_factory import PipelineFactory


# SEPARATE PIPELINE EXECUTION FUNCTION - không thuộc class nào
async def execute_pipeline_job(
    pipeline_name: str, pipeline_config: Dict[str, Any]
) -> None:
    """
    Execute a pipeline job - standalone function for serialization

    Expected pipeline_config structure:
    {
        "job_info": {
            "job_id": "ingestion_po_job",
            "job_type": "pipeline",
            "execution_type": "scheduled"
        },
        "job_parameters": {
            "start_date": "yesterday",
            "end_date": "today",
            "batch_size": 1000
        }
    }
    """
    logger = get_logger("PipelineExecutor")

    # Extract job info
    job_info = pipeline_config.get("job_info", {})
    job_id = job_info.get("job_id", f"scheduled_{pipeline_name}")
    execution_type = job_info.get("execution_type", "scheduled")

    try:
        logger.info(
            f"Starting {execution_type} pipeline: {pipeline_name} (job_id: {job_id})"
        )

        # Tạo factory instance mới cho mỗi job execution
        pipeline_factory = PipelineFactory()
        pipeline = pipeline_factory.create_pipeline(pipeline_name)

        if not pipeline:
            logger.error(f"Failed to create pipeline: {pipeline_name}")
            return

        # Add execution_id to config
        execution_id = uuid.uuid4()
        pipeline_config["execution_id"] = execution_id

        # Run pipeline with full config structure
        result = await pipeline.run(pipeline_config=pipeline_config)

        if isinstance(result, dict):
            status = result.get("status", "unknown")
            if status == "success":
                logger.info(
                    f"Pipeline {pipeline_name} completed successfully "
                    f"(job_id: {job_id})"
                )
            else:
                error_msg = result.get("error", "Unknown error")
                logger.error(
                    f"Pipeline {pipeline_name} failed: {error_msg} (job_id: {job_id})"
                )
        else:
            logger.info(f"Pipeline {pipeline_name} completed (job_id: {job_id})")

    except Exception as e:
        logger.error(
            f"Error executing pipeline {pipeline_name} (job_id: {job_id}): {str(e)}",
            exc_info=True,
        )


class JobManager:
    """Manages scheduled jobs using APScheduler with Redis job store"""

    def __init__(self) -> None:
        self.scheduler: AsyncIOScheduler = AsyncIOScheduler()
        self.logger = get_logger(self.__class__.__name__)
        self._configure_scheduler()

    def _configure_scheduler(self) -> None:
        """Configure the scheduler with Redis job store"""
        try:
            # Parse Redis URL
            redis_parts = settings.REDIS_URL.split("://")
            if len(redis_parts) != 2:
                raise ValueError("Invalid Redis URL format")

            host_port = redis_parts[1].split(":")
            if len(host_port) < 2:
                raise ValueError("Invalid Redis URL format - missing port")

            host = host_port[0]
            port = int(host_port[1])

            # Configure job store
            jobstores = {
                "default": RedisJobStore(
                    host=host,
                    port=port,
                    db=1,
                    pickle_protocol=2,
                )
            }

            self.scheduler.configure(jobstores=jobstores)
            self.logger.info("Scheduler configured with Redis job store")

        except Exception as e:
            self.logger.error(f"Failed to configure scheduler: {str(e)}")
            raise

    async def start(self) -> None:
        """Start the scheduler and load job configurations"""
        try:
            # Load job configurations
            await self._load_job_configurations()

            self.scheduler.start()
            self.logger.info("Job scheduler started successfully")

        except Exception as e:
            self.logger.error(f"Failed to start job scheduler: {str(e)}")
            raise

    async def stop(self) -> None:
        """Stop the scheduler"""
        try:
            self.scheduler.shutdown(wait=True)
            self.logger.info("Job scheduler stopped")
        except Exception as e:
            self.logger.error(f"Error stopping scheduler: {str(e)}")

    async def _load_job_configurations(self) -> None:
        """Load job configurations from YAML files"""
        try:
            with open(
                "config/scheduler/job_schedules.yaml", "r", encoding="utf-8"
            ) as f:
                job_configs = yaml.safe_load(f)

            if not job_configs or "jobs" not in job_configs:
                self.logger.warning("No job configurations found")
                return

            jobs = job_configs["jobs"]
            if not isinstance(jobs, list):
                self.logger.error("Job configurations should be a list")
                return

            for job_config in jobs:
                if isinstance(job_config, dict):
                    await self._register_job(job_config)
                else:
                    self.logger.warning(f"Invalid job config format: {job_config}")

        except FileNotFoundError:
            self.logger.warning(
                "Job schedules file not found: config/scheduler/job_schedules.yaml"
            )
        except yaml.YAMLError as e:
            self.logger.error(f"Error parsing YAML configuration: {str(e)}")
        except Exception as e:
            self.logger.error(f"Error loading job configurations: {str(e)}")

    async def _register_job(self, job_config: Dict[str, Any]) -> None:
        """
        Register a single job with the scheduler

        Expected job_config structure:
        {
            "job_info": {
                "job_id": "ingestion_po_job",
                "job_name": "Purchase Order Ingestion",
                "job_type": "pipeline",
                "pipeline_name": "ingestion_purchase_order"
            },
            "job_schedule": {
                "type": "cron",
                "expression": "*/5 * * * *",
                "timezone": "UTC"
            },
            "job_parameters": {
                "start_date": "yesterday",
                "end_date": "today",
                "batch_size": 1000
            },
            "enabled": true
        }
        """
        # Validate structure
        if "job_info" not in job_config:
            self.logger.error("Missing 'job_info' in job config")
            return

        if "job_schedule" not in job_config:
            self.logger.error("Missing 'job_schedule' in job config")
            return

        # Check if job is enabled
        if not job_config.get("enabled", True):
            job_id = job_config["job_info"].get("job_id", "unknown")
            self.logger.info(f"Job {job_id} is disabled, skipping")
            return

        job_info = job_config["job_info"]
        job_schedule = job_config["job_schedule"]
        job_parameters = job_config.get("job_parameters", {})

        # Validate required fields in job_info
        required_fields = ["job_id", "job_type"]
        for field in required_fields:
            if field not in job_info:
                self.logger.error(f"Missing required field '{field}' in job_info")
                return

        job_id = job_info["job_id"]
        job_type = job_info["job_type"]

        try:
            if job_type == "pipeline":
                await self._register_pipeline_job(
                    job_info, job_schedule, job_parameters
                )
            elif job_type == "healthcheck":
                await self._register_healthcheck_job(
                    job_info, job_schedule, job_parameters
                )
            elif job_type == "sendnotification":
                await self._register_sendnotification_job(
                    job_info, job_schedule, job_parameters
                )
            else:
                self.logger.warning(f"Unknown job type: {job_type}")

        except Exception as e:
            self.logger.error(f"Failed to register job {job_id}: {str(e)}")

    async def _register_pipeline_job(
        self,
        job_info: Dict[str, Any],
        job_schedule: Dict[str, Any],
        job_parameters: Dict[str, Any],
    ) -> None:
        """Register a pipeline execution job"""
        if "pipeline_name" not in job_info:
            self.logger.error(
                f"Missing 'pipeline_name' in job_info for job {job_info.get('job_id')}"
            )
            return

        job_id = job_info["job_id"]
        pipeline_name = job_info["pipeline_name"]

        # Create trigger based on schedule type
        trigger = self._create_trigger(job_schedule)
        if not trigger:
            self.logger.error(f"Failed to create trigger for job {job_id}")
            return

        # Prepare pipeline config structure
        pipeline_config = {
            "job_info": {
                "job_id": job_id,
                "job_name": job_info.get("job_name", job_id),
                "job_type": job_info["job_type"],
                "execution_type": "scheduled",
                "run_as_user": job_info.get("run_as_user", "anymous"),
            },
            "job_parameters": job_parameters,
        }

        # Add job to scheduler
        self.scheduler.add_job(
            func=execute_pipeline_job,
            trigger=trigger,
            args=[pipeline_name, pipeline_config],
            id=job_id,
            name=job_info.get("job_name", job_id),
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )

        self.logger.info(
            f"Registered pipeline job: {job_id} for pipeline: {pipeline_name}"
        )

    async def _register_healthcheck_job(
        self,
        job_info: Dict[str, Any],
        job_schedule: Dict[str, Any],
        job_parameters: Dict[str, Any],
    ) -> None:
        """Register a healthcheck job"""
        job_id = job_info.get("job_id", "unknown")
        self.logger.info(f"Healthcheck job registration not yet implemented: {job_id}")
        return

    async def _register_sendnotification_job(
        self,
        job_info: Dict[str, Any],
        job_schedule: Dict[str, Any],
        job_parameters: Dict[str, Any],
    ) -> None:
        """Register a send notification job"""
        job_id = job_info.get("job_id", "unknown")
        self.logger.info(
            f"Send notification job registration not yet implemented: {job_id}"
        )
        return

    def _create_trigger(self, schedule: Dict[str, Any]) -> Optional[Any]:
        """Create appropriate trigger based on schedule configuration"""
        schedule_type = schedule.get("type")

        try:
            if schedule_type == "cron":
                expression = schedule.get("expression")
                if not expression:
                    self.logger.error("Missing cron expression")
                    return None

                return CronTrigger.from_crontab(
                    expression, timezone=schedule.get("timezone", "UTC")
                )

            elif schedule_type == "interval":
                params = schedule.get("params", {})
                if not params:
                    self.logger.error("Missing interval parameters")
                    return None

                return IntervalTrigger(**params)

            else:
                self.logger.error(f"Unknown schedule type: {schedule_type}")
                return None

        except Exception as e:
            self.logger.error(f"Error creating trigger: {str(e)}")
            return None

    def add_manual_job(
        self,
        job_func: Callable[..., Any],
        job_id: str,
        run_time: Optional[datetime] = None,
        args: Optional[List[Any]] = None,
        kwargs: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Add a manual job to run immediately or at specified time"""
        try:
            if run_time is None:
                run_time = datetime.now() + timedelta(seconds=5)

            self.scheduler.add_job(
                func=job_func,
                trigger=DateTrigger(run_date=run_time),
                args=args or [],
                kwargs=kwargs or {},
                id=job_id,
                max_instances=1,
                replace_existing=True,
            )

            self.logger.info(f"Added manual job {job_id} to run at {run_time}")
            return True

        except Exception as e:
            self.logger.error(f"Failed to add manual job {job_id}: {str(e)}")
            return False

    def remove_job(self, job_id: str) -> bool:
        """Remove a job from the scheduler"""
        try:
            self.scheduler.remove_job(job_id)
            self.logger.info(f"Removed job: {job_id}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to remove job {job_id}: {str(e)}")
            return False

    def pause_job(self, job_id: str) -> bool:
        """Pause a job"""
        try:
            self.scheduler.pause_job(job_id)
            self.logger.info(f"Paused job: {job_id}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to pause job {job_id}: {str(e)}")
            return False

    def resume_job(self, job_id: str) -> bool:
        """Resume a paused job"""
        try:
            self.scheduler.resume_job(job_id)
            self.logger.info(f"Resumed job: {job_id}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to resume job {job_id}: {str(e)}")
            return False

    def get_jobs(self) -> List[Dict[str, Any]]:
        """Get list of all scheduled jobs"""
        try:
            jobs = []
            for job in self.scheduler.get_jobs():
                jobs.append(
                    {
                        "id": job.id,
                        "name": job.name,
                        "func": job.func.__name__
                        if hasattr(job.func, "__name__")
                        else str(job.func),
                        "trigger": str(job.trigger),
                        "next_run_time": job.next_run_time.isoformat()
                        if job.next_run_time
                        else None,
                        "args": job.args,
                        "kwargs": job.kwargs,
                    }
                )
            return jobs
        except Exception as e:
            self.logger.error(f"Error getting jobs: {str(e)}")
            return []

    def get_job_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Get status of a specific job"""
        try:
            job = self.scheduler.get_job(job_id)
            if not job:
                return None

            return {
                "id": job.id,
                "name": job.name,
                "func": job.func.__name__
                if hasattr(job.func, "__name__")
                else str(job.func),
                "trigger": str(job.trigger),
                "next_run_time": job.next_run_time.isoformat()
                if job.next_run_time
                else None,
                "args": job.args,
                "kwargs": job.kwargs,
                "max_instances": job.max_instances,
                "coalesce": job.coalesce,
            }
        except Exception as e:
            self.logger.error(f"Error getting job status for {job_id}: {str(e)}")
            return None

    def is_running(self) -> bool:
        """Check if scheduler is running"""
        return self.scheduler.running

    async def run_job_now(self, job_id: str) -> bool:
        """Execute a job immediately"""
        try:
            job = self.scheduler.get_job(job_id)
            if job:
                self.scheduler.modify_job(job_id, next_run_time=datetime.now())
                self.logger.info(f"Job {job_id} scheduled to run immediately")
                return True
            else:
                self.logger.warning(f"Job {job_id} not found")
                return False
        except Exception as e:
            self.logger.error(f"Failed to run job {job_id} immediately: {str(e)}")
            return False

    # Context manager support
    async def __aenter__(self) -> "JobManager":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.stop()


# Global job manager instance
_job_manager: Optional[JobManager] = None


def get_job_manager() -> JobManager:
    """Get or create global job manager instance"""
    global _job_manager
    if _job_manager is None:
        _job_manager = JobManager()
    return _job_manager


async def init_job_manager() -> JobManager:
    """Initialize and start the job manager"""
    job_manager = get_job_manager()
    await job_manager.start()
    return job_manager


async def cleanup_job_manager() -> None:
    """Cleanup the job manager"""
    global _job_manager
    if _job_manager:
        await _job_manager.stop()
        _job_manager = None
