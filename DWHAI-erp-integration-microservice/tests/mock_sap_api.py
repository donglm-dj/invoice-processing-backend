import uuid

from fastapi import FastAPI, Form, Request
from fastapi.responses import JSONResponse

from app.core.config import settings

app = FastAPI(title="Mock SAP API", version="1.0.0")


# ======================
# 1. OAuth Token Endpoint
# ======================
@app.post("/sap/bc/rest/oauth2/token")
async def mock_token(
    request: Request,
    grant_type: str = Form(...),
    client_id: str = Form(...),
    client_secret: str = Form(...),
    username: str = Form(...),
    password: str = Form(...),
):
    body = await request.form()
    print("📌 Received form data:", dict(body))

    if client_id != settings.SAP_CLIENT or client_secret != settings.SAP_SECRET:
        return JSONResponse(
            status_code=401,
            content={
                "error": "invalid_client",
                "error_description": "Invalid client credentials",
            },
        )

    if username != settings.SAP_USERNAME or password != settings.SAP_PASSWORD:
        return JSONResponse(
            status_code=401,
            content={
                "error": "invalid_grant",
                "error_description": "Invalid username or password",
            },
        )

    return {
        "access_token": str(uuid.uuid4()),
        "token_type": "Bearer",
        "expires_in": 3600,
        "scope": "PO_READ",
    }


# ======================
# 2. PO List Endpoint (OData style)
# ======================
@app.get("/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder")
async def mock_purchase_orders():
    """
    Mock SAP Purchase Orders OData response
    """
    return {
        "d": {
            "results": [
                {
                    "PurchasingDocument": "4500000010",
                    "CompanyCode": "1000",
                    "PurchasingDocumentType": "NB",
                    "CreatedByUser": "USER01",
                    "DocumentDate": "2025-08-01T00:00:00",
                    "to_PurchaseOrderItem": {
                        "results": [
                            {
                                "PurchasingDocument": "4500000010",
                                "PurchasingDocumentItem": "00010",
                                "Material": "MAT-001",
                                "Plant": "1000",
                                "Quantity": "10",
                                "NetPriceAmount": "150.00",
                                "Currency": "USD",
                            },
                            {
                                "PurchasingDocument": "4500000010",
                                "PurchasingDocumentItem": "00020",
                                "Material": "MAT-002",
                                "Plant": "1000",
                                "Quantity": "5",
                                "NetPriceAmount": "75.00",
                                "Currency": "USD",
                            },
                        ]
                    },
                },
                {
                    "PurchasingDocument": "4500000011",
                    "CompanyCode": "2000",
                    "PurchasingDocumentType": "NB",
                    "CreatedByUser": "USER02",
                    "DocumentDate": "2025-08-10T00:00:00",
                    "to_PurchaseOrderItem": {
                        "results": [
                            {
                                "PurchasingDocument": "4500000011",
                                "PurchasingDocumentItem": "00010",
                                "Material": "MAT-003",
                                "Plant": "2000",
                                "Quantity": "20",
                                "NetPriceAmount": "300.00",
                                "Currency": "EUR",
                            }
                        ]
                    },
                },
            ]
        }
    }


