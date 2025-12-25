# tests/run_match_test.py
import asyncio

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
    # transport = httpx.ASGITransport(app=app)

    # async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
    #     payload = {
    #         "invoice_id": "e3689c77-917b-4252-bfec-49ec97c32bf1",
    #         "priority": 5,
    #         "sap_client": 12,
    #     }
    #     r = await client.post("/api/v1/execute/single", json=payload)

    client = TestClient(app)

    invoice_id = "ac89471d-66b0-435a-b9fb-4388f801ac50"

    r = client.post(f"/api/v1/posting/execute/single/{invoice_id}")
    trace_logger.info(f"Test response {r.status_code} - {r.text[:200]}")

    # print(">>> Available routes in app:")

    # for route in app.routes:
    #     if isinstance(route, APIRoute):
    #         print(f"{route.path} -> {route.methods}")
    #     else:
    #         print(f"{type(route)}")


if __name__ == "__main__":
    asyncio.run(run_test())
