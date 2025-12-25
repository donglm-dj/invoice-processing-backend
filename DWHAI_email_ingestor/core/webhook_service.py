"""
Webhook Service
Xử lý email theo cơ chế webhook với ngrok tunnel riêng biệt
FIXED: Removed Emojis to prevent UnicodeEncodeError on Windows
"""
import asyncio
import httpx
import threading
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict
from pyngrok import ngrok
import psutil
import time
from core.session_manager import session_manager
from core.queue_manager import get_email_queue
from core.token_manager import get_access_token
from cache.redis_manager import get_redis_storage
from utils.config import (
    GRAPH_API_RATE_LIMIT_THRESHOLD,
    GRAPH_API_RATE_LIMIT_WINDOW_SECONDS,
    GRAPH_API_RATE_LIMIT_RETRY_DELAY_SECONDS,
    GRAPH_API_MAX_RETRIES,
    GRAPH_API_INITIAL_BACKOFF_SECONDS,
    GRAPH_API_BACKOFF_FACTOR,
    NGROK_AUTHTOKEN
)
from utils.api_retry import api_retry

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class WebhookService:
    """Dịch vụ webhook cho email notifications"""
    
    GRAPH_URL = "https://graph.microsoft.com/v1.0"
    WEBHOOK_PORT = 8100  # Port riêng cho webhook
    RATE_LIMIT_KEY = "graph_api_webhook"
    
    def __init__(self):
        self.active = False
        self.public_url: Optional[str] = None
        self.subscription_id: Optional[str] = None
        self.queue = get_email_queue()
        self.ngrok_tunnel = None
        self.error_count = 0
        self.max_errors = 5
        self.app = None
        self.server_process = None
        self.redis = get_redis_storage()
        self._stop_event = threading.Event()

    def _check_and_wait_for_rate_limit(self) -> bool:
        """Check rate limit before making Graph API call."""
        allowed, current_count = self.redis.check_rate_limit(
            key=self.RATE_LIMIT_KEY,
            limit=GRAPH_API_RATE_LIMIT_THRESHOLD,
            window=GRAPH_API_RATE_LIMIT_WINDOW_SECONDS
        )
        
        if not allowed:
            logger.info(f"[WebhookService] Rate limit exceeded ({current_count}/{GRAPH_API_RATE_LIMIT_THRESHOLD})")
            logger.info(f"[WebhookService] Pausing for {GRAPH_API_RATE_LIMIT_RETRY_DELAY_SECONDS}s before retry...")
            if self._stop_event.wait(timeout=GRAPH_API_RATE_LIMIT_RETRY_DELAY_SECONDS):
                return False
            return self._check_and_wait_for_rate_limit()
        return True

    async def start(self) -> bool:
        """Khởi động webhook service"""
        if self.active:
            logger.info("[WebhookService] Already active")
            return False
        
        try:
            logger.info(f"[WebhookService] Starting on port {self.WEBHOOK_PORT}...")
            
            # Step 1: Kill existing processes
            self._kill_port_process(self.WEBHOOK_PORT)
            self._kill_existing_ngrok()
            
            # Step 2: Start ngrok tunnel
            self.public_url = self._start_ngrok()
            logger.info(f"[WebhookService] Public URL: {self.public_url}")
            
            # Step 3: Start FastAPI server
            self._start_fastapi_server()
            time.sleep(3)  # Đợi server khởi động
            
            # Step 4: Create subscription
            self.subscription_id = await self._create_subscription()
            if not self.subscription_id:
                raise Exception("Failed to create subscription")
            
            logger.info(f"[WebhookService] Subscription created: {self.subscription_id}")
            
            # Step 5: Start renewal watcher
            self._start_renewal_watcher()
            
            self.active = True
            self.error_count = 0
            
            logger.info("[WebhookService] Started successfully")
            return True
        
        except Exception as e:
            logger.error(f"[WebhookService] Start error: {e}")
            await self.stop()
            return False
    
    async def stop(self):
        """Dừng webhook service"""
        if not self.active:
            return
        
        logger.info("[WebhookService] Stopping...")
        
        # Delete subscription
        if self.subscription_id:
            try:
                await self._delete_subscription()
            except Exception as e:
                logger.error(f"[WebhookService] Error deleting subscription: {e}")
        
        # Stop FastAPI server
        if self.server_process:
            try:
                logger.info("[WebhookService] Stopping FastAPI server...")
                self.server_process.terminate()
                try:
                    self.server_process.wait(timeout=5)
                except:
                    self.server_process.kill()
                logger.info("[WebhookService] [OK] FastAPI server stopped")
            except Exception as e:
                logger.error(f"[WebhookService] Error stopping server: {e}")
            finally:
                self.server_process = None
        
        # Close ngrok tunnel
        if self.ngrok_tunnel:
            try:
                ngrok.disconnect(self.ngrok_tunnel.public_url)
                logger.info("[WebhookService] [OK] Ngrok tunnel closed")
            except Exception as e:
                logger.error(f"[WebhookService] Error closing ngrok: {e}")
            finally:
                self.ngrok_tunnel = None
        
        self.active = False
        logger.info("[WebhookService] Stopped")
    
    async def handle_notification(self, notification_data: Dict) -> Dict:
        """Xử lý notification từ Microsoft Graph"""
        try:
            enqueued_count = 0
            skipped_count = 0
            notifications = notification_data.get("value", [])
            
            seen_ids = set()
            unique_notifications = []
            
            for notif in notifications:
                msg_id = notif.get("resourceData", {}).get("id")
                if not msg_id: continue
                if msg_id in seen_ids: continue
                seen_ids.add(msg_id)
                unique_notifications.append((msg_id, notif))
            
            for msg_id, notif in unique_notifications:
                if self.queue.is_in_queue(msg_id):
                    skipped_count += 1
                    continue
                
                if session_manager.is_email_processed(msg_id):
                    skipped_count += 1
                    continue
                
                message = await self._fetch_email_detail(msg_id)
                if message:
                    enqueued_id = self.queue.enqueue(msg_id, message)
                    if enqueued_id:
                        session_manager.register_pending_email(msg_id)
                        enqueued_count += 1
                        logger.info(f"[WebhookService] [OK] Enqueued: {msg_id[:50]}...")
                        asyncio.create_task(self._mark_as_read(enqueued_id))
                    else:
                        skipped_count += 1
            
            if enqueued_count > 0 or skipped_count > 0:
                logger.info(f"[WebhookService] Notification batch: {enqueued_count} enqueued, {skipped_count} skipped")
            
            self.error_count = 0
            return {"status": "success", "enqueued": enqueued_count, "skipped": skipped_count}
        
        except Exception as e:
            logger.error(f"[WebhookService] Notification handling error: {e}")
            self.error_count += 1
            if self.error_count >= self.max_errors:
                self._activate_fallback()
            return {"status": "error", "error": str(e)}
        
    def _activate_fallback(self):
        logger.error(f"[WebhookService] Too many errors ({self.error_count}), activating fallback")
        session_manager.activate_fallback_polling(reason=f"webhook_errors_{self.error_count}")
        from core.polling_service import polling_service, TriggerMode
        polling_service.start(mode=TriggerMode.FALLBACK, interval=300)
    
    @api_retry(max_retries=GRAPH_API_MAX_RETRIES, initial_backoff=GRAPH_API_INITIAL_BACKOFF_SECONDS, backoff_factor=GRAPH_API_BACKOFF_FACTOR)
    async def _fetch_email_detail(self, message_id: str) -> Optional[Dict]:
        token = get_access_token()
        headers = {"Authorization": f"Bearer {token}"}
        url = f"{self.GRAPH_URL}/me/messages/{message_id}"
        
        if not self._check_and_wait_for_rate_limit(): return None
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(url, headers=headers, timeout=10)            
            if resp.status_code == 200: return resp.json()
        except httpx.RequestError as e:
            logger.error(f"[WebhookService] Fetch email error: {e}")
            return None
    
    @api_retry(max_retries=GRAPH_API_MAX_RETRIES, initial_backoff=GRAPH_API_INITIAL_BACKOFF_SECONDS, backoff_factor=GRAPH_API_BACKOFF_FACTOR)
    async def _mark_as_read(self, message_id: str):
        token = get_access_token()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        url = f"{self.GRAPH_URL}/me/messages/{message_id}"
        body = {"isRead": True}

        try:
            if not self._check_and_wait_for_rate_limit(): return
            async with httpx.AsyncClient() as client:
                await client.patch(url, headers=headers, json=body, timeout=10)
            logger.info(f"[WebhookService] [OK] Marked {message_id} as read.")
        except httpx.RequestError as e:
            logger.error(f"[WebhookService] [ERROR] Failed to mark {message_id} as read: {e}")
    
    def _start_ngrok(self) -> str:
        try:
            if NGROK_AUTHTOKEN: ngrok.set_auth_token(NGROK_AUTHTOKEN)
            self.ngrok_tunnel = ngrok.connect(self.WEBHOOK_PORT, bind_tls=True, proto="http")
            time.sleep(1.5)
            return self.ngrok_tunnel.public_url
        except Exception as e:
            raise Exception(f"Failed to start ngrok: {e}")
    
    def _kill_existing_ngrok(self):
        for proc in psutil.process_iter(['pid', 'name']):
            try:
                if proc.info['name'] and "ngrok" in proc.info['name'].lower():
                    proc.kill()
            except Exception: pass
    
    def _kill_port_process(self, port: int):
        for proc in psutil.process_iter(['pid', 'name']):
            try:
                for conn in proc.net_connections():
                    if conn.laddr.port == port:
                        logger.info(f"[WebhookService] Killing process on port {port}")
                        proc.kill()
                        time.sleep(2)
                        break
            except Exception: pass
    
    def _start_fastapi_server(self):
        import subprocess
        import sys
        import os
        
        logger.info(f"[WebhookService] Starting FastAPI server on port {self.WEBHOOK_PORT}...")
        try:
            current_file = os.path.abspath(__file__)
            core_dir = os.path.dirname(current_file)
            working_dir = os.path.dirname(core_dir)
            
            logger.info(f"[WebhookService] Working directory: {working_dir}")
            python_exe = sys.executable
            logger.info(f"[WebhookService] Python executable: {python_exe}")
            
            cmd = [
                python_exe, "-m", "uvicorn", "api.webhook_app:app",
                "--host", "0.0.0.0", "--port", str(self.WEBHOOK_PORT), "--log-level", "info"
            ]
            logger.info(f"[WebhookService] Command: {' '.join(cmd)}")
            
            self.server_process = subprocess.Popen(
                cmd, cwd=working_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            logger.info(f"[WebhookService] Process started (PID: {self.server_process.pid})")
            
            import socket
            max_retries = 15
            retry_delay = 2
            
            for attempt in range(1, max_retries + 1):
                if self.server_process.poll() is not None:
                    stdout, stderr = self.server_process.communicate()
                    logger.error(f"[WebhookService] [ERROR] Server process died during startup!")
                    logger.error(f"STDOUT: {stdout.decode('utf-8', errors='ignore')}")
                    logger.error(f"STDERR: {stderr.decode('utf-8', errors='ignore')}")
                    raise Exception("FastAPI server process terminated unexpectedly")
                
                time.sleep(retry_delay)
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                result = sock.connect_ex(('localhost', self.WEBHOOK_PORT))
                sock.close()
                
                if result == 0:
                    logger.info(f"[WebhookService] [OK] FastAPI server is ready on port {self.WEBHOOK_PORT}")
                    return
                if attempt < max_retries:
                    logger.info(f"[WebhookService] Attempt {attempt}/{max_retries}: Waiting for server...")
            
            raise Exception(f"FastAPI server did not become ready after {max_retries * retry_delay}s")
        except Exception as e:
            logger.error(f"[WebhookService] [ERROR] Failed to start FastAPI server: {e}")
            import traceback
            logger.error(traceback.format_exc())
            raise
            
    @api_retry(max_retries=GRAPH_API_MAX_RETRIES, initial_backoff=GRAPH_API_INITIAL_BACKOFF_SECONDS, backoff_factor=GRAPH_API_BACKOFF_FACTOR)
    async def _create_subscription(self) -> Optional[str]:
        token = get_access_token()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        notification_url = f"{self.public_url}/webhook/notifications"
        exp = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
        payload = {
            "changeType": "created", "notificationUrl": notification_url,
            "resource": "me/mailfolders('inbox')/messages",
            "expirationDateTime": exp, "clientState": "webhook_secret_state"
        }
        try:
            if not self._check_and_wait_for_rate_limit(): return None
            async with httpx.AsyncClient() as client:
                resp = await client.post(f"{self.GRAPH_URL}/subscriptions", headers=headers, json=payload, timeout=30)            
            if resp.status_code == 201:
                data = resp.json()
                session_manager.redis.save_subscription(data)
                return data.get("id")
            logger.error(f"[WebhookService] Subscription creation failed: {resp.text}")
            return None
        except httpx.RequestError as e:
            logger.error(f"[WebhookService] Subscription error: {e}")
            return None

    @api_retry(max_retries=GRAPH_API_MAX_RETRIES, initial_backoff=GRAPH_API_INITIAL_BACKOFF_SECONDS, backoff_factor=GRAPH_API_BACKOFF_FACTOR)
    async def _delete_subscription(self):
        if not self.subscription_id: return
        token = get_access_token()
        headers = {"Authorization": f"Bearer {token}"}
        try:
            if not self._check_and_wait_for_rate_limit(): return
            async with httpx.AsyncClient() as client:
                await client.delete(f"{self.GRAPH_URL}/subscriptions/{self.subscription_id}", headers=headers, timeout=10)            
                logger.info("[WebhookService] Subscription deleted")
        except httpx.RequestError as e:
            logger.error(f"[WebhookService] Delete subscription error: {e}")
    
    @api_retry(max_retries=GRAPH_API_MAX_RETRIES, initial_backoff=GRAPH_API_INITIAL_BACKOFF_SECONDS, backoff_factor=GRAPH_API_BACKOFF_FACTOR)
    async def _renew_subscription(self) -> bool:
        if not self.subscription_id: return False
        token = get_access_token()
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        new_exp = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
        payload = {"expirationDateTime": new_exp}
        try:
            if not self._check_and_wait_for_rate_limit(): return False
            async with httpx.AsyncClient() as client:
                resp = await client.patch(f"{self.GRAPH_URL}/subscriptions/{self.subscription_id}", headers=headers, json=payload, timeout=10)            
            if resp.status_code == 200:
                logger.info(f"[WebhookService] Subscription renewed until {new_exp}")
                return True
            return False
        except httpx.RequestError as e:
            logger.error(f"[WebhookService] Renew error: {e}")
            return False
    
    def _start_renewal_watcher(self):
        async def renewal_loop():
            check_interval = 300
            threshold_hours = 1
            while self.active:
                try:
                    await asyncio.sleep(check_interval)
                    if not self._check_and_wait_for_rate_limit(): continue
                    token = get_access_token()
                    headers = {"Authorization": f"Bearer {token}"}
                    async with httpx.AsyncClient() as client:
                        resp = await client.get(f"{self.GRAPH_URL}/subscriptions/{self.subscription_id}", headers=headers, timeout=10)
                    if resp.status_code != 200:
                        logger.info("[WebhookService] Subscription not found, recreating...")
                        self.subscription_id = await self._create_subscription()
                        continue
                    sub = resp.json()
                    exp_dt = datetime.fromisoformat(sub.get("expirationDateTime").replace("Z", "+00:00"))
                    if (exp_dt - datetime.now(timezone.utc)).total_seconds() / 3600 < threshold_hours:
                        logger.info(f"[WebhookService] Renewing...")
                        await self._renew_subscription()
                except Exception as e:
                    logger.error(f"[WebhookService] Renewal watcher error: {e}")
        asyncio.create_task(renewal_loop())
    
    def get_status(self) -> Dict:
        return {
            "active": self.active, "public_url": self.public_url,
            "subscription_id": self.subscription_id, "error_count": self.error_count,
            "port": self.WEBHOOK_PORT
        }
webhook_service = WebhookService()