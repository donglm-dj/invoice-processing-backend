from __future__ import annotations

from datetime import date, time
from decimal import Decimal

from sqlalchemy import Boolean, Date, Index, Integer, Numeric, String, Time
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import AuditMixin, BaseAuditORM, BaseIdORM


class ModelGRHeaderStaging(BaseIdORM, BaseAuditORM, AuditMixin):
    """GR Header Staging Table - Raw data from SAP"""

    __tablename__ = "staging_goods_receipt_header"

    # Business Key
    material_document_number: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Material Document Number"
    )
    fiscal_year: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="Fiscal Year"
    )

    # Important Dates & Time
    document_date: Mapped[date] = mapped_column(
        Date, nullable=False, comment="Document Date in Document"
    )
    posting_date: Mapped[date] = mapped_column(
        Date, nullable=False, comment="Posting Date in the Document"
    )
    entry_date: Mapped[date] = mapped_column(
        Date, nullable=False, comment="Day On Which Accounting Document Was Entered"
    )
    entry_time: Mapped[time] = mapped_column(
        Time, nullable=False, comment="Time of Entry"
    )

    # Document Classification
    document_type: Mapped[str] = mapped_column(
        String(2), nullable=True, comment="Document Type"
    )

    # Reference & Text
    reference: Mapped[str | None] = mapped_column(
        String(16), comment="Reference Document Number"
    )
    header_text: Mapped[str | None] = mapped_column(
        String(25), comment="Document Header Text"
    )

    # User Information
    created_by_user: Mapped[str] = mapped_column(
        String(12), nullable=False, comment="User Name who created the document"
    )

    __table_args__ = (
        Index("idx_gr_hdr_stg_mat_doc_num", "material_document_number"),
        Index(
            "idx_gr_hdr_stg_document_year", "material_document_number", "fiscal_year"
        ),
        Index("idx_gr_hdr_stg_posting_date", "posting_date"),
        Index("idx_gr_hdr_stg_entry_date", "entry_date"),
        Index("idx_gr_hdr_stg_document_date", "document_date"),
        Index("idx_gr_hdr_stg_sync_ts", "sync_timestamp"),
        Index("idx_gr_hdr_stg_batch", "batch_id"),
        {"schema": settings.DATABASE_SCHEMA},
    )


