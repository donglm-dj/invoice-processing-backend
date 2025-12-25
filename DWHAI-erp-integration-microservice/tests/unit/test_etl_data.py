# tests/run_match_test.py
import asyncio
from datetime import date

from fastapi.testclient import TestClient

# now import app and run ASGI requests
from app.main import app
from app.utils.tracer import TraceMode, enable_tracing_for_package, trace_logger

# bật tracing _trước_ khi import app/main
enable_tracing_for_package("app.api", reload_modules=False)
enable_tracing_for_package("app.pipelines", reload_modules=False)
enable_tracing_for_package("app.services", reload_modules=False)
trace_logger.set_trace_mode(TraceMode.DETAILED)
# truncate log file safely (Windows-friendly)
with open("logs/trace_log.txt", "w", encoding="utf-8"):
    pass
with open("logs/trace_log.json", "w", encoding="utf-8"):
    pass


async def run_test():
    client = TestClient(app)

    # 1️⃣ Test /api/v1/ingestion/purchase-orders (BODY)
    payload_po = {
        "start_date": str(date(2025, 9, 26)),
        "end_date": str(date(2025, 9, 26)),
        "company_code": "1000",
        "batch_size": 1000,
        "run_in_background": True,
    }
    r = client.post("/api/v1/ingestion/purchase-orders", json=payload_po)
    trace_logger.info(
        f"[TEST] /ingestion/purchase-orders → {r.status_code} | body={payload_po} | resp={r.text[:200]}"
    )

    payload_po = {
        "start_date": str(date(2025, 10, 24)),
        "end_date": str(date(2025, 10, 24)),
        "company_code": "1000",
        "batch_size": 1000,
        "run_in_background": True,
    }
    r = client.post("/api/v1/ingestion/purchase-orders", json=payload_po)
    trace_logger.info(
        f"[TEST] /ingestion/purchase-orders → {r.status_code} | body={payload_po} | resp={r.text[:200]}"
    )

    # 2️⃣ Test /api/v1/ingestion/goods-receipts (BODY)
    payload_gr = {
        "start_date": str(date(2025, 9, 26)),
        "end_date": str(date(2025, 9, 26)),
        "company_code": "1000",
        "purchase_order": None,
        "material_doc": None,
        "batch_size": 1000,
        "run_in_background": False,
    }
    r = client.post("/api/v1/ingestion/goods-receipts", json=payload_gr)
    trace_logger.info(
        f"[TEST] /ingestion/goods-receipts → {r.status_code} | body={payload_gr} | resp={r.text[:200]}"
    )

    payload_gr = {
        "start_date": str(date(2025, 10, 24)),
        "end_date": str(date(2025, 10, 24)),
        "company_code": "1000",
        "purchase_order": None,
        "material_doc": None,
        "batch_size": 1000,
        "run_in_background": False,
    }
    r = client.post("/api/v1/ingestion/goods-receipts", json=payload_gr)
    trace_logger.info(
        f"[TEST] /ingestion/goods-receipts → {r.status_code} | body={payload_gr} | resp={r.text[:200]}"
    )

    payload_gr = {
        "start_date": str(date(2025, 10, 28)),
        "end_date": str(date(2025, 10, 28)),
        "company_code": "1000",
        "purchase_order": None,
        "material_doc": None,
        "batch_size": 1000,
        "run_in_background": False,
    }
    r = client.post("/api/v1/ingestion/goods-receipts", json=payload_gr)
    trace_logger.info(
        f"[TEST] /ingestion/goods-receipts → {r.status_code} | body={payload_gr} | resp={r.text[:200]}"
    )

    # 3️⃣ Test /api/v1/transform/purchase-orders (QUERY PARAM)
    params_po = {
        "batch_id": None,
        "limit": 1000,
        "merge_strategy": "overwrite",
        "run_in_background": False,
    }
    # loại None vì query param không nhận None
    params_po = {k: v for k, v in params_po.items() if v is not None}
    r = client.post("/api/v1/transform/purchase-orders", params=params_po)
    trace_logger.info(
        f"[TEST] /transform/purchase-orders → {r.status_code} | params={params_po} | resp={r.text[:200]}"
    )

    # 4️⃣ Test /api/v1/transform/goods-receipts (QUERY PARAM)
    params_gr = {
        "batch_id": None,
        "limit": 1000,
        "material_doc": None,
        "purchase_order": None,
        "merge_strategy": "overwrite",
        "run_in_background": False,
    }
    params_gr = {k: v for k, v in params_gr.items() if v is not None}
    r = client.post("/api/v1/transform/goods-receipts", params=params_gr)
    trace_logger.info(
        f"[TEST] /transform/goods-receipts → {r.status_code} | params={params_gr} | resp={r.text[:200]}"
    )

    trace_logger.info("✅ All test routes executed successfully.")

    # print(">>> Available routes in app:")

    # for route in app.routes:
    #     if isinstance(route, APIRoute):
    #         print(f"{route.path} -> {route.methods}")
    #     else:
    #         print(f"{type(route)}")


if __name__ == "__main__":
    asyncio.run(run_test())
