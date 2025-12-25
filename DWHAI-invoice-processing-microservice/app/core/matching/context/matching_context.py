"""
Matching Process Context

Central context manager for batch invoice matching operations.
Provides caching and prefetching to optimize API calls.

Key Responsibilities:
- Phase 1: Prefetch all invoices in batch
- Phase 2: Batch vendor mapping
- Phase 3: Prefetch common PO headers by vendor
- Rule Caching: Cache rule and matching_type per invoice
- Phase 5: Cache PO items for candidates (to be added)
- Phase 7: Cache GR items for 3-way matching (to be added)

Phase 1 Implementation - Foundation + Phase 1,2,3 + Rule Caching
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.clients.client_erp_integration_service import ERPIntegrationServiceClient
from app.core.mapping.vendor_mapper import VendorMapper
from app.core.matching.context.base_cache import BaseCache
from app.utils.exceptions import (
    DataAccessError,
    ErrorCategory,
    ErrorSeverity,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


# ==================== CACHE CONTAINERS ====================


@dataclass
class InvoiceDataCache:
    """
    Cache for Invoice data (header + items) with indexed access
    - headers: Dict[invoice_id -> header] for O(1) header lookup
    - items: Dict[invoice_item_id -> item] for O(1) item lookup
    - items_by_invoice: Dict[invoice_id -> [item_ids]] for invoice->items lookup

    Benefits:
    - Consistent with PODataCache/GRDataCache design
    - O(1) item access without knowing invoice_id
    - Easy to add helper methods
    - Supports batch operations
    """

    # Invoice Headers: invoice_id → header_data
    headers: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Invoice Items: invoice_item_id → item_data
    items: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Index: invoice_id → [item_ids] (for quick lookup)
    items_by_invoice: Dict[str, List[str]] = field(default_factory=dict)

    def add_header(self, header: Dict[str, Any]) -> None:
        """Add invoice header to cache"""
        invoice_id = header.get("invoice_id")
        if not invoice_id:
            return

        self.headers[invoice_id] = header

    def add_items(self, invoice_id: str, items: List[Dict[str, Any]]) -> None:
        """Add invoice items for a specific invoice"""
        item_ids = []
        for item in items:
            item_id = item.get("invoice_item_id")
            if not item_id:
                continue

            self.items[item_id] = item
            item_ids.append(item_id)

        if invoice_id not in self.items_by_invoice:
            self.items_by_invoice[invoice_id] = []
        self.items_by_invoice[invoice_id] = item_ids

    def get_header(self, invoice_id: str) -> Optional[Dict[str, Any]]:
        """Get invoice header by ID (O(1))"""
        return self.headers.get(invoice_id)

    def get_item(self, invoice_item_id: str) -> Optional[Dict[str, Any]]:
        """
        ⭐ Get invoice item by ID (O(1) - NOW CONSISTENT WITH PO/GR!)

        This is the main improvement - direct item access without invoice_id
        """
        return self.items.get(invoice_item_id)

    def get_items_for_invoice(self, invoice_id: str) -> List[Dict[str, Any]]:
        """Get all items for a specific invoice (O(1) index + O(n) retrieval)"""
        item_ids = self.items_by_invoice.get(invoice_id, [])
        return [self.items[item_id] for item_id in item_ids if item_id in self.items]

    def has_header(self, invoice_id: str) -> bool:
        """Check if invoice header is cached"""
        return invoice_id in self.headers

    def has_items_for_invoice(self, invoice_id: str) -> bool:
        """Check if invoice items are cached"""
        return (
            invoice_id in self.items_by_invoice
            and len(self.items_by_invoice[invoice_id]) > 0
        )

    def get_all_headers(self) -> List[Dict[str, Any]]:
        """Get all cached invoice headers"""
        return list(self.headers.values())

    def get_all_items(self) -> List[Dict[str, Any]]:
        """Get all cached invoice items"""
        return list(self.items.values())

    @property
    def total_headers(self) -> int:
        """Total number of cached invoice headers"""
        return len(self.headers)

    @property
    def total_items(self) -> int:
        """Total number of cached invoice items"""
        return len(self.items)

    def __repr__(self) -> str:
        """String representation for debugging"""
        return f"<InvoiceDataCache(headers={self.total_headers}, items={self.total_items})>"


@dataclass
class PODataCache:
    """
    Cache for PO data (headers + items) with indexed access

    Structure:
    - headers: Dict[po_id -> header_data] for O(1) header lookup
    - items: Dict[po_item_id -> item_data] for O(1) item lookup
    - items_by_po: Dict[po_id -> List[item_ids]] for quick PO->items lookup

    Benefits:
    - O(1) access for both headers and items
    - Efficient lookup of all items for a PO
    - Supports bulk operations (get_all_items)
    """

    # PO Headers: po_id → header_data
    headers: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # PO Items: po_item_id → item_data
    items: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Index: po_id → [item_ids] (for quick lookup)
    items_by_po: Dict[str, List[str]] = field(default_factory=dict)

    def add_header(self, header: Dict[str, Any]) -> None:
        """Add PO header to cache"""
        po_id_raw = header.get("po_id")
        if not po_id_raw:
            return

        self.headers[po_id_raw] = header

    def add_items(self, po_id: str, items: List[Dict[str, Any]]) -> None:
        """Add PO items for a specific PO header"""

        item_ids = []
        for item in items:
            item_id_raw = item.get("po_item_id")
            if not item_id_raw:
                continue

            self.items[item_id_raw] = item
            item_ids.append(item_id_raw)

        if po_id not in self.items_by_po:
            self.items_by_po[po_id] = []
        self.items_by_po[po_id] = item_ids

    def get_header(self, po_id: str) -> Optional[Dict[str, Any]]:
        """Get PO header by ID (O(1))"""
        return self.headers.get(po_id)

    def get_item(self, po_item_id: str) -> Optional[Dict[str, Any]]:
        """Get PO item by ID (O(1))"""
        return self.items.get(po_item_id)

    def get_items_for_po(self, po_id: str) -> List[Dict[str, Any]]:
        """Get all items for a specific PO (O(1) index lookup + O(n) retrieval)"""
        item_ids = self.items_by_po.get(po_id, [])
        return [self.items[item_id] for item_id in item_ids if item_id in self.items]

    def has_items_for_po(self, po_id: str) -> bool:
        """Check if PO items are cached"""
        return po_id in self.items_by_po and len(self.items_by_po[po_id]) > 0

    def get_all_headers(self) -> List[Dict[str, Any]]:
        """Get all cached PO headers"""
        return list(self.headers.values())

    def get_all_items(self) -> List[Dict[str, Any]]:
        """Get all cached PO items"""
        return list(self.items.values())

    @property
    def total_headers(self) -> int:
        """Total number of cached PO headers"""
        return len(self.headers)

    @property
    def total_items(self) -> int:
        """Total number of cached PO items"""
        return len(self.items)

    def __repr__(self) -> str:
        """String representation for debugging"""
        return f"<PODataCache(headers={self.total_headers}, items={self.total_items})>"


@dataclass
class GRDataCache:
    """
    Cache for GR (Goods Receipt) data with PO reference indexing

    Structure:
    - headers: Dict[gr_id -> header_data] (future use)
    - items: Dict[gr_item_id -> item_data] for O(1) item lookup
    - items_by_gr: Dict[gr_id -> List[item_ids]] for GR->items lookup
    - items_by_po_ref: Dict[(po_num, po_item_num) -> gr_item_id] for 3-way matching

    Benefits:
    - O(1) access by GR item ID
    - O(1) lookup by PO reference (critical for 3-way matching)
    - Supports both GR-centric and PO-centric queries
    """

    # GR Headers: gr_id → header_data (for future use)
    headers: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # GR Items: gr_item_id → item_data
    items: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Index: gr_id → [item_ids]
    items_by_gr: Dict[str, List[str]] = field(default_factory=dict)

    # Index: (po_number, po_item_number) → gr_item_id (for 3-way matching)
    items_by_po_ref: Dict[tuple, str] = field(default_factory=dict)

    def add_items(self, items: List[Dict[str, Any]]) -> None:
        """
        Add GR items to cache with PO reference indexing

        Args:
            items: List of GR item dicts with structure:
                {
                    "gr_item_id": "...",
                    "purchase_order_number": "PO-001",
                    "purchase_order_item": "10",
                    ...
                }
        """
        for item in items:
            item_id_raw = item.get("gr_item_id")
            if not item_id_raw:
                continue

            self.items[item_id_raw] = item

            # Index by PO reference (for 3-way matching)
            po_number = item.get("purchase_order_number", "").strip()
            po_item_num = item.get("purchase_order_item", "").strip()

            if po_number and po_item_num:
                self.items_by_po_ref[(po_number, po_item_num)] = item_id_raw

    def get_item(self, gr_item_id: str) -> Optional[Dict[str, Any]]:
        """Get GR item by ID (O(1))"""
        return self.items.get(gr_item_id)

    def get_item_by_po_ref(
        self, po_number: str, po_item_number: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get GR item by PO reference (O(1) - critical for 3-way matching)

        Args:
            po_number: Purchase order number (e.g., "PO-001")
            po_item_number: Purchase order item number (e.g., "10")

        Returns:
            GR item dict or None if not found
        """
        item_id = self.items_by_po_ref.get((po_number, po_item_number))
        if item_id:
            return self.items.get(item_id)
        return None

    def has_gr_for_po_ref(self, po_number: str, po_item_number: str) -> bool:
        """Check if GR exists for PO reference (O(1))"""
        return (po_number, po_item_number) in self.items_by_po_ref

    def get_all_items(self) -> List[Dict[str, Any]]:
        """Get all cached GR items"""
        return list(self.items.values())

    @property
    def total_items(self) -> int:
        """Total number of cached GR items"""
        return len(self.items)

    def __repr__(self) -> str:
        """String representation for debugging"""
        return f"<GRDataCache(items={self.total_items})>"