class ModelGRItemStaging(BaseIdORM, BaseAuditORM, AuditMixin):
    """GR Item Staging Table - Raw data from SAP"""

    __tablename__ = "staging_goods_receipt_item"

    # Business Keys
    material_document_number: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Material Document Number"
    )
    fiscal_year: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="Fiscal Year"
    )
    item_number: Mapped[str] = mapped_column(
        String(5), nullable=False, comment="Item Number"
    )

    # Movement Control
    movement_type: Mapped[str] = mapped_column(
        String(3), nullable=False, comment="Movement Type (Stock Transaction Type)"
    )
    auto_item_flag: Mapped[str | None] = mapped_column(
        String(1), comment="Automatically created item"
    )

    document_posting_type: Mapped[str] = mapped_column(
        String(1), nullable=True, comment="Material Document Posting Type"
    )
    """
    1: Return Delivery
    2: Reversal
    """

    document_is_cancelled: Mapped[bool | None] = mapped_column(
        Boolean, default=False, comment="Document is cancelled"
    )

    # Material Information
    material_number: Mapped[str] = mapped_column(
        String(40), nullable=False, comment="Material Number"
    )
    plant: Mapped[str | None] = mapped_column(String(4), comment="Plant")
    storage_location: Mapped[str | None] = mapped_column(
        String(4), comment="Storage Location"
    )
    batch_number: Mapped[str | None] = mapped_column(String(10), comment="Batch Number")

    # Stock Classification
    stock_type: Mapped[str | None] = mapped_column(String(2), comment="Stock Type")
    special_stock_indicator: Mapped[str | None] = mapped_column(
        String(1), comment="Special Stock Indicator"
    )

    # Transaction Control
    debit_credit_indicator: Mapped[str | None] = mapped_column(
        String(1), comment="Debit/Credit Indicator"
    )

    # Business Partner Information
    vendor_code: Mapped[str | None] = mapped_column(
        String(10), comment="Vendor's Account Number"
    )
    customer_code: Mapped[str | None] = mapped_column(
        String(10), comment="Customer Account"
    )

    # Sales Order Reference
    sales_order_number: Mapped[str | None] = mapped_column(
        String(10), comment="Sales Order Number"
    )
    sales_order_item: Mapped[str | None] = mapped_column(
        String(6), comment="Sales Order Item"
    )

    # Purchase Order Reference
    purchase_order_number: Mapped[str | None] = mapped_column(
        String(10), comment="Purchase Order Number"
    )
    purchase_order_item: Mapped[str | None] = mapped_column(
        String(5), comment="Purchase Order Item"
    )

    # Quantities
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(13, 3), default=Decimal("0.000"), comment="Quantity"
    )
    base_unit: Mapped[str | None] = mapped_column(
        String(3), comment="Base Unit of Measure"
    )
    entry_quantity: Mapped[Decimal] = mapped_column(
        Numeric(13, 3), default=Decimal("0.000"), comment="Entry Quantity"
    )
    entry_unit: Mapped[str | None] = mapped_column(String(3), comment="Unit of Entry")
    po_price_quantity: Mapped[Decimal] = mapped_column(
        Numeric(13, 3), default=Decimal("0.000"), comment="PO Price Quantity"
    )
    po_price_unit: Mapped[str | None] = mapped_column(
        String(3), comment="PO Price Unit"
    )

    # Valuation
    currency: Mapped[str | None] = mapped_column(String(5), comment="Currency")
    amount_local_currency: Mapped[Decimal] = mapped_column(
        Numeric(13, 2), default=Decimal("0.00"), comment="Amount in Local Currency"
    )

    # Document References
    reference_document_number: Mapped[str | None] = mapped_column(
        String(10), comment="Reference Document Number"
    )
    reference_item: Mapped[str | None] = mapped_column(
        String(5), comment="Reference Item"
    )

    reference_document_fiscal_year: Mapped[int] = mapped_column(
        Integer, nullable=True, comment="Reference Document Fiscal Year"
    )

    # Reversed Document
    reversed_material_document: Mapped[str | None] = mapped_column(
        String(10), comment="Reversed Material Document Number"
    )
    reversed_material_doc_item: Mapped[str | None] = mapped_column(
        String(5), comment="Reversed Material Document Item"
    )

    reversed_document_fiscal_year: Mapped[int] = mapped_column(
        Integer, nullable=True, comment="Reference Document Fiscal Year"
    )

    # Order Information
    order_number: Mapped[str | None] = mapped_column(String(12), comment="Order Number")

    # Receiving Information (for transfer postings)
    receiving_material: Mapped[str | None] = mapped_column(
        String(40), comment="Receiving Material"
    )
    receiving_plant: Mapped[str | None] = mapped_column(
        String(4), comment="Receiving Plant"
    )
    receiving_storage_location: Mapped[str | None] = mapped_column(
        String(4), comment="Receiving Storage Location"
    )
    receiving_batch: Mapped[str | None] = mapped_column(
        String(10), comment="Receiving Batch"
    )

    # Movement Control
    movement_indicator: Mapped[str | None] = mapped_column(
        String(1), comment="Movement Indicator"
    )

    # Status Fields

    item_status: Mapped[str] = mapped_column(
        String(2), default="01", comment="Item Status"
    )
    posting_status: Mapped[str] = mapped_column(
        String(2), default="01", comment="Posting Status"
    )

    __table_args__ = (
        Index(
            "idx_gr_item_staging_doc_item_number",
            "material_document_number",
            "fiscal_year",
            "item_number",
        ),
        Index(
            "idx_gr_item_staging_material_document_number", "material_document_number"
        ),
        Index("idx_gr_item_staging_material_number", "material_number"),
        Index("idx_gr_item_staging_plant", "plant"),
        Index("idx_gr_item_staging_purchase_order_number", "purchase_order_number"),
        Index(
            "idx_gr_item_staging_purchase_order",
            "purchase_order_number",
            "purchase_order_item",
        ),
        Index("idx_gr_item_staging_vendor_code", "vendor_code"),
        Index("idx_gr_item_staging_movement_type", "movement_type"),
        Index("idx_gr_item_staging_sync", "sync_timestamp"),
        Index("idx_gr_item_staging_batch", "batch_id"),
        {"schema": settings.DATABASE_SCHEMA},
    )
