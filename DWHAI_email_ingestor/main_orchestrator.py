"""
main_orchestrator.py
"""
import asyncio
import signal
import sys
import logging
import traceback
from datetime import datetime, timezone
from typing import Optional

from core.session_manager import session_manager, SessionConfig, SessionState, TriggerMode
from core.polling_service import polling_service
from core.webhook_service import webhook_service
from core.batch_processor import get_batch_processor
from core.queue_manager import get_email_queue
from utils.config import EMAIL_INGESTOR_BATCH_SIZE, EMAIL_INGESTOR_MAX_WORKERS, DEFAULT_POLLING_INTERVAL, MONITOR_INTERVAL

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class EmailIngestionOrchestrator:
    
    def __init__(self):
        self.running = False
        self.current_session_id: Optional[str] = None
        self.batch_processor = None
        self._shutdown_event = asyncio.Event()
    
    async def start_session(
        self,
        polling_mode: TriggerMode = TriggerMode.SCHEDULED,
        polling_interval: int = DEFAULT_POLLING_INTERVAL,
        enable_webhook: bool = True,
        batch_size: int = EMAIL_INGESTOR_BATCH_SIZE,
        max_workers: int = EMAIL_INGESTOR_MAX_WORKERS
    ) -> bool:
        """Khởi động phiên làm việc"""
        try:
            if self.running:
                logger.info("[Orchestrator] Session already running")
                return False
            
            # Xử lý lỗi khi chạy lần đầu (Redis trống)
            try:
                session_status = session_manager.get_session_status()
                if not session_status or "state" not in session_status:
                    current_session_state = SessionState.TERMINATED.value
                else:
                    current_session_state = session_status["state"]
            except Exception as e:
                logger.warning(f"[Orchestrator] Warning: Could not read session state ({e}). Assuming fresh start.")
                current_session_state = SessionState.TERMINATED.value

            # Các trạng thái lỗi cần cleanup
            error_states = [
                SessionState.FAILED_TO_START.value,
                SessionState.SESSION_ERROR.value,
                SessionState.ERROR.value
            ]
            
            active_states = [
                SessionState.POLLING_ACTIVE.value,
                SessionState.WEBHOOK_ACTIVE.value,
                SessionState.BOTH_ACTIVE.value
            ]
            
            # Xử lý cleanup trạng thái cũ
            if current_session_state in error_states:
                logger.error(f"[Orchestrator] Recovering from error state: {current_session_state}")
                session_manager.recover_from_error(reason="orchestrator_startup_recovery")
                await asyncio.sleep(1)
            
            elif current_session_state in active_states:
                logger.info(f"[Orchestrator] Cleaning up active session: {current_session_state}")
                await self._cleanup_previous_session()
                session_manager.terminate_session(reason="previous_session_cleanup")
                await asyncio.sleep(1)
            
            # Bắt đầu session mới
            session_id = f"session_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
            config = SessionConfig(
                session_id=session_id,
                start_time=datetime.now(timezone.utc).isoformat(),
                polling_interval=polling_interval,
                webhook_enabled=enable_webhook,
                polling_mode=polling_mode.value
            )
            
            logger.info("=" * 70)
            logger.info(f"[Orchestrator] STARTING SESSION: {session_id}")
            logger.info(f"Mode: {polling_mode.value} | Interval: {polling_interval}s | Webhook: {enable_webhook}")
            logger.info("=" * 70)
            
            if not session_manager.start_session(config):
                logger.error("[Orchestrator] ERROR: Failed to start session manager")
                return False
            
            self.current_session_id = session_id
            self.running = True
            
            # Phase 1: Start Batch Processor
            logger.info("[Orchestrator] Starting Batch Processor...")
            self.batch_processor = get_batch_processor(batch_size=batch_size, max_workers=max_workers)
            if not self.batch_processor.start():
                raise Exception("Failed to start batch processor")
            
            # Phase 2: Start Webhook (nếu bật)
            if enable_webhook:
                logger.info("[Orchestrator] Starting Webhook Service...")
                try:
                    await webhook_service.start()
                except Exception as e:
                    logger.error(f"[Orchestrator] WARNING: Webhook start error: {e}")

            # Phase 3: Initial Poll
            if polling_mode == TriggerMode.SCHEDULED:
                logger.info("[Orchestrator] Performing initial poll...")
                await polling_service.poll_once()
                if enable_webhook:
                    session_manager.complete_initial_polling()
            logger.info("\n[Orchestrator] [SUCCESS] SESSION STARTED SUCCESSFULLY")
            return True
        
        except Exception as e:
            logger.error(f"[Orchestrator] CRITICAL ERROR in start_session: {e}")
            traceback.print_exc()
            session_manager.set_session_error(str(e), "startup_crash")
            await self._cleanup()
            return False
    
    async def _cleanup_previous_session(self):
        try:
            if polling_service.active: polling_service.stop()
            if webhook_service.active: await webhook_service.stop()
            if self.batch_processor and self.batch_processor.active: self.batch_processor.stop()
        except Exception: pass
    
    async def stop_session(self, reason: str = "user_requested"):
        if not self.running: return
        logger.info(f"\n[Orchestrator] STOPPING SESSION: {reason}")
        await self._cleanup()
        session_manager.terminate_session(reason)
        self.running = False
        self.current_session_id = None
    
    def get_status(self) -> dict:
        try:
            return {
                "running": self.running,
                "session": session_manager.get_session_status() or {},
                "polling": polling_service.get_status(),
                "webhook": webhook_service.get_status(),
                "queue": get_email_queue().get_stats(),
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
        except Exception as e:
            return {"error": str(e)}
            
    async def trigger_manual_poll(self) -> dict:
        if not self.running: return {"error": "No active session"}
        return await polling_service.poll_once()
    
    async def wait_for_session(self):
        if not self.running: return
        logger.info("[Orchestrator] Session running. Press CTRL+C to stop.")
        try:
            while self.running:
                await asyncio.wait_for(self._shutdown_event.wait(), timeout=MONITOR_INTERVAL)
        except (asyncio.TimeoutError, asyncio.CancelledError): pass
    
    async def _cleanup(self):
        if polling_service.active: polling_service.stop()
        if webhook_service.active: await webhook_service.stop()
        if self.batch_processor and self.batch_processor.active: self.batch_processor.stop()

    async def shutdown(self):
        self._shutdown_event.set()

orchestrator = EmailIngestionOrchestrator()

async def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    # (Giữ nguyên phần main nếu có, nhưng quan trọng là class ở trên)
    pass