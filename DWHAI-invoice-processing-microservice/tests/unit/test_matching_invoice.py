# tests/run_match_test.py
import asyncio

import httpx

# now import app and run ASGI requests
from app.main import app
from app.utils.tracer import TraceMode, enable_tracing_for_package, trace_logger

# bật tracing _trước_ khi import app/main
enable_tracing_for_package("app.api", reload_modules=False)
enable_tracing_for_package("app.clients", reload_modules=False)
enable_tracing_for_package("app.core", reload_modules=False)
enable_tracing_for_package("app.services", reload_modules=False)
enable_tracing_for_package("app.config", reload_modules=False)
trace_logger.set_trace_mode(TraceMode.DETAILED)
# truncate log file safely (Windows-friendly)
with open("logs/trace_log.txt", "w", encoding="utf-8"):
    pass
with open("logs/trace_log.json", "w", encoding="utf-8"):
    pass


async def run_test():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # payload = {
        #     "invoice_id": "0aeab3c6-b7f8-4987-bc40-13ea075b81dc",
        #     "rule_override": None,
        #     "matching_type_override": None,
        #     "force_reprocess": True,
        # }
        # r = await client.post("/api/v1/matching/execution/invoice", json=payload)

        payload = {
            "invoice_ids": [
                "58e5d4e3-e66b-432e-86fd-2b5242a81471",
                # "f80131f2-7f2d-426c-bc48-413a1bfbd4f1",
                # "64444c3d-4825-433b-8950-3ed591936d09",
                # "2896018a-b474-40ec-ab1c-2a080684965e",
            ],
            "rule_override": None,
            "matching_type_override": None,
            "force_reprocess": True,
            "max_concurrent": 3,
        }
        r = await client.post("/api/v1/matching/execution/batch", json=payload)
        trace_logger.info(f"Test response {r.status_code} - {r.text[:200]}")


if __name__ == "__main__":
    asyncio.run(run_test())
