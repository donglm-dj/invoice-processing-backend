from fastapi import FastAPI
from api.routers import router
from core.database import Base, engine
from core.db_models import EmailMetadataDB, InvoiceDB, InvoiceItemDB # noqa: F401

# Create database tables
# Base.metadata.create_all(bind=engine) # This will be called explicitly or via migrations

app = FastAPI(
    title="Invoice Processing Automation API",
    description="API for accessing invoice and email data from the Invoice Processing Automation system.",
    version="1.0.0",
    openapi_url="/openapi.json" # Default, but good to be explicit
)

app.include_router(router, prefix="/api/v1")

@app.get("/")
async def root():
    return {"message": "Welcome to the Invoice Processing Automation API"}

if __name__ == "__main__":
    import uvicorn
    # Create tables if running directly
    Base.metadata.create_all(bind=engine)
    uvicorn.run(app, host="0.0.0.0", port=8110)

