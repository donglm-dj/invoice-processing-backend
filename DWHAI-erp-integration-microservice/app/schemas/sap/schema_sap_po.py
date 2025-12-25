from datetime import date
from decimal import Decimal
from typing import Optional

from pydantic import Field, validator

from app.schemas.base import BaseSchema


class SchemaSAPPOHeaderResponse(BaseSchema):
    """SAP API Response Schema cho PO Header với field aliases"""

    # Mapped từ SAP field names
    po_number: str = Field(..., alias="PurchaseOrder", max_length=10)

    company_code: Optional[str] = Field(None, alias="CompanyCode", max_length=4)
    document_type_category: Optional[str] = Field(
        None, alias="PurchasingDocumentCategory", max_length=1
    )
    document_type: Optional[str] = Field(None, alias="PurchaseOrderType", max_length=4)

    control_indicator: Optional[str] = Field(
        None, alias="ControlIndicator", max_length=1
    )
    deletion_flag: Optional[str] = Field(
        None, alias="PurchasingDocumentDeletionCode", max_length=1
    )

    creation_date: Optional[date] = Field(None, alias="CreationDate")
    created_by_user: Optional[str] = Field(None, alias="CreatedByUser", max_length=12)

    vendor_code: Optional[str] = Field(None, alias="Supplier", max_length=10)
    payment_terms: Optional[str] = Field(None, alias="PaymentTerms", max_length=4)
    purchasing_org: Optional[str] = Field(
        None, alias="PurchasingOrganization", max_length=4
    )
    purchasing_group: Optional[str] = Field(None, alias="PurchasingGroup", max_length=3)
    currency_code: Optional[str] = Field(None, alias="DocumentCurrency", max_length=5)
    document_date: Optional[date] = Field(None, alias="PurchaseOrderDate")
    your_reference: Optional[str] = Field(None, alias="YourReference", max_length=12)
    our_reference: Optional[str] = Field(None, alias="OurReference", max_length=12)
    collective_number: Optional[str] = Field(
        None, alias="CollectiveNumber", max_length=10
    )
    issuing_plant: Optional[str] = Field(None, alias="SupplyingPlant", max_length=4)

    class Config:
        populate_by_name = True
        str_strip_whitespace = True


class SchemaSAPPOItemResponse(BaseSchema):
    """SAP API Response Schema cho PO Item với field aliases"""

    # Primary Keys
    po_number: str = Field(..., alias="PurchaseOrder", max_length=10)
    item_number: str = Field(..., alias="PurchaseOrderItem", max_length=5)

    # Item Details
    deletion_flag: Optional[str] = Field(
        None, alias="PurchasingDocumentDeletionCode", max_length=1
    )
    short_text: Optional[str] = Field(
        None, alias="PurchaseOrderItemText", max_length=40
    )
    material_number: Optional[str] = Field(None, alias="Material", max_length=40)
    plant: Optional[str] = Field(None, alias="Plant", max_length=4)
    storage_location: Optional[str] = Field(None, alias="StorageLocation", max_length=4)
    material_group: Optional[str] = Field(None, alias="MaterialGroup", max_length=9)
    info_record: Optional[str] = Field(
        None, alias="PurchasingInfoRecord", max_length=10
    )
    supplier_material: Optional[str] = Field(
        None, alias="SupplierMaterialNumber", max_length=35
    )

    # Quantities
    order_quantity: Optional[Decimal] = Field(None, alias="OrderQuantity")
    order_unit: Optional[str] = Field(
        None, alias="PurchaseOrderQuantityUnit", max_length=3
    )
    price_unit: Optional[str] = Field(None, alias="OrderPriceUnit", max_length=3)

    # Pricing
    net_price: Optional[Decimal] = Field(None, alias="NetPriceAmount")
    price_per_unit: Optional[Decimal] = Field(None, alias="NetPriceQuantity")
    net_value: Optional[Decimal] = Field(None, alias="NetOrderValue")
    gross_value: Optional[Decimal] = Field(None, alias="GrossOrderValue")
    tax_code: Optional[str] = Field(None, alias="TaxCode", max_length=2)

    # Tolerances
    overdelivery_tolerance: Optional[Decimal] = Field(
        None, alias="OverdelivTolrtdLmtRatioInPct"
    )
    unlimited_overdelivery: Optional[bool] = Field(
        None, alias="UnlimitedOverdeliveryIsAllowed"
    )
    underdelivery_tolerance: Optional[Decimal] = Field(
        None, alias="UnderdelivTolrtdLmtRatioInPct"
    )

    # Status Indicators
    delivery_complete: Optional[bool] = Field(None, alias="IsCompletelyDelivered")
    final_invoice: Optional[bool] = Field(None, alias="IsFinallyInvoiced")
    item_category: Optional[str] = Field(
        None, alias="PurchaseOrderItemCategory", max_length=1
    )
    account_assignment_category: Optional[str] = Field(
        None, alias="AccountAssignmentCategory", max_length=1
    )
    partial_invoice_flag: Optional[bool] = Field(None, alias="PartialInvoice")

    # GR/IR Indicators
    goods_receipt_indicator: Optional[bool] = Field(
        None, alias="GoodsReceiptIsExpected"
    )
    goods_receipt_non_valuated: Optional[bool] = Field(
        None, alias="GoodsReceiptIsNonValuated"
    )
    invoice_receipt_indicator: Optional[bool] = Field(None, alias="InvoiceIsExpected")
    gr_based_invoice_verification: Optional[bool] = Field(
        None, alias="InvoiceIsGoodsReceiptBased"
    )

    # Purchase Requisition
    requisition_number: Optional[str] = Field(
        None, alias="PurchaseRequisition", max_length=10
    )
    requisition_item: Optional[str] = Field(
        None, alias="PurchaseRequisitionItem", max_length=5
    )

    @validator(
        "order_quantity",
        "net_price",
        "price_per_unit",
        "net_value",
        "gross_value",
        "overdelivery_tolerance",
        "underdelivery_tolerance",
        pre=True,
    )
    def parse_decimal(cls, v):
        if v is None or v == "":
            return None
        try:
            return Decimal(str(v))
        except:  # noqa: E722
            return None

    class Config:
        populate_by_name = True
        str_strip_whitespace = True
