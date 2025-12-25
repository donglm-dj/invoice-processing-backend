# database/models/__init__.py
# isort: off
from app.database.models.audit.pipeline_log import DataQualityLog, PipelineLog
from app.database.models.base import Base

# Import theo đúng thứ tự dependency (dim trước fact)
from app.database.models.main.dim_company import ModelCompany
from app.database.models.main.dim_branch import ModelBranch
from app.database.models.main.dim_department import ModelDepartment
from app.database.models.main.dim_material import ModelMaterial
from app.database.models.main.dim_team import ModelTeam
from app.database.models.main.dim_vendor import ModelVendor
from app.database.models.main.fact_purchase_order import (
    ModelPurchaseOrderHeader,
    ModelPurchaseOrderItem,
)
from app.database.models.main.fact_goods_receipt import (
    ModelGoodsReceiptHeader,
    ModelGoodsReceiptItem,
)
from app.database.models.main.fact_invoice import ModelInvoiceHeader, ModelInvoiceItem

from app.database.models.staging.staging_material import ModelMaterialStaging
from app.database.models.staging.staging_vendor import ModelVendorStaging

from app.database.models.staging.staging_purchase_order import (
    ModelPOHeaderStaging,
    ModelPOItemStaging,
)
from app.database.models.staging.staging_goods_receipt import (
    ModelGRHeaderStaging,
    ModelGRItemStaging,
)
from app.database.models.main.service_post_queue import (
    ModelPostQueue,
    ModelPostQueueAttempt,
    ModelPostQueueItem,
)

__all__ = [
    "Base",
    "ModelCompany",
    "ModelBranch",
    "ModelDepartment",
    "ModelTeam",
    "ModelMaterial",
    "ModelVendor",
    "ModelPurchaseOrderHeader",
    "ModelPurchaseOrderItem",
    "ModelGoodsReceiptHeader",
    "ModelGoodsReceiptItem",
    "ModelInvoiceHeader",
    "ModelInvoiceItem",
    "ModelPostQueue",
    "ModelPostQueueItem",
    "ModelPostQueueAttempt",
    "ModelPOHeaderStaging",
    "ModelPOItemStaging",
    "ModelGRHeaderStaging",
    "ModelGRItemStaging",
    "ModelMaterialStaging",
    "ModelVendorStaging",
    "PipelineLog",
    "DataQualityLog",
]