# ======================
# 3. GR List Endpoint (OData style)
# ======================
@app.get("/sap/opu/odata/sap/API_GOODSRECEIPT_SRV/A_MaterialDocument")
async def mock_goods_receipts():
    """
    Mock SAP Goods Receipt (GR) OData response with required fields and multiple items
    """
    return {
        "d": {
            "results": [
                {
                    "MaterialDocument": "5000000010",
                    "MaterialDocumentYear": "2025",
                    "TransactionEventType": "WE",
                    "DocumentType": "WA",
                    "PostingDate": "2025-08-15T00:00:00",
                    "DocumentDate": "2025-08-15T00:00:00",
                    "EntryDate": "2025-08-15",
                    "EntryTime": "10:15:30",
                    "CreatedByUser": "USER01",
                    "UserName": "USER01",
                    "to_MaterialDocumentItem": {
                        "results": [
                            {
                                "MaterialDocument": "5000000010",
                                "MaterialDocumentYear": "2025",
                                "MaterialDocumentItem": "0001",
                                "PurchasingDocument": "4500000010",
                                "PurchasingDocumentItem": "00010",
                                "Material": "MAT-001",
                                "Plant": "1000",
                                "Client": "100",
                                "MovementType": "101",
                                "QuantityInUnitOfEntry": "10",
                                "UnitOfEntry": "PC",
                                "Quantity": "10",
                                "BaseUnit": "PC",
                                "DebitCreditIndicator": "S",
                                "Batch": "BATCH-001",
                            },
                            {
                                "MaterialDocument": "5000000010",
                                "MaterialDocumentYear": "2025",
                                "MaterialDocumentItem": "0002",
                                "PurchasingDocument": "4500000010",
                                "PurchasingDocumentItem": "00020",
                                "Material": "MAT-002",
                                "Plant": "1000",
                                "Client": "100",
                                "MovementType": "101",
                                "QuantityInUnitOfEntry": "5",
                                "UnitOfEntry": "PC",
                                "Quantity": "5",
                                "BaseUnit": "PC",
                                "DebitCreditIndicator": "S",
                                "Batch": "BATCH-002",
                            },
                        ]
                    },
                },
                {
                    "MaterialDocument": "5000000011",
                    "MaterialDocumentYear": "2025",
                    "TransactionEventType": "WE",
                    "DocumentType": "WA",
                    "PostingDate": "2025-08-18T00:00:00",
                    "DocumentDate": "2025-08-18T00:00:00",
                    "EntryDate": "2025-08-18",
                    "EntryTime": "14:45:10",
                    "CreatedByUser": "USER02",
                    "UserName": "USER02",
                    "to_MaterialDocumentItem": {
                        "results": [
                            {
                                "MaterialDocument": "5000000011",
                                "MaterialDocumentYear": "2025",
                                "MaterialDocumentItem": "0001",
                                "PurchasingDocument": "4500000011",
                                "PurchasingDocumentItem": "00010",
                                "Material": "MAT-003",
                                "Plant": "2000",
                                "Client": "200",
                                "MovementType": "101",
                                "QuantityInUnitOfEntry": "20",
                                "UnitOfEntry": "PC",
                                "Quantity": "20",
                                "BaseUnit": "PC",
                                "DebitCreditIndicator": "S",
                                "Batch": "BATCH-003",
                            },
                            {
                                "MaterialDocument": "5000000011",
                                "MaterialDocumentYear": "2025",
                                "MaterialDocumentItem": "0002",
                                "PurchasingDocument": "4500000011",
                                "PurchasingDocumentItem": "00020",
                                "Material": "MAT-004",
                                "Plant": "2000",
                                "Client": "200",
                                "MovementType": "101",
                                "QuantityInUnitOfEntry": "15",
                                "UnitOfEntry": "PC",
                                "Quantity": "15",
                                "BaseUnit": "PC",
                                "DebitCreditIndicator": "S",
                                "Batch": "BATCH-004",
                            },
                        ]
                    },
                },
            ]
        }
    }


# ======================
# 4. Vendor List Endpoint (OData style)
# ======================
@app.get("/sap/opu/odata/sap/API_VENDOR_SRV/A_Vendor")
async def mock_vendors():
    """
    Mock SAP Vendor (DIM_VENDOR) OData response
    """
    return {
        "d": {
            "results": [
                {
                    "VendorCode": "V1000",
                    "VendorShortName": "ABC Co.",
                    "VendorFullName": "ABC Company Limited",
                    "VendorAddress": "123 Nguyen Trai, District 3, Ho Chi Minh City",
                    "VendorTaxCode": "0101234567",
                    "CreatedDate": "2025-01-15T00:00:00",
                },
                {
                    "VendorCode": "V2000",
                    "VendorShortName": "XYZ Ltd.",
                    "VendorFullName": "XYZ Manufacturing and Trading Joint Stock Company",
                    "VendorAddress": "456 Le Loi, District 1, Ho Chi Minh City",
                    "VendorTaxCode": "0207654321",
                    "CreatedDate": "2025-02-10T00:00:00",
                },
                {
                    "VendorCode": "V3000",
                    "VendorShortName": "DEF Corp.",
                    "VendorFullName": "DEF Corporation Vietnam",
                    "VendorAddress": "789 Tran Hung Dao, District 5, Ho Chi Minh City",
                    "VendorTaxCode": "0309988776",
                    "CreatedDate": "2025-03-05T00:00:00",
                },
            ]
        }
    }
