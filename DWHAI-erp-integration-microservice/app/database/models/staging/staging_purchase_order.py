from __future__ import annotations

from decimal import Decimal

from sqlalchemy import Boolean, Date, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import AuditMixin, BaseAuditORM, BaseIdORM


class ModelPOHeaderStaging(BaseIdORM, BaseAuditORM, AuditMixin):
    """PO Header Staging Table - Raw data from SAP"""

    __tablename__ = "staging_purchase_order_header"

    # Business Key
    po_number: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Purchase Order Number"
    )

    # Company & Organization
    company_code: Mapped[str | None] = mapped_column(String(4), comment="Company Code")
    purchasing_org: Mapped[str | None] = mapped_column(
        String(4), comment="Purchasing Organization"
    )
    purchasing_group: Mapped[str | None] = mapped_column(
        String(3), comment="Purchasing Group"
    )

    # Document Classification
    document_type_category: Mapped[str | None] = mapped_column(
        String(1), comment="Document Type Category"
    )
    document_type: Mapped[str | None] = mapped_column(
        String(4), comment="Document Type"
    )
    control_indicator: Mapped[str | None] = mapped_column(
        String(1), comment="Control Indicator"
    )
    deletion_flag: Mapped[str] = mapped_column(
        String(1), default="", comment="Deletion Flag"
    )

    # Important Dates
    creation_date: Mapped[Date | None] = mapped_column(Date, comment="Creation Date")
    document_date: Mapped[Date | None] = mapped_column(Date, comment="Document Date")
    created_by_user: Mapped[str | None] = mapped_column(
        String(12), comment="Created By User"
    )

    # Vendor
    vendor_code: Mapped[str | None] = mapped_column(String(10), comment="Vendor Code")

    # Terms & Currency
    payment_terms: Mapped[str | None] = mapped_column(
        String(4), comment="Payment Terms"
    )
    currency_code: Mapped[str | None] = mapped_column(String(5), comment="Currency")

    # References
    your_reference: Mapped[str | None] = mapped_column(
        String(12), comment="Your Reference"
    )
    our_reference: Mapped[str | None] = mapped_column(
        String(12), comment="Our Reference"
    )
    collective_number: Mapped[str | None] = mapped_column(
        String(10), comment="Collective Number"
    )
    issuing_plant: Mapped[str | None] = mapped_column(
        String(4), comment="Issuing Plant"
    )

    __table_args__ = (
        Index("idx_po_header_staging_po_number", "po_number"),
        Index("idx_po_header_staging_company_code", "company_code"),
        Index("idx_po_header_staging_vendor_code", "vendor_code"),
        Index("idx_po_header_staging_sync", "sync_timestamp"),
        Index("idx_po_header_staging_batch", "batch_id"),
        {"schema": settings.DATABASE_SCHEMA},
    )


class ModelPOItemStaging(BaseIdORM, BaseAuditORM, AuditMixin):
    """PO Item Staging Table - Raw data from SAP"""

    __tablename__ = "staging_purchase_order_item"

    # Business Keys
    po_number: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Purchase Order Number"
    )
    item_number: Mapped[str] = mapped_column(
        String(5), nullable=False, comment="Item Number"
    )

    # Item Control
    deletion_flag: Mapped[str] = mapped_column(
        String(1), default="", comment="Deletion Flag"
    )
    item_category: Mapped[str | None] = mapped_column(
        String(1), comment="Item Category"
    )

    # Material Information
    short_text: Mapped[str | None] = mapped_column(String(40), comment="Short Text")
    material_number: Mapped[str | None] = mapped_column(
        String(40), comment="Material Number"
    )
    plant: Mapped[str | None] = mapped_column(String(4), comment="Plant")
    storage_location: Mapped[str | None] = mapped_column(
        String(4), comment="Storage Location"
    )
    material_group: Mapped[str | None] = mapped_column(
        String(9), comment="Material Group"
    )
    info_record: Mapped[str | None] = mapped_column(String(10), comment="Info Record")
    supplier_material: Mapped[str | None] = mapped_column(
        String(35), comment="Supplier Material Number"
    )

    # Quantity & UOM
    order_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(13, 3), comment="Order Quantity"
    )
    order_unit: Mapped[str | None] = mapped_column(String(3), comment="Order Unit")
    price_unit: Mapped[str | None] = mapped_column(String(3), comment="Price Unit")

    # Pricing
    net_price: Mapped[Decimal | None] = mapped_column(
        Numeric(11, 2), comment="Net Price"
    )
    price_per_unit: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 0), comment="Price Per Unit"
    )
    net_value: Mapped[Decimal | None] = mapped_column(
        Numeric(13, 2), comment="Net Value"
    )
    gross_value: Mapped[Decimal | None] = mapped_column(
        Numeric(13, 2), comment="Gross Value"
    )
    tax_code: Mapped[str | None] = mapped_column(String(2), comment="Tax Code")

    # Delivery Control
    overdelivery_tolerance: Mapped[Decimal | None] = mapped_column(
        Numeric(3, 1), comment="Overdelivery Tolerance %"
    )
    unlimited_overdelivery: Mapped[bool | None] = mapped_column(
        Boolean, comment="Unlimited Overdelivery"
    )
    underdelivery_tolerance: Mapped[Decimal | None] = mapped_column(
        Numeric(3, 1), comment="Underdelivery Tolerance %"
    )

    # Status
    delivery_complete: Mapped[bool | None] = mapped_column(
        Boolean, comment="Delivery Complete"
    )
    final_invoice: Mapped[bool | None] = mapped_column(Boolean, comment="Final Invoice")

    # Account Assignment
    account_assignment_category: Mapped[str | None] = mapped_column(
        String(1), comment="Account Assignment Category"
    )
    partial_invoice_flag: Mapped[bool | None] = mapped_column(
        Boolean, comment="Partial Invoice Flag"
    )

    # GR/IR Control
    goods_receipt_indicator: Mapped[bool | None] = mapped_column(
        Boolean, comment="Goods Receipt Required"
    )
    goods_receipt_non_valuated: Mapped[bool | None] = mapped_column(
        Boolean, comment="GR Non-Valuated"
    )
    invoice_receipt_indicator: Mapped[bool | None] = mapped_column(
        Boolean, comment="Invoice Receipt Required"
    )
    gr_based_invoice_verification: Mapped[bool | None] = mapped_column(
        Boolean, comment="GR-Based IV"
    )

    # Purchase Requisition Reference
    requisition_number: Mapped[str | None] = mapped_column(
        String(10), comment="Purchase Requisition Number"
    )
    requisition_item: Mapped[str | None] = mapped_column(
        String(5), comment="Purchase Requisition Item"
    )

    __table_args__ = (
        Index("idx_po_item_staging_po_item", "po_number", "item_number"),
        Index("idx_po_item_staging_po_number", "po_number"),
        Index("idx_po_item_staging_material_number", "material_number"),
        Index("idx_po_item_staging_plant", "plant"),
        Index("idx_po_item_staging_sync", "sync_timestamp"),
        Index("idx_po_item_staging_batch", "batch_id"),
        {"schema": settings.DATABASE_SCHEMA},
    )
