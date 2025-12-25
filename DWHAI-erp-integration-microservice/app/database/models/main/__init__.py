"""
Models Package

Centralized imports for all SQLAlchemy models
"""

# Import base first
from app.database.models.base import Base
from app.database.models.main.dim_branch import ModelBranch

# Import dimension tables
from app.database.models.main.dim_company import ModelCompany
from app.database.models.main.dim_department import ModelDepartment
from app.database.models.main.dim_material import ModelMaterial
from app.database.models.main.dim_team import ModelTeam
from app.database.models.main.dim_vendor import ModelVendor
from app.database.models.main.fact_goods_receipt import (
    ModelGoodsReceiptHeader,
    ModelGoodsReceiptItem,
)
from app.database.models.main.fact_invoice import ModelInvoiceHeader, ModelInvoiceItem

# Import fact tables
from app.database.models.main.fact_purchase_order import (
    ModelPurchaseOrderHeader,
    ModelPurchaseOrderItem,
)

# Import posting tables
from app.database.models.main.service_post_queue import (
    ModelPostQueue,
    ModelPostQueueAttempt,
    ModelPostQueueItem,
)

# Make all models available at package level
__all__ = [
    # Base
    "Base",
    # Dimensions
    "ModelCompany",
    "ModelBranch",
    "ModelDepartment",
    "ModelTeam",
    "ModelMaterial",
    "ModelVendor",
    # Facts
    "ModelInvoiceHeader",
    "ModelInvoiceItem",
    "ModelPurchaseOrderHeader",
    "ModelPurchaseOrderItem",
    "ModelGoodsReceiptHeader",
    "ModelGoodsReceiptItem",
    # Posting
    "ModelPostQueue",
    "ModelPostQueueItem",
    "ModelPostQueueAttempt",
]
