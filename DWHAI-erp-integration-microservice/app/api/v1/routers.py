from fastapi import APIRouter

from app.api.v1.endpoints.access import (
    data_access_branch,
    data_access_company,
    data_access_department,
    data_access_goods_receipt,
    data_access_invoice,
    data_access_material,
    data_access_post_queue,
    data_access_purchase_order,
    data_access_team,
    data_access_vendor,
)
from app.api.v1.endpoints.integration import (
    data_ingestion,
    data_posting,
    data_transform,
    jobs,
    pipeline_logs,
)

api_router = APIRouter(prefix="/api/v1")

# include router local
api_router.include_router(data_ingestion.router)

api_router.include_router(data_transform.router)

api_router.include_router(data_posting.router)

api_router.include_router(pipeline_logs.router)

api_router.include_router(jobs.router)

# router for data access
api_router.include_router(data_access_company.router)
api_router.include_router(data_access_branch.router)
api_router.include_router(data_access_department.router)
api_router.include_router(data_access_team.router)
api_router.include_router(data_access_material.router)
api_router.include_router(data_access_vendor.router)
api_router.include_router(data_access_purchase_order.router)
api_router.include_router(data_access_goods_receipt.router)
api_router.include_router(data_access_invoice.router)
api_router.include_router(data_access_post_queue.router)
