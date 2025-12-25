"""
Posting Service Client
File: app/clients/posting_service_client.py
"""

from functools import lru_cache
from typing import Any, Dict, List, Optional

from app.config.http_client import HTTPClient
from app.config.settings import Settings
from app.utils.logging import get_logger

# from app.utils.tracer import trace_logger

logger = get_logger(__name__)


class ERPIntegrationServiceClient:
    """Client for communicating with Posting Service"""

    def __init__(self):
        settings = Settings()
        erp_settings = settings.erpintegrationservice
        self.http_client = HTTPClient(base_url=erp_settings.base_url, timeout=30.0)

    # =================================
    # Vendor Master
    # =================================

    async def get_vendor_master(
        self,
    ) -> List[Dict[str, Any]]:
        """
        Gọi API lấy dữ liệu Vendor Master Data từ ERP Integration Service.

        Args:
           None

        Returns:
            list[dict]: danh sách tất cả Vendors đang active
        """
        try:
            endpoint = "/api/v1/data-access/vendors/"

            response = await self.http_client.get(
                endpoint=endpoint,
            )

            return response or []

        except Exception as e:
            logger.error(f"Error fetching PO data from ERP Integration Service: {e}")
            return []

    # =================================
    # Purchase Order
    # =================================
    async def get_po_headers_by_dynamic_filters(
        self,
        filters: Optional[Dict[str, Any]] = None,
        fields: Optional[str] = None,
        po_numbers: Optional[List[str]] = None,
        is_active: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Gọi API lấy dữ liệu PO header từ ERP Integration Service với filter động.

        Args:
            filters: dict các filter động, ví dụ {"vendor_code": "V001", "company_code": ["1000", "2000"]}
            fields: chuỗi tên field cần lấy, ví dụ "po_number,vendor_code,company_code"
            po_numbers: danh sách PO cần lọc riêng (ưu tiên cao hơn filters)
            is_active: cờ lọc trạng thái ("Y"/"N")

        Returns:
            list[dict]: danh sách PO header với các field được chọn
        """
        try:
            endpoint = "/api/v1/data-access/purchase-orders/headers/dynamic-filters"
            params: Dict[str, Any] = {}

            # ✅ Gộp filters (tự động chuyển list thành chuỗi comma-separated)
            if filters:
                for key, value in filters.items():
                    if isinstance(value, list):
                        params[key] = ",".join(map(str, value))
                    else:
                        params[key] = str(value)

            # ✅ Các query param khác
            if po_numbers:
                params["po_numbers"] = ",".join(po_numbers)

            if fields:
                params["fields"] = fields

            if is_active:
                params["is_active"] = is_active

            # ✅ Gọi API GET với query params
            response = await self.http_client.get(
                endpoint=endpoint,
                params=params,  # <-- đúng: truyền dict để FastAPI đọc qua Query
            )

            return response or []

        except Exception as e:
            logger.error(f"Error fetching PO data from ERP Integration Service: {e}")
            return []

    async def get_purchase_order_by_id(self, po_id: str) -> Optional[Dict[str, Any]]:
        """
        Get PO item details from API

        Args:
            po_item_id: Purchase Order Item identifier

        Returns:
            PO item data or None if not found
        """
        try:
            logger.info(f"Fetching PO: {po_id}")

            response = await self.http_client.get(
                endpoint=f"/api/v1/data-access/purchase-orders/by-id/{po_id}"
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get PO {po_id}: {str(e)}")
            return None

    async def get_po_item(self, po_item_id: str) -> Optional[Dict[str, Any]]:
        """
        Get PO item details from API

        Args:
            po_item_id: Purchase Order Item identifier

        Returns:
            PO item data or None if not found
        """
        try:
            logger.info(f"Fetching PO item: {po_item_id}")

            response = await self.http_client.get(
                endpoint=f"/api/v1/data-access/purchase-orders/item/by-id/{po_item_id}"
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get PO item {po_item_id}: {str(e)}")
            return None

    async def get_po_items_by_po_id(self, po_id: str) -> Optional[List[Dict[str, Any]]]:
        """
        Get PO item details from API

        Args:
            po_id: Purchase Order identifier

        Returns:
            PO item data or None if not found
        """
        try:
            logger.info(f"Fetching items for PO: {po_id}")

            response = await self.http_client.get(
                endpoint=f"/api/v1/data-access/purchase-orders/items/by-po-id/{po_id}"
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get items for PO: {po_id}: {str(e)}")
            return None

    async def get_po_items_batch(
        self, po_ids: list[str]
    ) -> Optional[dict[str, List[Dict[str, Any]]]]:
        """
        Get PO item details from API

        Args:
            po_ids: Purchase Order identifier List

        Returns:
            PO items data or None if not found
        """
        try:
            logger.info(f"Fetching items for PO: {po_ids}")

            response = await self.http_client.get(
                endpoint="/api/v1/data-access/purchase-orders/items/by-po-ids",
                params={"po_ids": po_ids},
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get items for PO: {po_ids}: {str(e)}")
            return None

    # =================================
    # Goods Receipt
    # =================================

    async def get_gr_item(self, gr_item_id: str) -> Optional[Dict[str, Any]]:
        """
        Get GR item details from API

        Args:
            gr_item_id: Goods Receipt Item identifier

        Returns:
            GR item data or None if not found
        """
        try:
            logger.info(f"Fetching GR item: {gr_item_id}")

            response = await self.http_client.get(
                endpoint=f"/api/v1/data-access/goods-receipts/item/by-id/{gr_item_id}"
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get GR item {gr_item_id}: {str(e)}")
            return None

    async def get_gr_items_batch(
        self, po_refs: List[Dict[str, str]]
    ) -> Optional[List[Dict[str, Any]]]:
        """
        Batch fetch GR items by multiple PO references

        Args:
            po_refs: List of dicts with format:
                [
                    {"po_number": "4500000000", "po_item_number": "10"},
                    {"po_number": "4500000001", "po_item_number": "20"},
                    ...
                ]

        Returns:
            List of GR item dicts (each record includes PO ref + GR data)
            or None if API call fails.
        """
        try:
            if not po_refs:
                logger.warning("Empty po_refs list passed to get_gr_items_batch()")
                return []

            logger.info(f"Batch fetching GR items for {len(po_refs)} PO references")

            # Gọi API batch
            response = await self.http_client.post(
                endpoint="/api/v1/data-access/goods-receipts/items/by-po-refs",
                json_data={"po_refs": po_refs},
            )

            logger.debug(f"Batch GR fetch successful: received {len(response)} records")

            return response

        except Exception as e:
            logger.error(f"Failed to batch fetch GR items: {str(e)}")
            return None

    async def get_gr_items_by_po_reference(
        self, po_number: str, po_item_number: str
    ) -> Optional[List[Dict[str, Any]]]:
        """
        Get GR item details from API

        Args:
            po_number: PO Number
            po_item_number: PO item number

        Returns:
            GR item data or None if not found
        """
        try:
            logger.info(f"Fetching GR items for PO: {po_number}")

            response = await self.http_client.get(
                endpoint=f"/api/v1/data-access/goods-receipts/items/po-reference/{po_number}/{po_item_number}"
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get GR items for PO {po_number}: {str(e)}")
            return None

    # =================================
    # Invoice
    # =================================
    async def get_invoice_headers_by_dynamic_filters(
        self,
        filters: Optional[Dict[str, Any]] = None,
        fields: Optional[str] = None,
        invoice_ids: Optional[List[str]] = None,
        is_active: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Gọi API lấy dữ liệu Invoice header từ ERP Integration Service với filter động.

        Args:
            filters: dict các filter động, ví dụ {"vendor_code": "V001", "company_code": ["1000", "2000"]}
            fields: chuỗi tên field cần lấy, ví dụ "po_number,vendor_code,company_code"
            invoice_ids: danh sách invoice id cần lọc riêng (ưu tiên cao hơn filters)
            is_active: cờ lọc trạng thái (True/False)

        Returns:
            list[dict]: danh sách Invoice header với các field được chọn
        """
        try:
            endpoint = "/api/v1/data-access/invoices/headers/dynamic-filters"
            params: Dict[str, Any] = {}

            # ✅ Gộp filters (tự động chuyển list thành chuỗi comma-separated)
            if filters:
                for key, value in filters.items():
                    if isinstance(value, list):
                        params[key] = ",".join(map(str, value))
                    else:
                        params[key] = str(value)

            # ✅ Các query param khác
            if invoice_ids:
                params["invoice_id"] = ",".join(invoice_ids)

            if fields:
                params["fields"] = fields

            if is_active:
                params["is_active"] = is_active

            # ✅ Gọi API GET với query params
            response = await self.http_client.get(
                endpoint=endpoint,
                params=params,
            )

            return response or []

        except Exception as e:
            logger.error(f"Error fetching PO data from ERP Integration Service: {e}")
            return []

    async def get_invoice_items_batch(
        self, invoice_ids: list[str]
    ) -> Optional[dict[str, List[Dict[str, Any]]]]:
        """
        Get PO item details from API

        Args:
            po_ids: Purchase Order identifier List

        Returns:
            PO items data or None if not found
        """
        try:
            logger.info(f"Fetching items for PO: {invoice_ids}")

            response = await self.http_client.get(
                endpoint="/api/v1/data-access/invoices/items/by-invoice-ids",
                params={"invoice_ids": invoice_ids},
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get items for PO: {invoice_ids}: {str(e)}")
            return None

    async def get_invoice_by_header_id(
        self, invoice_id: str
    ) -> Optional[dict[str, Any]]:
        """
        Get Invoice with item details from API

        Args:
            invoice_id: Invoice Header identifier

        Returns:
            Invoice with item details or None if not found
        """
        try:
            logger.info(f"Fetching invoice: {invoice_id}")

            response = await self.http_client.get(
                endpoint=f"/api/v1/data-access/invoices/{invoice_id}"
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get invoice {invoice_id}: {str(e)}")
            return None

    async def get_invoices_batch(
        self, invoice_ids: list[str]
    ) -> Optional[list[dict[str, Any]]]:
        """
        Get Invoice with item details from API

        Args:
            invoice_id: Invoice Header identifier

        Returns:
            Invoice with item details or None if not found
        """
        try:
            logger.info(f"Fetching invoice: {invoice_ids}")

            response = await self.http_client.get(
                endpoint="/api/v1/data-access/invoices/batch",
                params={"invoice_ids": invoice_ids},
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get invoice {invoice_ids}: {str(e)}")
            return None

    async def get_invoice_header_by_header_id(
        self, invoice_id: str
    ) -> Optional[dict[str, Any]]:
        """
        Get Invoice Item from API

        Args:
            invoice_item_id: Invoice Item identifier

        Returns:
            Invoice item details or None if not found
        """
        try:
            logger.info(f"Fetching invoice: {invoice_id}")

            response = await self.http_client.get(
                endpoint=f"/api/v1/data-access/invoices/{invoice_id}"
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get invoice {invoice_id}: {str(e)}")
            return None

    async def get_invoice_item_by_item_id(
        self, invoice_item_id: str
    ) -> Optional[dict[str, Any]]:
        """
        Get Invoice Item from API

        Args:
            invoice_item_id: Invoice Item identifier

        Returns:
            Invoice item details or None if not found
        """
        try:
            logger.info(f"Fetching invoice: {invoice_item_id}")

            response = await self.http_client.get(
                endpoint=f"/api/v1/data-access/invoices/items/{invoice_item_id}"
            )

            return response

        except Exception as e:
            logger.error(f"Failed to get invoice {invoice_item_id}: {str(e)}")
            return None

    async def update_invoice_header(
        self, invoice_id: str, update_data: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """
        Update invoice header via API

        Args:
            invoice_id: Invoice Header identifier
            update_data: Dictionary containing fields to update (InvoiceHeaderUpdate format)
                Example: {
                    "company_code": "1000",
                    "matching_status": "matched",
                    "approval_status": "approved",
                    "matching_score": 0.95,
                    "updated_by": "system"
                }

        Returns:
            Updated invoice header data or None if failed

        Raises:
            Exception: If the API call fails
        """
        try:
            logger.info(f"Updating invoice header: {invoice_id}")

            response = await self.http_client.put(
                endpoint=f"/api/v1/data-access/invoices/{invoice_id}",
                json_data=update_data,
            )

            logger.info(f"Successfully updated invoice header: {invoice_id}")
            return response

        except Exception as e:
            logger.error(
                f"Failed to update invoice header {invoice_id}: {str(e)}", exc_info=True
            )
            return None

    async def update_invoice_item(
        self, invoice_item_id: str, update_data: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """
        Update invoice item via API

        Args:
            invoice_item_id: Invoice Item identifier
            update_data: Dictionary containing fields to update (InvoiceItemUpdate format)
                Example: {
                    "matching_status": "matched",
                    "line_matching_score": 0.95,
                    "variance_amount": 100.00,
                    "variance_percentage": 2.5,
                    "tolerance_status": "within_tolerance",
                    "updated_by": "system"
                }

        Returns:
            Updated invoice item data or None if failed

        Raises:
            Exception: If the API call fails
        """
        try:
            logger.info(f"Updating invoice item: {invoice_item_id}")

            response = await self.http_client.put(
                endpoint=f"/api/v1/data-access/invoices/items/{invoice_item_id}",
                json_data=update_data,
            )

            logger.info(f"Successfully updated invoice item: {invoice_item_id}")
            return response

        except Exception as e:
            logger.error(
                f"Failed to update invoice item {invoice_item_id}: {str(e)}",
                exc_info=True,
            )
            return None

    # =================================
    # Post Queue
    # =================================
    async def create_post_queue(
        self, queue_data: Dict[str, Any], items_data: list[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Create a new posting queue with items

        Args:
            queue_data: Queue header data (PostQueueCreate format)
            items_data: List of queue items (PostQueueItemCreate format)

        Returns:
            Response from posting service containing queue_id

        Raises:
            HTTPException: If the API call fails
        """
        try:
            request_body = {"queue_data": queue_data, "items_data": items_data}

            logger.info(
                f"Creating post queue via API for invoice: {queue_data.get('invoice_id')}"
            )

            response = await self.http_client.post(
                endpoint="/api/v1/post-queue/queues",
                json_data=request_body,
                params={"user_id": "service_matching"},
            )

            logger.info(f"Successfully created post queue: {response.get('queue_id')}")

            return response

        except Exception as e:
            logger.error(
                f"Failed to create post queue via API: {str(e)}", exc_info=True
            )
            raise

    async def get_post_queue(self, queue_id: str) -> Dict[str, Any]:
        """
        Get posting queue by ID

        Args:
            queue_id: Queue identifier

        Returns:
            Queue data from posting service
        """
        try:
            logger.info(f"Fetching post queue: {queue_id}")

            response = await self.http_client.get(
                endpoint=f"/api/v1/post-queue/queues/{queue_id}"
            )

            return response

        except Exception as e:
            logger.error(f"Failed to fetch post queue {queue_id}: {str(e)}")
            raise

    async def update_post_queue_status(
        self, queue_id: str, status: str, error_message: str = ""
    ) -> Dict[str, Any]:
        """
        Update posting queue status

        Args:
            queue_id: Queue identifier
            status: New status value
            error_message: Optional error message if status is failed

        Returns:
            Updated queue data
        """
        try:
            update_data = {"posting_status": status}
            if error_message:
                update_data["error_message"] = error_message

            logger.info(f"Updating post queue {queue_id} status to: {status}")

            response = await self.http_client.put(
                endpoint=f"/api/v1/post-queue/queues/{queue_id}/status",
                json_data=update_data,
            )

            return response

        except Exception as e:
            logger.error(f"Failed to update post queue {queue_id} status: {str(e)}")
            raise


@lru_cache()
def get_erp_integration_service_client() -> ERPIntegrationServiceClient:
    """Get singleton instance of PostingServiceClient"""
    return ERPIntegrationServiceClient()
