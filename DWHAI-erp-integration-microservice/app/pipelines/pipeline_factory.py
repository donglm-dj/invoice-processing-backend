# app/pipelines/pipeline_factory.py

from typing import List

from app.domain.enums import (
    IngestionPipelineName,
    PostingPipelineName,
    TransformPipelineName,
)
from app.pipelines.inbound.pipeline_good_receipt import (
    GRIngestionPipeline,
    GRTransformPipeline,
)
from app.pipelines.inbound.pipeline_material import (
    MaterialIngestionPipeline,
    MaterialTransformPipeline,
)
from app.pipelines.inbound.pipeline_purchase_order import (
    POIngestionPipeline,
    POTransformPipeline,
)
from app.pipelines.inbound.pipeline_vendor import (
    VendorIngestionPipeline,
    VendorTransformPipeline,
)
from app.pipelines.outbound.pipeline_invoice_posting import (
    InvoicePostingPipeline,
    PostingCleanupPipeline,
    PostingHealthCheckPipeline,
    PostingRetryPipeline,
)


class PipelineFactory:
    """Factory for creating pipeline instances"""

    def __init__(self):
        self.pipelines = {
            # Data Sync Pipelines (SAP → Staging)
            IngestionPipelineName.MATERIAL.value: MaterialIngestionPipeline,
            IngestionPipelineName.VENDOR.value: VendorIngestionPipeline,
            IngestionPipelineName.PURCHASE_ORDER.value: POIngestionPipeline,
            IngestionPipelineName.GOODS_RECEIPT.value: GRIngestionPipeline,
            # Transform Pipelines (Staging → Main)
            TransformPipelineName.MATERIAL.value: MaterialTransformPipeline,
            TransformPipelineName.VENDOR.value: VendorTransformPipeline,
            TransformPipelineName.PURCHASE_ORDER.value: POTransformPipeline,
            TransformPipelineName.GOODS_RECEIPT.value: GRTransformPipeline,
            # Posting Pipelines (DWH → ERP)
            PostingPipelineName.INVOICE.value: InvoicePostingPipeline,
            "posting_invoice_retry": PostingRetryPipeline,
            "posting_queue_cleanup": PostingCleanupPipeline,
            "posting_health_check": PostingHealthCheckPipeline,
        }

    def create_pipeline(self, pipeline_name: str):
        """Create pipeline instance by name"""
        pipeline_class = self.pipelines.get(pipeline_name)

        if not pipeline_class:
            raise ValueError(
                f"Unknown pipeline: {pipeline_name}. Available pipelines: {list(self.pipelines.keys())}"
            )

        return pipeline_class()

    def get_available_pipelines(self) -> List[str]:
        """Get list of available pipeline names"""
        return list(self.pipelines.keys())

    def get_inbound_pipelines(self) -> List[str]:
        """Get list of inbound pipeline names"""
        inbound_keywords = ["ingest", "transform", "ingestion"]
        return [
            name
            for name in self.pipelines.keys()
            if any(keyword in name for keyword in inbound_keywords)
        ]

    def get_outbound_pipelines(self) -> List[str]:
        """Get list of outbound pipeline names"""
        outbound_keywords = ["posting", "batch"]
        return [
            name
            for name in self.pipelines.keys()
            if any(keyword in name for keyword in outbound_keywords)
        ]

    def get_pipeline_info(self, pipeline_name: str) -> dict:
        """Get information about a specific pipeline"""
        pipeline_class = self.pipelines.get(pipeline_name)

        if not pipeline_class:
            return {"error": f"Pipeline {pipeline_name} not found"}

        # Determine pipeline category
        if any(keyword in pipeline_name for keyword in ["ingest", "ingestion"]):
            category = "inbound_ingestion"
        elif any(keyword in pipeline_name for keyword in ["transform"]):
            category = "inbound_transformation"
        elif any(keyword in pipeline_name for keyword in ["posting", "batch"]):
            category = "outbound_posting"
        else:
            category = "unknown"

        return {
            "name": pipeline_name,
            "class": pipeline_class.__name__,
            "module": pipeline_class.__module__,
            "category": category,
            "doc": pipeline_class.__doc__ or "No description available",
        }

    def validate_pipeline_name(self, pipeline_name: str) -> bool:
        """Validate if pipeline name exists"""
        return pipeline_name in self.pipelines

    def register_pipeline(self, name: str, pipeline_class) -> None:
        """Register a new pipeline dynamically"""
        self.pipelines[name] = pipeline_class

    def unregister_pipeline(self, name: str) -> bool:
        """Unregister a pipeline"""
        if name in self.pipelines:
            del self.pipelines[name]
            return True
        return False
