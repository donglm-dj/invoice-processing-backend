"""
Unified Email Processor
Xử lý email thống nhất cho cả polling và webhook
Đảm bảo không duplicate, không bỏ sót
"""
import json
import os
import base64
import httpx
import logging
from typing import List, Dict, Optional
from core.session_manager import session_manager
from utils.config import (
    ATTACH_DIR,
    SPAM_PATTERNS
)
from utils.rabbitmq import RabbitMQConnection

from core.token_manager import get_access_token

logger = logging.getLogger(__name__)

class EmailProcessor:
    """Core processor xử lý email"""
    
    def __init__(self, rabbitmq_connection: Optional[RabbitMQConnection] = None):
        """
        Args:
            rabbitmq_connection: Optional RabbitMQ connection (for testing)
        """
        self.client = httpx.Client(timeout=10)
        
        # ✅ Allow injecting mock connection from the outside
        self.rabbitmq_connection = rabbitmq_connection or RabbitMQConnection()
        
        os.makedirs(ATTACH_DIR, exist_ok=True)

    def _get_auth_headers(self) -> Dict[str, str]:
        """Dynamically gets a valid token and prepares auth headers."""
        token = get_access_token()
        return {"Authorization": f"Bearer {token}"}
    
    def process_email(self, message: Dict, source: str = "unknown") -> Optional[Dict]:
        """Xử lý một email và trả về metadata nếu thành công."""
        msg_id = message.get("id")
        if not msg_id:
            logger.warning("[MS1_INGEST] Missing message ID")
            return None

        if session_manager.is_email_processed(msg_id):
            logger.info(f"[MS1_INGEST] Email {msg_id[:8]}... already processed, skipping")
            return None

        subject = message.get("subject", "")
        sender = message.get("from", {}).get("emailAddress", {}).get("address", "")
        has_attachments = message.get("hasAttachments", False)
        
        logger.info(f"[MS1_INGEST] 📧 Processing Email ID: {msg_id[:8]}...")
        logger.info(f"[MS1_INGEST]    Subject: {subject}")
        logger.info(f"[MS1_INGEST]    From: {sender}")
        logger.info(f"[MS1_INGEST]    Has Attachments: {has_attachments}")

        try:
            if self._is_spam(sender):
                logger.warning(f"[MS1_INGEST] ⚠️  SPAM detected for {msg_id[:8]}..., moving to junk")
                self._move_to_junk(msg_id)
                session_manager.register_processed_email(msg_id)
                return None  # Spam emails don't produce metadata

            self._save_attachments(msg_id)
            
            # This now returns the metadata payload
            metadata = self._prepare_persistence_payload(message)
            
            session_manager.register_processed_email(msg_id)
            
            # Publish metadata to RabbitMQ
            metadata_json = json.dumps(metadata, indent=2, ensure_ascii=False)
            logger.info(f"[MS1_INGEST] 📤 Publishing to queue.for_extraction:")
            logger.info(f"[MS1_INGEST] {metadata_json}")
            
            self.rabbitmq_connection.publish(
                exchange="email_exchange",
                routing_key="email.to.extractor",
                body=json.dumps(metadata)
            )
            
            logger.info(f"[MS1_INGEST] ✅ Email {msg_id[:8]}... processed & sent to queue.for_extraction")
            return metadata

        except Exception as e:
            logger.error(f"[MS1_INGEST] ❌ Error processing {msg_id[:8]}...: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None
    
    def batch_process_emails(self, messages: List[Dict], source: str = "polling") -> Dict:
        """Xử lý batch emails"""
        result = {
            "total": len(messages),
            "success": 0,
            "failed": 0,
            "skipped": 0
        }
        
        for msg in messages:
            msg_id = msg.get("id")
            
            if session_manager.is_email_processed(msg_id):
                result["skipped"] += 1
                continue
            
            session_manager.register_pending_email(msg_id)
            
            if self.process_email(msg, source=source):
                result["success"] += 1
            else:
                result["failed"] += 1
        
        return result
    
    def _is_spam(self, sender: str) -> bool:
        """Kiểm tra spam"""
        return any(pattern in sender for pattern in SPAM_PATTERNS)
    
    def _move_to_junk(self, message_id: str):
        """Di chuyển email vào Junk"""
        move_url = f"https://graph.microsoft.com/v1.0/me/messages/{message_id}/move"
        move_body = {"destinationId": "junkemail"}
        try:
            headers = self._get_auth_headers()
            self.client.post(move_url, json=move_body, headers=headers)
        except Exception as e:
            logger.error(f"[MS1_INGEST] Move to junk error: {e}")
    
    def _sanitize_filename(self, filename: str) -> str:
        """Loại bỏ các ký tự không hợp lệ trong tên file"""
        import re
        # Thay thế các ký tự không an toàn bằng underscore
        sanitized = re.sub(r'[<>:"/\\|?*]', '_', filename)
        # Giới hạn độ dài tên file (để tránh path quá dài)
        max_len = 100
        if len(sanitized) > max_len:
            name, ext = os.path.splitext(sanitized)
            sanitized = name[:max_len - len(ext)] + ext
        return sanitized

    def _save_attachments(self, message_id: str):
        """Lưu file đính kèm với tên unique để tránh ghi đè khi có nhiều attachments"""
        url = f"https://graph.microsoft.com/v1.0/me/messages/{message_id}/attachments"
        try:
            headers = self._get_auth_headers()
            resp = self.client.get(url, headers=headers)
            if resp.status_code != 200:
                return
            
            attachments = resp.json().get("value", [])
            for idx, att in enumerate(attachments):
                if att.get("@odata.type") == "#microsoft.graph.fileAttachment":
                    original_name = att.get("name", "unknown_file")
                    content_bytes = att.get("contentBytes")
                    
                    if content_bytes:
                        # Sanitize filename: remove special chars, keep extension
                        _, ext = os.path.splitext(original_name)
                        if not ext:
                            ext = ".bin"
                        
                        # Sanitize the base filename (remove special chars except alphanumeric, _, -)
                        base_name = os.path.splitext(original_name)[0]
                        sanitized_name = "".join(c if c.isalnum() or c in ('_', '-') else '_' for c in base_name)
                        # Truncate to avoid overly long filenames
                        sanitized_name = sanitized_name[:50]
                        
                        # Format: {email_id}_{index}_{sanitized_filename}{ext}
                        att_filename = f"{message_id}_{idx}_{sanitized_name}{ext}"
                        att_path = os.path.join(ATTACH_DIR, att_filename)
                        
                        with open(att_path, "wb") as f:
                            f.write(base64.b64decode(content_bytes))
                        
                        logger.info(f"[MS1_INGEST] 📎 Attachment saved: {att_path}")
        except Exception as e:
            logger.error(f"[MS1_INGEST] Save attachments error: {e}")
    
    def _prepare_persistence_payload(self, message: Dict) -> Dict:
        """Chuẩn bị metadata để gửi đến MS4 Persistence."""
        sender_address = message.get("from", {}).get("emailAddress", {}).get("address", "")
        recipient_address = message.get("toRecipients", [{}])[0].get("emailAddress", {}).get("address", "")
        attachment_name = None
        if message.get("hasAttachments", False):
            attachment_name = "attachments_exist" 

        metadata = {
            "email_id": message.get("id"),
            "sender": sender_address,
            "recipient": recipient_address,
            "subject": message.get("subject"),
            "received_date": message.get("receivedDateTime"),
            "outlook_email_link": message.get("webLink"),  # Outlook web link for archival
            "attachment_name": attachment_name,
            "status": "processed"
        }
        return metadata
    
    def close(self):
        """Closes the httpx client and RabbitMQ connection."""
        self.client.close()
        if hasattr(self.rabbitmq_connection, 'close'):
            self.rabbitmq_connection.close()
        logger.info("[MS1_INGEST] HTTPX client closed.")