@dataclass
class PrefetchConfig:
    """
    Configuration for PO header prefetching strategy

    Controls when to prefetch PO headers for a vendor group:
    - If invoice_count >= min_invoice_count: prefetch with broad filters
    - Otherwise: skip prefetch, fetch on-demand

    Note: Amount filtering is NOT used in prefetch because it's unreliable
    for 1 Invoice - N PO scenarios. Detailed filtering happens in Phase 5
    (candidate_finder) per invoice using rule's candidate_config.
    """

    enabled: bool = True
    min_invoice_count: int = 0  # Minimum invoices per vendor to trigger prefetch
    date_range_before_days: int = 180  # Look back 90 days from earliest invoice
    date_range_after_days: int = 30  # Look ahead 30 days from latest invoice


class MatchingProcessContext:
    """
    Central context for batch invoice matching operations

    This class manages all caching and prefetching logic to minimize API calls
    during batch processing of invoices.

    Cache Structure:
    - invoice_cache: InvoiceDataCache (headers + items separated)
    - vendor_mapping_cache: tax_code -> vendor_code mappings
    - po_header_cache: PO headers by vendor/company
    - rule_cache: ModelMatchRule per invoice
    - matching_type_cache: matching_type per invoice
    - po_item_cache: PO items by po_id
    - gr_item_cache: GR items by (po_num, item_num)

    Usage:
        >>> context = MatchingProcessContext(
        ...     invoice_ids=[id1, id2, ...],
        ...     erp_client=client,
        ...     vendor_mapper=mapper
        ... )
        >>> await context.prefetch_all_data()
        >>> await context.batch_map_vendors()
        >>> await context.prefetch_common_po_headers()
        >>>
        >>> # Cache rule per invoice (service layer responsibility)
        >>> rule = service._select_rule(invoice)
        >>> matching_type = service._determine_matching_type(rule)
        >>> context.cache_rule_for_invoice(invoice_id, rule, matching_type)
        >>>
        >>> # Use cached data
        >>> invoice = context.get_invoice(id1)
        >>> vendor_code = context.get_vendor_code(tax_code)
        >>> rule = context.get_rule_for_invoice(id1)
        >>>
        >>> # Cleanup
        >>> context.cleanup()
    """

    def __init__(
        self,
        invoice_ids: List[str],
        erp_client: ERPIntegrationServiceClient,
        vendor_mapper: VendorMapper,
        prefetch_config: Optional[PrefetchConfig] = None,
    ):
        """
        Initialize matching context for batch processing

        Args:
            invoice_ids: List of invoice IDs to process in this batch
            erp_client: ERP Integration Service client for API calls
            vendor_mapper: Vendor mapper for tax_code -> vendor_code mapping
            prefetch_config: Configuration for PO prefetching (optional)
        """
        self.invoice_ids = invoice_ids
        self.erp_client = erp_client
        self.vendor_mapper = vendor_mapper
        self.prefetch_config = prefetch_config or PrefetchConfig()

        # Initialize caches with structured types
        self.invoice_cache: InvoiceDataCache = InvoiceDataCache()

        # Vendor mapping cache: tax_code -> vendor_code
        self.vendor_mapping_cache: BaseCache[Optional[str]] = BaseCache(
            "vendor_mappings"
        )

        # PO & GR caches with structured types
        self.po_cache: PODataCache = PODataCache()
        self.gr_cache: GRDataCache = GRDataCache()

        # Rule mapping cache
        self.rule_cache: BaseCache[Any] = BaseCache("rules")
        self.matching_type_cache: BaseCache[str] = BaseCache("matching_types")

        # Statistics tracking
        self._api_call_count = 0
        self._prefetch_stats = {
            "invoices_prefetched": 0,
            "vendors_mapped": 0,
            "po_headers_prefetched": 0,
            "vendor_groups_processed": 0,
            "rules_cached": 0,
            "po_items_prefetched": 0,
            "gr_items_prefetched": 0,
        }

        self._write_through_stats = {
            "header_updates_success": 0,
            "header_updates_failed": 0,
            "header_updates_skipped": 0,  # Not in cache
            "item_updates_success": 0,
            "item_updates_failed": 0,
            "item_updates_skipped": 0,
        }

        self.logger = get_logger(f"{__name__}.Context")
        self.logger.info(
            f"Initialized MatchingProcessContext for {len(invoice_ids)} invoices"
        )

    # ========================================================================
    # PHASE 1: PREFETCH INVOICES
    # ========================================================================

    async def prefetch_all_data(self) -> bool:
        """
        Step 1: Prefetch ALL invoice data (headers + items separately)

        Strategy:
        - Step 1a: Batch fetch invoice headers
        - Step 1b: Batch fetch invoice items

        Benefits:
        - Consistent with PO/GR prefetch pattern
        - Flexibility to fetch headers only when needed
        - Clear separation of concerns

        Returns:
            True if successful, False otherwise
        """

        try:
            self.logger.info(
                f"Phase 1: Prefetching invoice data for {len(self.invoice_ids)} invoices..."
            )

            # ============================================================
            # Step 1a: Prefetch Invoice Headers
            # ============================================================
            headers_success = await self._prefetch_invoice_headers()
            if not headers_success:
                self.logger.warning("Failed to prefetch invoice headers")
                return False

            # ============================================================
            # Step 1b: Prefetch Invoice Items
            # ============================================================
            items_success = await self._prefetch_invoice_items()
            if not items_success:
                self.logger.warning("Failed to prefetch invoice items")
                return False

            # ============================================================
            # Summary
            # ============================================================
            self.logger.info(
                f"✅ Phase 1 complete: "
                f"Cached {self.invoice_cache.total_headers} headers and "
                f"{self.invoice_cache.total_items} items "
                f"(2 API calls vs {len(self.invoice_ids) * 2} without batching)"
            )

            return True

        except Exception as e:
            self.logger.error(f"Failed to prefetch invoice data: {e}", exc_info=True)
            return False

    async def _prefetch_invoice_headers(self) -> bool:
        """
        Step 1a: Batch fetch invoice headers (no items)

        API Endpoint: GET /invoices/headers/batch?ids=1,2,3
        Response: {
            "invoice_headers": [
                {"invoice_id": "...", "company_code": "...", ...},
                ...
            ]
        }
        """
        try:
            self.logger.info(
                f"Step 1a: Prefetching {len(self.invoice_ids)} invoice headers..."
            )

            # Single batch API call for headers
            self._api_call_count += 1

            invoice_header_fields = (
                "invoice_id,company_code,branch_code,department_code,team_code,invoice_type,"
                "vendor_tax_code,vendor_name,invoice_number,template_code,invoice_series,"
                "issued_date,currency_code,total_amount_before_vat,total_vat_amount,"
                "total_amount_after_vat,signature_valid,verified_by_gdt,matching_status,"
                "approval_status,posting_status"
            )
            invoice_headers = (
                await self.erp_client.get_invoice_headers_by_dynamic_filters(
                    fields=invoice_header_fields,
                    invoice_ids=self.invoice_ids,
                    is_active=True,
                )
            )

            if not invoice_headers:
                self.logger.warning("API returned empty invoice headers list")
                return False

            # Cache all headers
            for header in invoice_headers:
                self.invoice_cache.add_header(header)

            self._prefetch_stats["invoice_headers_prefetched"] = len(invoice_headers)

            self.logger.info(
                f"✅ Step 1a complete: Cached {len(invoice_headers)} invoice headers"
            )

            return True

        except Exception as e:
            self.logger.error(f"Failed to prefetch invoice headers: {e}", exc_info=True)
            return False

    async def _prefetch_invoice_items(self) -> bool:
        """
        Step 1b: Batch fetch invoice items for all invoices

        API Endpoint: GET /invoices/items/batch?invoice_ids=1,2,3
        Response: {
            "invoice_items": {
                "INV-001": [
                    {"invoice_item_id": "...", "material_code": "...", ...},
                    ...
                ],
                ...
            }
        }
        """
        try:
            self.logger.info(
                f"Step 1b: Prefetching invoice items for {len(self.invoice_ids)} invoices..."
            )

            # Single batch API call for items
            self._api_call_count += 1
            items_by_invoice = await self.erp_client.get_invoice_items_batch(
                self.invoice_ids
            )

            if not items_by_invoice:
                self.logger.warning("API returned empty invoice items dict")
                return False

            # Cache all items grouped by invoice
            total_items = 0
            for invoice_id, items in items_by_invoice.items():
                if items:
                    self.invoice_cache.add_items(invoice_id, items)
                    total_items += len(items)

            self._prefetch_stats["invoice_items_prefetched"] = total_items

            self.logger.info(
                f"✅ Step 1b complete: Cached {total_items} invoice items "
                f"for {len(items_by_invoice)} invoices"
            )

            return True

        except Exception as e:
            self.logger.error(f"Failed to prefetch invoice items: {e}", exc_info=True)
            return False

    def get_invoice_header(self, invoice_id: str) -> Optional[Dict[str, Any]]:
        """
        Get invoice header from cache (O(1))

        Args:
            invoice_id: Invoice identifier

        Returns:
            Invoice header dict or None if not found
        """
        return self.invoice_cache.get_header(invoice_id)

    def get_invoice_item(self, invoice_item_id: str) -> Optional[Dict[str, Any]]:
        """
        ⭐ Get invoice item by ID (O(1)) - NOW CONSISTENT WITH PO/GR!

        This is the key improvement - direct item access without invoice_id

        Args:
            invoice_item_id: Invoice item identifier

        Returns:
            Invoice item dict or None if not found

        Usage (now consistent across all caches):
            >>> invoice_item = context.get_invoice_item("I123")
            >>> po_item = context.get_po_item("PI456")
            >>> gr_item = context.get_gr_item("GI789")
        """
        return self.invoice_cache.get_item(invoice_item_id)

    def get_invoice_items_for_invoice(self, invoice_id: str) -> List[Dict[str, Any]]:
        """
        Get all items for a specific invoice

        Args:
            invoice_id: Invoice identifier

        Returns:
            List of invoice items for this invoice (empty list if not cached)
        """
        return self.invoice_cache.get_items_for_invoice(invoice_id)

    def has_invoice_header(self, invoice_id: str) -> bool:
        """Check if invoice header is cached"""
        return self.invoice_cache.has_header(invoice_id)

    def has_invoice_items(self, invoice_id: str) -> bool:
        """Check if invoice items are cached"""
        return self.invoice_cache.has_items_for_invoice(invoice_id)

    def update_invoice_header_field(
        self,
        invoice_id: str,
        field_name: str,
        field_value: Any,
    ) -> bool:
        """
        Update a single field in cached invoice header (Write-Through pattern)

        ⚠️ IMPORTANT: Call this ONLY after successful DB update to maintain consistency.

        Pattern:
            1. Update DB via API
            2. If DB update succeeds → Update cache
            3. If DB update fails → Do NOT update cache

        Args:
            invoice_id: Invoice identifier
            field_name: Field name to update (e.g., "approval_status")
            field_value: New field value

        Returns:
            True if cache was updated, False if invoice not in cache

        Example:
            >>> # Step 1: Update DB
            >>> await erp_client.update_invoice_header(id, {"approval_status": "APPROVED"})
            >>>
            >>> # Step 2: Update cache (write-through)
            >>> context.update_invoice_header_field(id, "approval_status", "APPROVED")

        Note:
            - Non-critical operation: If cache update fails, log warning but don't raise
            - Cache staleness is acceptable (will be consistent on next prefetch)
        """
        try:
            invoice_key = str(invoice_id)

            # Check if invoice is cached
            cached_header = self.invoice_cache.get_header(invoice_key)
            if not cached_header:
                self.logger.debug(
                    f"Invoice {invoice_id} not in cache, skip write-through"
                )
                self._write_through_stats["header_updates_skipped"] += 1
                return False

            # Update field in-place
            cached_header[field_name] = field_value

            # Add metadata for debugging (optional but useful)
            if "_cache_metadata" not in cached_header:
                cached_header["_cache_metadata"] = {}

            cached_header["_cache_metadata"]["last_updated_field"] = field_name
            cached_header["_cache_metadata"]["last_updated_at"] = datetime.now(
                timezone.utc
            ).isoformat()

            # Track success
            self._write_through_stats["header_updates_success"] += 1

            self.logger.debug(
                f"✅ Cache write-through: invoice={invoice_id}, "
                f"field={field_name}, value={field_value}"
            )

            return True

        except Exception as e:
            # Non-critical error: log but don't raise
            self._write_through_stats["header_updates_failed"] += 1
            self.logger.warning(
                f"⚠️ Cache write-through failed for invoice {invoice_id}: {e}. "
                f"DB is consistent, but cache may be stale."
            )
            return False

    def update_invoice_header_fields(
        self,
        invoice_id: str,
        updates: Dict[str, Any],
    ) -> bool:
        """
        Update multiple fields in cached invoice header (batch write-through)

        More efficient than calling update_invoice_header_field() multiple times.

        Args:
            invoice_id: Invoice identifier
            updates: Dict of {field_name: field_value} to update

        Returns:
            True if cache was updated, False if invoice not in cache

        Example:
            >>> # After DB update with multiple fields
            >>> context.update_invoice_header_fields(invoice_id, {
            ...     "approval_status": "APPROVED",
            ...     "updated_at": "2025-01-15T10:00:00Z",
            ...     "updated_by": "system"
            ... })
        """
        try:
            invoice_key = str(invoice_id)

            # Check if invoice is cached
            cached_header = self.invoice_cache.get_header(invoice_key)
            if not cached_header:
                self.logger.debug(
                    f"Invoice {invoice_id} not in cache, skip batch write-through"
                )
                self._write_through_stats["header_updates_skipped"] += 1
                return False

            # Update all fields in-place
            for field_name, field_value in updates.items():
                cached_header[field_name] = field_value

            # Add metadata
            if "_cache_metadata" not in cached_header:
                cached_header["_cache_metadata"] = {}

            cached_header["_cache_metadata"]["last_updated_fields"] = list(
                updates.keys()
            )
            cached_header["_cache_metadata"]["last_updated_at"] = datetime.now(
                timezone.utc
            ).isoformat()

            # Track success
            self._write_through_stats["header_updates_success"] += 1

            self.logger.debug(
                f"✅ Cache batch write-through: invoice={invoice_id}, "
                f"fields={list(updates.keys())}"
            )

            return True

        except Exception as e:
            self._write_through_stats["header_updates_failed"] += 1
            self.logger.warning(
                f"⚠️ Cache batch write-through failed for invoice {invoice_id}: {e}"
            )
            return False

    def update_invoice_item_field(
        self,
        invoice_item_id: str,
        field_name: str,
        field_value: Any,
    ) -> bool:
        """
        Update a single field in cached invoice item (Write-Through pattern)

        Similar to update_invoice_header_field but for invoice items.
        Commonly used for updating matching_status, auto_matched_at, etc.

        Args:
            invoice_item_id: Invoice item identifier
            field_name: Field name to update
            field_value: New field value

        Returns:
            True if cache was updated, False if item not in cache

        Example:
            >>> # After updating item status in DB
            >>> context.update_invoice_item_field(
            ...     item_id,
            ...     "matching_status",
            ...     "MATCHED"
            ... )
        """
        try:
            item_key = str(invoice_item_id)

            # Check if item is cached
            cached_item = self.invoice_cache.get_item(item_key)
            if not cached_item:
                self.logger.debug(
                    f"Invoice item {invoice_item_id} not in cache, skip write-through"
                )
                self._write_through_stats["item_updates_skipped"] += 1
                return False

            # Update field in-place
            cached_item[field_name] = field_value

            # Add metadata
            if "_cache_metadata" not in cached_item:
                cached_item["_cache_metadata"] = {}

            cached_item["_cache_metadata"]["last_updated_field"] = field_name
            cached_item["_cache_metadata"]["last_updated_at"] = datetime.now(
                timezone.utc
            ).isoformat()

            # Track success
            self._write_through_stats["item_updates_success"] += 1

            self.logger.debug(
                f"✅ Cache write-through: item={invoice_item_id}, "
                f"field={field_name}, value={field_value}"
            )

            return True

        except Exception as e:
            self._write_through_stats["item_updates_failed"] += 1
            self.logger.warning(
                f"⚠️ Cache write-through failed for item {invoice_item_id}: {e}"
            )
            return False

    def update_invoice_item_fields(
        self,
        invoice_item_id: str,
        updates: Dict[str, Any],
    ) -> bool:
        """
        Update multiple fields in cached invoice item (batch write-through)

        Args:
            invoice_item_id: Invoice item identifier
            updates: Dict of {field_name: field_value} to update

        Returns:
            True if cache was updated, False if item not in cache

        Example:
            >>> context.update_invoice_item_fields(item_id, {
            ...     "matching_status": "MATCHED",
            ...     "auto_matched_at": "2025-01-15T10:00:00Z",
            ...     "auto_matched_by": "system"
            ... })
        """
        try:
            item_key = str(invoice_item_id)

            # Check if item is cached
            cached_item = self.invoice_cache.get_item(item_key)
            if not cached_item:
                self.logger.debug(
                    f"Invoice item {invoice_item_id} not in cache, skip batch write-through"
                )
                self._write_through_stats["item_updates_skipped"] += 1
                return False

            # Update all fields in-place
            for field_name, field_value in updates.items():
                cached_item[field_name] = field_value

            # Add metadata
            if "_cache_metadata" not in cached_item:
                cached_item["_cache_metadata"] = {}

            cached_item["_cache_metadata"]["last_updated_fields"] = list(updates.keys())
            cached_item["_cache_metadata"]["last_updated_at"] = datetime.now(
                timezone.utc
            ).isoformat()

            # Track success
            self._write_through_stats["item_updates_success"] += 1

            self.logger.debug(
                f"✅ Cache batch write-through: item={invoice_item_id}, "
                f"fields={list(updates.keys())}"
            )

            return True

        except Exception as e:
            self._write_through_stats["item_updates_failed"] += 1
            self.logger.warning(
                f"⚠️ Cache batch write-through failed for item {invoice_item_id}: {e}"
            )
            return False

    def get_write_through_stats(self) -> Dict[str, Any]:
        """
        Get cache write-through statistics

        Returns:
            Dict with success/failure/skip counts for headers and items

        Example:
            >>> stats = context.get_write_through_stats()
            >>> print(f"Success rate: {stats['header_success_rate']:.1f}%")
        """
        total_header_ops = (
            self._write_through_stats["header_updates_success"]
            + self._write_through_stats["header_updates_failed"]
        )

        total_item_ops = (
            self._write_through_stats["item_updates_success"]
            + self._write_through_stats["item_updates_failed"]
        )

        return {
            "headers": {
                "success": self._write_through_stats["header_updates_success"],
                "failed": self._write_through_stats["header_updates_failed"],
                "skipped": self._write_through_stats["header_updates_skipped"],
                "success_rate": (
                    (
                        self._write_through_stats["header_updates_success"]
                        / total_header_ops
                        * 100
                    )
                    if total_header_ops > 0
                    else 0.0
                ),
            },
            "items": {
                "success": self._write_through_stats["item_updates_success"],
                "failed": self._write_through_stats["item_updates_failed"],
                "skipped": self._write_through_stats["item_updates_skipped"],
                "success_rate": (
                    (
                        self._write_through_stats["item_updates_success"]
                        / total_item_ops
                        * 100
                    )
                    if total_item_ops > 0
                    else 0.0
                ),
            },
            "total_operations": total_header_ops + total_item_ops,
        }

    # ========================================================================
    # PHASE 2: BATCH VENDOR MAPPING
    # ========================================================================

    async def batch_map_vendors(self) -> Dict[str, Optional[str]]:
        """
        Phase 2: Map all unique vendor tax codes to vendor codes in batch

        This eliminates redundant vendor mapping calls by:
        1. Extracting all unique tax codes from cached invoices
        2. Batch mapping them via vendor_mapper
        3. Caching results for instant lookup

        Returns:
            Dict[tax_code -> vendor_code] mapping results

        Raises:
            DataAccessError: If vendor mapping fails
        """
        try:
            self.logger.info("Phase 2: Batch mapping vendors...")

            # Extract unique vendor tax codes from all invoices
            unique_tax_codes = set()
            for invoice_id in self.invoice_ids:
                invoice_header = self.get_invoice_header(invoice_id)
                if invoice_header is not None:
                    tax_code = invoice_header.get("vendor_tax_code")
                    if tax_code:
                        unique_tax_codes.add(tax_code)

            if not unique_tax_codes:
                self.logger.warning("No vendor tax codes found in invoices")
                return {}

            self.logger.info(
                f"Found {len(unique_tax_codes)} unique vendor tax codes to map"
            )

            # Batch map vendors (vendor_mapper handles internal caching)
            mapping_results = {}

            for tax_code in unique_tax_codes:
                try:
                    # Call vendor mapper (it will use its own cache)
                    result = await self.vendor_mapper.map_invoice_vendor(
                        vendor_tax_code=tax_code,
                        vendor_name=None,  # We only have tax code here
                    )

                    vendor_code = result.vendor_code
                    mapping_results[tax_code] = vendor_code

                    # Cache in context for fast lookup
                    self.vendor_mapping_cache.put(tax_code, vendor_code)

                    if vendor_code:
                        self.logger.debug(f"Mapped: {tax_code} -> {vendor_code}")
                    else:
                        self.logger.warning(
                            f"No mapping found for tax code: {tax_code}"
                        )

                except Exception as e:
                    self.logger.error(f"Failed to map vendor tax code {tax_code}: {e}")
                    mapping_results[tax_code] = None
                    self.vendor_mapping_cache.put(tax_code, None)

            self._prefetch_stats["vendors_mapped"] = len(mapping_results)

            success_count = sum(1 for v in mapping_results.values() if v is not None)
            self.logger.info(
                f"✅ Phase 2 complete: Mapped {success_count}/{len(unique_tax_codes)} vendors"
            )

            return mapping_results

        except Exception as e:
            self.logger.error(f"Failed to batch map vendors: {e}", exc_info=True)
            raise DataAccessError(
                message=f"Failed to batch map vendors: {e}",
                error_code="VENDOR_MAPPING_FAILED",
                severity=ErrorSeverity.HIGH,
                category=ErrorCategory.BUSINESS_LOGIC,
                retryable=True,
            )

    def get_vendor_code(self, vendor_tax_code: str) -> Optional[str]:
        """
        Get vendor code from cache (Phase 2 mapping)

        Args:
            vendor_tax_code: Vendor tax code to lookup

        Returns:
            Vendor code or None if not found/not mapped
        """
        return self.vendor_mapping_cache.get(vendor_tax_code)

    # ========================================================================
    # PHASE 3: PREFETCH PO HEADERS BY VENDOR
    # ========================================================================

    async def prefetch_common_po_headers(self) -> Dict[str, Any]:
        """
        Phase 3: Prefetch PO headers for "hot" vendor groups

        Strategy:
        1. Group invoices by (vendor_code, company_code)
        2. For each group with >= min_invoice_count:
           - Calculate BROAD date range filter
           - Fetch PO headers (NO amount filter - unsuitable for 1-N scenarios)
           - Cache results for all invoices in that group
        3. Skip prefetch for "cold" vendors (will fetch on-demand)

        Note: This creates a BROAD pool of PO candidates. Fine-grained filtering
        per invoice happens in Phase 5 using rule's candidate_config.

        Returns:
            Dict with prefetch statistics

        Raises:
            DataAccessError: If PO prefetch fails
        """
        if not self.prefetch_config.enabled:
            self.logger.info("Phase 3: PO prefetch disabled by config")
            return {"enabled": False}

        try:
            self.logger.info("Phase 3: Prefetching common PO headers...")

            # Group invoices by (vendor_code, company_code)
            vendor_groups = self._group_invoices_by_vendor()

            if not vendor_groups:
                self.logger.warning("No vendor groups found for prefetch")
                return {"vendor_groups": 0, "po_headers_prefetched": 0}

            self.logger.info(f"Found {len(vendor_groups)} vendor groups to evaluate")

            total_prefetched = 0
            groups_prefetched = 0

            # Process each vendor group
            for (vendor_code, company_code), invoice_headers in vendor_groups.items():
                invoice_count = len(invoice_headers)

                # Check if group is "hot" enough for prefetch
                if invoice_count < self.prefetch_config.min_invoice_count:
                    self.logger.debug(
                        f"Skip prefetch: vendor={vendor_code}, company={company_code} "
                        f"(only {invoice_count} invoices, threshold={self.prefetch_config.min_invoice_count})"
                    )
                    continue

                # Fetch PO headers for this vendor group
                self.logger.info(
                    f"Prefetching PO headers: vendor={vendor_code}, "
                    f"company={company_code} ({invoice_count} invoices)"
                )

                po_headers = await self._fetch_vendor_po_headers(
                    vendor_code=vendor_code,
                    company_code=company_code,
                    invoice_headers=invoice_headers,
                )

                if po_headers:
                    total_prefetched += len(po_headers)
                    groups_prefetched += 1

                    self.logger.info(
                        f"✅ Prefetched {len(po_headers)} PO headers for "
                        f"vendor={vendor_code}, company={company_code}"
                    )

            self._prefetch_stats["po_headers_prefetched"] = total_prefetched
            self._prefetch_stats["vendor_groups_processed"] = groups_prefetched

            self.logger.info(
                f"✅ Phase 3 complete: Prefetched {total_prefetched} PO headers "
                f"for {groups_prefetched} vendor groups"
            )

            return {
                "vendor_groups": len(vendor_groups),
                "groups_prefetched": groups_prefetched,
                "po_headers_prefetched": total_prefetched,
            }

        except Exception as e:
            self.logger.error(f"Failed to prefetch PO headers: {e}", exc_info=True)
            raise DataAccessError(
                message=f"Failed to prefetch PO headers: {e}",
                error_code="PO_PREFETCH_FAILED",
                severity=ErrorSeverity.MEDIUM,
                category=ErrorCategory.EXTERNAL_SERVICE,
                retryable=True,
            )

    def _group_invoices_by_vendor(self) -> Dict[tuple, List[Dict[str, Any]]]:
        """
        Group invoices by (vendor_code, company_code)

        Returns:
            Dict with key=(vendor_code, company_code), value=list of invoice header dicts
        """
        groups: Dict[tuple, List[Dict[str, Any]]] = {}

        for invoice_id in self.invoice_ids:
            invoice_header = self.get_invoice_header(invoice_id)
            if invoice_header is None:
                continue

            # Get vendor_code from Phase 2 mapping
            tax_code = invoice_header.get("vendor_tax_code")
            if not tax_code:
                continue

            vendor_code = self.get_vendor_code(tax_code)
            if not vendor_code:
                self.logger.debug(
                    f"Skip grouping for invoice {invoice_id}: no vendor_code"
                )
                continue

            company_code = invoice_header.get("company_code")
            if not company_code:
                self.logger.debug(
                    f"Skip grouping for invoice {invoice_id}: no company_code"
                )
                continue

            # Group by (vendor_code, company_code)
            key = (vendor_code, company_code)
            if key not in groups:
                groups[key] = []

            # Store invoice header for this group
            groups[key].append(invoice_header)

        return groups

    async def _fetch_vendor_po_headers(
        self,
        vendor_code: str,
        company_code: str,
        invoice_headers: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Fetch PO headers for a vendor group with broad filters

        Strategy:
        - Fetch a BROAD pool of PO headers for this vendor/company
        - NO amount filtering (unsuitable for 1 Invoice - N PO scenarios)
        - Date range filtering only (based on invoice date range)
        - Detailed filtering will be applied per-invoice in Phase 5

        Args:
            vendor_code: Vendor code
            company_code: Company code
            invoice_headers: List of invoice header dicts in this vendor group

        Returns:
            List of PO headers (broad pool for all invoices in group)
        """
        try:
            # Extract dates from invoices
            dates = [
                header.get("issued_date")
                for header in invoice_headers
                if header.get("issued_date")
            ]

            if not dates:
                self.logger.warning(
                    f"Cannot create date filters for vendor={vendor_code}: "
                    f"missing invoice dates"
                )
                return []

            # Build dynamic filters
            from datetime import datetime, timedelta

            # Parse dates (assume ISO format strings)
            parsed_dates = []
            for date_str in dates:
                try:
                    if isinstance(date_str, str):
                        parsed_dates.append(datetime.fromisoformat(date_str))
                    elif isinstance(date_str, datetime):
                        parsed_dates.append(date_str)
                except Exception:
                    pass

            if not parsed_dates:
                self.logger.warning("No valid dates found for date range filtering")
                return []

            earliest_date = min(parsed_dates)
            latest_date = max(parsed_dates)

            date_from = earliest_date - timedelta(
                days=self.prefetch_config.date_range_before_days
            )
            date_to = latest_date + timedelta(
                days=self.prefetch_config.date_range_after_days
            )

            # Build filter dict for API (NO AMOUNT!)
            filters = {
                "vendor_code": vendor_code,
                "company_code": company_code,
                "document_date__gte": date_from.isoformat(),
                "document_date__lte": date_to.isoformat(),
            }

            self.logger.debug(f"Fetching PO headers with BROAD filters: {filters}")

            # API call with dynamic filters
            self._api_call_count += 1
            po_headers = await self.erp_client.get_po_headers_by_dynamic_filters(
                filters=filters,
                is_active=True,
            )

            if not po_headers:
                self.logger.debug(
                    f"No PO headers found for vendor={vendor_code}, company={company_code}"
                )
                return []

            # Cache all fetched PO headers
            for po in po_headers:
                self.po_cache.add_header(po)

            return po_headers

        except Exception as e:
            self.logger.error(
                f"Error fetching PO headers for vendor={vendor_code}: {e}",
                exc_info=True,
            )
            return []

    def get_po_header(self, po_id: str) -> Optional[Dict[str, Any]]:
        """
        Get PO header from cache (Phase 3 prefetch or on-demand fetch)

        Args:
            po_id: PO identifier

        Returns:
            PO header data or None if not found
        """
        return self.po_cache.get_header(po_id)

    def get_all_po_headers(self) -> List[Dict[str, Any]]:
        """
        Get all cached PO headers

        Returns:
            List of all PO headers in cache
        """
        return self.po_cache.get_all_headers()

    # ========================================================================
    # RULE SELECTION & MATCHING TYPE (Helper Methods)
    # ========================================================================

    def cache_rule_for_invoice(
        self, invoice_id: str, rule: Any, matching_type: str
    ) -> None:
        """
        Cache rule and matching type for an invoice

        Note: This is a helper method. Actual rule selection logic
        should be handled by the service layer (business logic).

        Args:
            invoice_id: Invoice identifier
            rule: ModelMatchRule instance (or rule dict)
            matching_type: Matching type string ("2way" or "3way")
        """
        invoice_key = str(invoice_id)
        self.rule_cache.put(invoice_key, rule)
        self.matching_type_cache.put(invoice_key, matching_type)

        self._prefetch_stats["rules_cached"] += 1

        self.logger.debug(
            f"Cached rule for invoice {invoice_id}: " f"matching_type={matching_type}"
        )

    def get_rule_for_invoice(self, invoice_id: str) -> Any:
        """
        Get cached rule for an invoice

        Returns:
            ModelMatchRule instance or None if not cached
        """
        return self.rule_cache.get(invoice_id)

    def get_matching_type_for_invoice(self, invoice_id: str) -> Optional[str]:
        """
        Get cached matching type for an invoice

        Returns:
            Matching type string ("2way" or "3way") or None if not cached
        """
        return self.matching_type_cache.get(invoice_id)

    def has_rule_for_invoice(self, invoice_id: str) -> bool:
        """Check if rule is cached for an invoice"""
        return self.rule_cache.has(invoice_id)

    # ========================================================================
    # PHASE 4: PO ITEMS PREFETCH
    # ========================================================================

    async def prefetch_po_items_for_candidates(
        self,
        po_candidates: List[Dict[str, Any]],
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """
        Phase 5: Prefetch PO items for candidate POs after discovery

        This eliminates individual API calls during line matching by
        batch fetching all PO items upfront.

        Strategy:
        1. Extract unique PO IDs from candidates
        2. Filter out POs that already have items cached (unless force_refresh)
        3. Batch fetch items for uncached POs (single API call)
        4. Cache items using po_cache.add_items()

        Args:
            po_candidates: List of PO candidate dicts from candidate_finder
                Expected structure: [{"po_id": "...", ...}, ...]
            force_refresh: If True, refetch even if already cached

        Returns:
            Dict with prefetch statistics:
            {
                "total_pos": int,
                "already_cached": int,
                "newly_fetched": int,
                "api_calls": int,
                "total_items_cached": int,
            }

        Raises:
            DataAccessError: If batch fetch fails critically
        """
        try:
            self.logger.info(
                f"📦 Phase 5: Prefetching PO items for {len(po_candidates)} candidates..."
            )

            # Edge case: No candidates
            if not po_candidates:
                self.logger.debug("No PO candidates to prefetch items for")
                return {
                    "total_pos": 0,
                    "already_cached": 0,
                    "newly_fetched": 0,
                    "api_calls": 0,
                    "total_items_cached": 0,
                }

            # ============================================================
            # Step 1: Extract unique PO IDs
            # ============================================================
            unique_po_ids = self._extract_unique_po_ids(po_candidates)

            if not unique_po_ids:
                self.logger.warning("No valid PO IDs found in candidates")
                return {
                    "total_pos": 0,
                    "already_cached": 0,
                    "newly_fetched": 0,
                    "api_calls": 0,
                    "total_items_cached": 0,
                }

            self.logger.info(f"Found {len(unique_po_ids)} unique PO IDs to process")

            # ============================================================
            # Step 2: Filter uncached PO IDs
            # ============================================================
            if force_refresh:
                uncached_po_ids = unique_po_ids
                already_cached_count = 0
                self.logger.debug("Force refresh enabled, fetching all POs")
            else:
                uncached_po_ids = [
                    po_id for po_id in unique_po_ids if not self.has_po_items(po_id)
                ]
                already_cached_count = len(unique_po_ids) - len(uncached_po_ids)

                if already_cached_count > 0:
                    self.logger.info(
                        f"Found {already_cached_count} POs already cached, "
                        f"{len(uncached_po_ids)} need fetching"
                    )

            # Edge case: All already cached
            if not uncached_po_ids:
                self.logger.info(
                    "✅ Phase 5 complete: All PO items already cached "
                    f"({already_cached_count} POs)"
                )
                return {
                    "total_pos": len(unique_po_ids),
                    "already_cached": already_cached_count,
                    "newly_fetched": 0,
                    "api_calls": 0,
                    "total_items_cached": self.po_cache.total_items,
                }

            # ============================================================
            # Step 3: Batch fetch PO items
            # ============================================================
            self.logger.info(
                f"Batch fetching PO items for {len(uncached_po_ids)} POs..."
            )

            items_by_po = await self._batch_fetch_po_items(uncached_po_ids)

            # ============================================================
            # Step 4: Cache fetched items
            # ============================================================
            total_items_fetched = 0
            for po_id, items in items_by_po.items():
                if items:
                    self.po_cache.add_items(po_id, items)
                    total_items_fetched += len(items)
                    self.logger.debug(f"Cached {len(items)} items for PO {po_id}")

            # Update statistics
            self._prefetch_stats["po_items_prefetched"] += total_items_fetched

            # ============================================================
            # Step 5: Return statistics
            # ============================================================
            stats = {
                "total_pos": len(unique_po_ids),
                "already_cached": already_cached_count,
                "newly_fetched": len(items_by_po),
                "api_calls": 1 if uncached_po_ids else 0,
                "total_items_cached": total_items_fetched,
            }

            self.logger.info(
                f"✅ Phase 5 complete: Fetched {total_items_fetched} items "
                f"for {len(items_by_po)} POs ({stats['api_calls']} API call)"
            )

            return stats

        except Exception as e:
            self.logger.error(f"Failed to prefetch PO items: {e}", exc_info=True)
            # Don't raise - let engine fallback to individual fetches
            return {
                "total_pos": len(po_candidates),
                "already_cached": 0,
                "newly_fetched": 0,
                "api_calls": 0,
                "total_items_cached": 0,
                "error": str(e),
            }

    def _extract_unique_po_ids(
        self,
        po_candidates: List[Dict[str, Any]],
    ) -> List[str]:
        """
        Extract unique PO IDs from candidate list

        Args:
            po_candidates: List of PO candidate dicts

        Returns:
            List of unique PO (duplicates removed)
        """
        unique_ids = set()

        for candidate in po_candidates:
            po_id_raw = candidate.get("po_id")
            if not po_id_raw:
                continue

            try:
                unique_ids.add(po_id_raw)

            except (ValueError, AttributeError) as e:
                self.logger.warning(f"Failed to parse po_id '{po_id_raw}': {e}")
                continue

        return list(unique_ids)

    async def _batch_fetch_po_items(
        self,
        po_ids: List[str],
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Batch fetch PO items from ERP API

        This method calls the ERP Integration Service to fetch items
        for multiple POs in a single API call.

        Args:
            po_ids: List of PO to fetch items for

        Returns:
            Dict mapping po_id -> list of item dicts
            Structure: {
                "po-1": [
                    {"po_item_id": "...", "material_code": "...", ...},
                    ...
                ],
                ...
            }

        Raises:
            DataAccessError: If API call fails
        """
        try:
            if not po_ids:
                return {}

            self.logger.debug(f"Calling ERP API to fetch items for {len(po_ids)} POs")

            # Track API call
            self._api_call_count += 1

            # ============================================================
            # Call ERP Integration Service batch API
            # ============================================================
            # Note: This assumes erp_client has a batch method
            # If not available, fallback to loop

            try:
                # Try batch method first (preferred)
                items_by_po = await self.erp_client.get_po_items_batch(po_ids)

                if not isinstance(items_by_po, dict):
                    raise ValueError(
                        f"Unexpected response type from ERP client: {type(items_by_po)}"
                    )

                total_items = sum(len(v) for v in items_by_po.values())

                self.logger.debug(
                    f"Batch fetch successful: "
                    f"{total_items} items for {len(items_by_po)} POs"
                )

                return items_by_po

            except AttributeError:
                # Fallback: Batch method not available, use loop
                self.logger.warning("Batch method not available, falling back to loop")
                return await self._fallback_fetch_po_items(po_ids)

        except Exception as e:
            self.logger.error(f"Failed to batch fetch PO items: {e}", exc_info=True)
            raise DataAccessError(
                message=f"Failed to fetch PO items: {e}",
                error_code="PO_ITEMS_FETCH_FAILED",
                severity=ErrorSeverity.MEDIUM,
                category=ErrorCategory.EXTERNAL_SERVICE,
                retryable=True,
            )

    async def _fallback_fetch_po_items(
        self,
        po_ids: List[str],
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Fallback: Fetch PO items using individual API calls

        Used when batch API is not available.

        Args:
            po_ids: List of PO

        Returns:
            Dict mapping po_id -> items list
        """
        items_by_po: Dict[str, List[Dict[str, Any]]] = {}

        self.logger.info(
            f"Fallback: Fetching PO items individually for {len(po_ids)} POs"
        )

        for po_id in po_ids:
            try:
                # Individual API call
                self._api_call_count += 1
                items = await self.erp_client.get_po_items_by_po_id(po_id)

                if items:
                    items_by_po[po_id] = items
                    self.logger.debug(f"Fetched {len(items)} items for PO {po_id}")

            except Exception as e:
                self.logger.error(f"Failed to fetch items for PO {po_id}: {e}")
                # Continue with other POs
                continue

        return items_by_po

    def get_po_item(self, po_item_id: str) -> Optional[Dict[str, Any]]:
        """
        Get PO item from cache (Phase 5)

        Args:
            po_item_id: PO item identifier

        Returns:
            PO item dict or None if not cached
        """
        return self.po_cache.get_item(po_item_id)

    def get_po_items_for_po(self, po_id: str) -> List[Dict[str, Any]]:
        """
        Get all items for a specific PO

        This is the main method used by the engine during line matching.

        Args:
            po_id: PO identifier

        Returns:
            List of PO items for this PO (empty list if not cached)
        """
        return self.po_cache.get_items_for_po(po_id)

    def has_po_items(self, po_id: str) -> bool:
        """
        Check if PO items are cached

        Args:
            po_id: PO identifier

        Returns:
            True if items are cached for this PO
        """
        return self.po_cache.has_items_for_po(po_id)

    # ========================================================================
    # PHASE 5: GR ITEMS PREFETCH (Placeholders - To Be Implemented)
    # ========================================================================

    async def prefetch_gr_items_for_po_refs(
        self,
        po_refs: List[Dict[str, str]],
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """
        Phase 6: Prefetch GR items for PO references (3-way matching only)

        This eliminates individual API calls during line matching by
        batch fetching all GR items upfront.

        Strategy:
        1. Remove duplicate PO references
        2. Filter out cached refs (unless force_refresh)
        3. Batch fetch GR items for uncached refs
        4. Cache all items using gr_cache.add_items()

        Args:
            po_refs: List of dicts with format:
                [
                    {"po_number": "PO-001", "po_item_number": "10"},
                    {"po_number": "PO-002", "po_item_number": "20"},
                    ...
                ]
            force_refresh: If True, refetch even if already cached

        Returns:
            Dict with prefetch statistics:
            {
                "total_refs": int,
                "already_cached": int,
                "newly_fetched": int,
                "api_calls": int,
                "total_items_cached": int,
            }

        Raises:
            DataAccessError: If batch fetch fails critically (non-critical)
        """
        try:
            self.logger.info(
                f"📦 Phase 6: Prefetching GR items for {len(po_refs)} PO references..."
            )

            # Edge case: No refs
            if not po_refs:
                self.logger.debug("No PO references to prefetch GR items for")
                return {
                    "total_refs": 0,
                    "already_cached": 0,
                    "newly_fetched": 0,
                    "api_calls": 0,
                    "total_items_cached": 0,
                }

            # ============================================================
            # Step 1: Remove duplicates using dict keys as tuple
            # ============================================================
            # Convert to set of tuples for deduplication, then back to dict list
            unique_refs_set = {
                (ref["po_number"], ref["po_item_number"]) for ref in po_refs
            }
            unique_refs = [
                {"po_number": po_num, "po_item_number": item_num}
                for po_num, item_num in unique_refs_set
            ]

            if len(unique_refs) < len(po_refs):
                self.logger.debug(
                    f"Removed {len(po_refs) - len(unique_refs)} duplicate PO refs"
                )

            self.logger.info(f"Found {len(unique_refs)} unique PO references")

            # ============================================================
            # Step 2: Filter uncached refs
            # ============================================================
            if force_refresh:
                uncached_refs = unique_refs
                already_cached_count = 0
                self.logger.debug("Force refresh enabled, fetching all PO refs")
            else:
                uncached_refs = [
                    ref
                    for ref in unique_refs
                    if not self.gr_cache.has_gr_for_po_ref(
                        ref["po_number"], ref["po_item_number"]
                    )
                ]
                already_cached_count = len(unique_refs) - len(uncached_refs)

                if already_cached_count > 0:
                    self.logger.info(
                        f"Found {already_cached_count} GR items already cached, "
                        f"{len(uncached_refs)} need fetching"
                    )

            # Edge case: All already cached
            if not uncached_refs:
                self.logger.info(
                    "✅ Phase 6 complete: All GR items already cached "
                    f"({already_cached_count} refs)"
                )
                return {
                    "total_refs": len(unique_refs),
                    "already_cached": already_cached_count,
                    "newly_fetched": 0,
                    "api_calls": 0,
                    "total_items_cached": self.gr_cache.total_items,
                }

            # ============================================================
            # Step 3: Batch fetch GR items
            # ============================================================
            self.logger.info(
                f"Batch fetching GR items for {len(uncached_refs)} PO refs..."
            )

            gr_items = await self._batch_fetch_gr_items(uncached_refs)

            # ============================================================
            # Step 4: Cache fetched items
            # ============================================================
            if gr_items:
                self.gr_cache.add_items(gr_items)
                self._prefetch_stats["gr_items_prefetched"] += len(gr_items)

                self.logger.debug(
                    f"Cached {len(gr_items)} GR items for {len(uncached_refs)} PO refs"
                )

            # ============================================================
            # Step 5: Return statistics
            # ============================================================
            stats = {
                "total_refs": len(unique_refs),
                "already_cached": already_cached_count,
                "newly_fetched": len(gr_items),
                "api_calls": 1 if uncached_refs else 0,
                "total_items_cached": len(gr_items),
            }

            self.logger.info(
                f"✅ Phase 6 complete: Fetched {len(gr_items)} GR items "
                f"for {len(uncached_refs)} PO refs ({stats['api_calls']} API call)"
            )

            return stats

        except Exception as e:
            self.logger.error(f"Failed to prefetch GR items: {e}", exc_info=True)
            # Don't raise - let engine fallback to individual fetches
            return {
                "total_refs": len(po_refs),
                "already_cached": 0,
                "newly_fetched": 0,
                "api_calls": 0,
                "total_items_cached": 0,
                "error": str(e),
            }

    async def _batch_fetch_gr_items(
        self,
        po_refs: List[Dict[str, str]],
    ) -> List[Dict[str, Any]]:
        """
        Batch fetch GR items from ERP API

        This method calls the ERP Integration Service to fetch GR items
        for multiple PO references in a single (or minimal) API calls.

        Args:
            po_refs: List of dicts with format:
                [
                    {"po_number": "PO-001", "po_item_number": "10"},
                    ...
                ]

        Returns:
            List of GR item dicts with structure:
            [
                {
                    "gr_item_id": "...",
                    "purchase_order_number": "PO-001",
                    "purchase_order_item": "10",
                    "quantity": 100,
                    ...
                },
                ...
            ]

        Raises:
            DataAccessError: If API call fails
        """
        try:
            if not po_refs:
                return []

            self.logger.debug(
                f"Calling ERP API to fetch GR items for {len(po_refs)} PO refs"
            )

            # Track API call
            self._api_call_count += 1

            # ============================================================
            # Try batch method first (preferred)
            # ============================================================
            try:
                # Batch API call - pass list of dicts directly
                gr_items = await self.erp_client.get_gr_items_batch(po_refs)

                if not isinstance(gr_items, list):
                    raise ValueError(
                        f"Unexpected response type from ERP client: {type(gr_items)}"
                    )

                self.logger.debug(f"Batch fetch successful: {len(gr_items)} GR items")

                return gr_items

            except AttributeError:
                # Fallback: Batch method not available, use loop
                self.logger.warning("Batch method not available, falling back to loop")
                return await self._fallback_fetch_gr_items(po_refs)

        except Exception as e:
            self.logger.error(f"Failed to batch fetch GR items: {e}", exc_info=True)
            raise DataAccessError(
                message=f"Failed to fetch GR items: {e}",
                error_code="GR_ITEMS_FETCH_FAILED",
                severity=ErrorSeverity.MEDIUM,
                category=ErrorCategory.EXTERNAL_SERVICE,
                retryable=True,
            )

    async def _fallback_fetch_gr_items(
        self,
        po_refs: List[Dict[str, str]],  # ⭐ CHANGED: List of dicts
    ) -> List[Dict[str, Any]]:
        """
        Fallback: Fetch GR items using individual API calls

        Used when batch API is not available.

        Args:
            po_refs: List of dicts with format:
                [
                    {"po_number": "PO-001", "po_item_number": "10"},
                    ...
                ]

        Returns:
            List of GR item dicts
        """
        gr_items: List[Dict[str, Any]] = []

        self.logger.info(
            f"Fallback: Fetching GR items individually for {len(po_refs)} PO refs"
        )

        for po_ref in po_refs:
            po_number = po_ref["po_number"]
            item_number = po_ref["po_item_number"]

            try:
                # Individual API call
                self._api_call_count += 1
                items = await self.erp_client.get_gr_items_by_po_reference(
                    po_number=po_number, po_item_number=item_number
                )

                if items:
                    gr_items.extend(items)
                    self.logger.debug(
                        f"Fetched {len(items)} GR items for "
                        f"{po_number}-{item_number}"
                    )

            except Exception as e:
                self.logger.error(
                    f"Failed to fetch GR items for {po_number}-{item_number}: {e}"
                )
                # Continue with other refs
                continue

        return gr_items

    def get_gr_item(self, gr_item_id: str) -> Optional[Dict[str, Any]]:
        """
        Get GR item from cache (Phase 6)

        Args:
            gr_item_id: GR item identifier

        Returns:
            GR item dict or None if not cached
        """
        return self.gr_cache.get_item(gr_item_id)

    def get_gr_item_by_po_ref(
        self, po_number: str, po_item_number: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get GR item by PO reference (Phase 7 - for 3-way matching)

        Args:
            po_number: Purchase order number
            po_item_number: Purchase order item number

        Returns:
            GR item dict or None if not cached
        """
        return self.gr_cache.get_item_by_po_ref(po_number, po_item_number)

    def has_gr_for_po_ref(self, po_number: str, po_item_number: str) -> bool:
        """
        Check if GR item exists for PO reference

        Args:
            po_number: Purchase order number
            po_item_number: Purchase order item number

        Returns:
            True if GR item is cached for this PO reference
        """
        return self.gr_cache.has_gr_for_po_ref(po_number, po_item_number)

    # ========================================================================
    # STATISTICS & CLEANUP
    # ========================================================================

    def get_statistics_summary(self) -> Dict[str, Any]:
        """
        Get comprehensive statistics for the entire matching context

        Returns:
            Dict with:
            - Overall metrics (total invoices, API calls saved)
            - Cache performance (hit rates, sizes)
            - Prefetch statistics
        """
        # Calculate overall hit rate (only BaseCache instances)
        all_caches: list[BaseCache[Any]] = [
            self.vendor_mapping_cache,
            self.rule_cache,
            self.matching_type_cache,
        ]

        total_hits = sum(c._stats.hits for c in all_caches)
        total_requests = sum(c._stats.total_requests for c in all_caches)
        overall_hit_rate = (
            (total_hits / total_requests * 100) if total_requests > 0 else 0.0
        )

        # Estimate API calls saved
        without_cache_calls = (
            len(self.invoice_ids)  # Individual invoice fetches
            + len(self.invoice_ids)  # Individual vendor mappings
            + len(self.invoice_ids) * 3  # Assume 3 PO queries per invoice
        )

        api_calls_saved = without_cache_calls - self._api_call_count

        write_through_stats = self.get_write_through_stats()

        return {
            "total_invoices": len(self.invoice_ids),
            "api_calls": {
                "total": self._api_call_count,
                "saved": api_calls_saved,
                "efficiency": (
                    f"{(api_calls_saved / without_cache_calls * 100):.1f}%"
                    if without_cache_calls > 0
                    else "0%"
                ),
            },
            "cache_performance": {
                "invoice_headers": {
                    "name": "invoice_headers",
                    "size": self.invoice_cache.total_headers,
                    "structure": "Flat (aligned with PO/GR)",
                },
                "invoice_items": {
                    "name": "invoice_items",
                    "size": self.invoice_cache.total_items,
                    "structure": "Flat (O(1) item access)",
                },
                "vendors": self.vendor_mapping_cache.get_stats(),
                "po_headers": {
                    "name": "po_headers",
                    "size": self.po_cache.total_headers,
                    "note": "Stored in PODataCache (not BaseCache)",
                },
                "po_items": {
                    "name": "po_items",
                    "size": self.po_cache.total_items,
                    "note": "Stored in PODataCache (not BaseCache)",
                },
                "gr_items": {
                    "name": "gr_items",
                    "size": self.gr_cache.total_items,
                    "note": "Stored in GRDataCache (not BaseCache)",
                },
                "rules": self.rule_cache.get_stats(),
                "matching_types": self.matching_type_cache.get_stats(),
                "overall_hit_rate": f"{overall_hit_rate:.1f}%",
            },
            "prefetch_stats": self._prefetch_stats,
            "write_through_stats": write_through_stats,
        }

    def get_prefetch_statistics(self) -> Dict[str, Any]:
        """Get detailed prefetch statistics (for monitoring)"""
        return {
            **self._prefetch_stats,
            "api_call_count": self._api_call_count,
        }

    def cleanup(self) -> None:
        """
        Clear all caches and log final statistics

        Should be called at the end of batch processing to free memory.
        """
        stats = self.get_statistics_summary()

        wt_stats = stats.get("write_through_stats", {})

        self.logger.info("=" * 60)
        self.logger.info("MATCHING CONTEXT CLEANUP - FINAL STATISTICS")
        self.logger.info("=" * 60)
        self.logger.info(f"Invoice Headers Cached: {self.invoice_cache.total_headers}")
        self.logger.info(f"Invoice Items Cached: {self.invoice_cache.total_items}")
        self.logger.info(f"API Calls Made: {stats['api_calls']['total']}")
        self.logger.info(f"API Calls Saved: {stats['api_calls']['saved']}")
        self.logger.info(f"Efficiency Gain: {stats['api_calls']['efficiency']}")

        # ✅ ADD: Log write-through statistics
        self.logger.info("-" * 60)
        self.logger.info("CACHE WRITE-THROUGH STATISTICS")
        self.logger.info("-" * 60)
        self.logger.info(
            f"Header Updates: {wt_stats.get('headers', {}).get('success', 0)} success, "
            f"{wt_stats.get('headers', {}).get('failed', 0)} failed, "
            f"{wt_stats.get('headers', {}).get('skipped', 0)} skipped"
        )
        self.logger.info(
            f"Item Updates: {wt_stats.get('items', {}).get('success', 0)} success, "
            f"{wt_stats.get('items', {}).get('failed', 0)} failed, "
            f"{wt_stats.get('items', {}).get('skipped', 0)} skipped"
        )

        # ✅ ADD: Alert if high failure rate
        header_success_rate = wt_stats.get("headers", {}).get("success_rate", 0)
        if header_success_rate < 95.0 and wt_stats.get("total_operations", 0) > 10:
            self.logger.warning(
                f"⚠️ Cache write-through success rate is low: {header_success_rate:.1f}%"
            )

        self.logger.info("-" * 60)

        self.logger.info(
            f"Overall Cache Hit Rate: {stats['cache_performance']['overall_hit_rate']}"
        )
        self.logger.info(f"Rules Cached: {stats['prefetch_stats']['rules_cached']}")
        self.logger.info(f"PO Headers Cached: {self.po_cache.total_headers}")
        self.logger.info(f"PO Items Cached: {self.po_cache.total_items}")
        self.logger.info(f"GR Items Cached: {self.gr_cache.total_items}")
        self.logger.info("=" * 60)

        # Clear all caches
        self.vendor_mapping_cache.clear()
        self.rule_cache.clear()
        self.matching_type_cache.clear()

        # Reset structured caches
        self.invoice_cache = InvoiceDataCache()
        self.po_cache = PODataCache()
        self.gr_cache = GRDataCache()

        self.logger.info("✅ All caches cleared, context cleaned up")

    def __repr__(self) -> str:
        """String representation for debugging"""

        wt_stats = self._write_through_stats
        total_wt_ops = (
            wt_stats["header_updates_success"]
            + wt_stats["header_updates_failed"]
            + wt_stats["item_updates_success"]
            + wt_stats["item_updates_failed"]
        )

        return (
            f"<MatchingProcessContext("
            f"invoices={len(self.invoice_ids)}, "
            f"api_calls={self._api_call_count}, "
            f"rules_cached={self._prefetch_stats['rules_cached']}, "
            f"po_headers={self.po_cache.total_headers}, "
            f"po_items={self.po_cache.total_items}, "
            f"gr_items={self.gr_cache.total_items}, "
            f"write_through_ops={total_wt_ops}"
            f")>"
        )
