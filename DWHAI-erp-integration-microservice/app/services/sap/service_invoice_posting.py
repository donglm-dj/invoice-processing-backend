# app/services/sap/service_invoice_posting.py

from decimal import Decimal
from typing import Any, Dict, List, Tuple, Union
from uuid import UUID

from app.core.logger import get_logger
from app.schemas.sap.schema_sap_invoice_posting import (
    SchemaSAPInvoicePostingRequest,
    SchemaSAPInvoicePostingResponse,
)
from app.services.sap.service_base import BaseSAPService


class InvoicePostingService(BaseSAPService):
    """Service for posting invoices to SAP using MIRO BAPI"""

    def __init__(self):
        super().__init__()
        self.bapi_endpoint = "/sap/bc/rest/ZREST_API/InvoiceDocument"
        self.logger = get_logger(self.__class__.__name__)

    async def post_invoice_to_sap(
        self, invoice_data: SchemaSAPInvoicePostingRequest, sap_client: str = "120"
    ) -> list[SchemaSAPInvoicePostingResponse]:
        """
        Post invoice to SAP using MIRO BAPI


        Args:
            invoice_data: Invoice data formatted for SAP posting
            sap_client: SAP client number

        Returns:
            SchemaSAPInvoicePostingResponse with posting result
        """
        try:
            self.logger.info(f"Posting invoice to SAP: {invoice_data.ref_doc_no}")

            # Prepare BAPI payload
            bapi_payload = self._build_bapi_payload(invoice_data)

            # Call SAP BAPI
            response_data = await self._call_sap_bapi(self.bapi_endpoint, bapi_payload)

            # Parse response
            responses: list[SchemaSAPInvoicePostingResponse] = (
                self._parse_bapi_response(response_data)
            )

            return responses

        except Exception as e:
            self.logger.error(
                f"Error posting invoice {invoice_data.ref_doc_no}: {str(e)}"
            )
            return [
                SchemaSAPInvoicePostingResponse(
                    invoice_id=invoice_data.invoice_id,
                    posting_status="failed",
                    sap_response_message=str(e),
                )
            ]

    def _build_bapi_payload(
        self, invoice_data: SchemaSAPInvoicePostingRequest
    ) -> Dict[str, Any]:
        """Build payload giống Postman cho MIRO posting"""

        # Header fields (flat, lowercase keys, date format yyyy-MM-dd)
        payload: Dict[str, Any] = {
            "invoice_id": str(invoice_data.invoice_id),
            "comp_code": invoice_data.comp_code,
            "diff_inv": invoice_data.diff_inv,
            "ref_doc_no": invoice_data.ref_doc_no,
            "gross_amount": str(invoice_data.gross_amount),
            "tax_amount": str(invoice_data.tax_amount),
            "currency": invoice_data.currency,
            "doc_date": invoice_data.doc_date.strftime("%Y-%m-%d"),
            "pstng_date": invoice_data.pstng_date.strftime("%Y-%m-%d"),
            "bline_date": invoice_data.bline_date.strftime("%Y-%m-%d")
            if invoice_data.bline_date
            else "",
            "header_txt": invoice_data.header_txt or "",
            "invoice_ind": invoice_data.invoice_ind or "X",
            "de_cre_ind": invoice_data.de_cre_ind or "",
        }

        # Item list (Postman format)
        items = []
        for idx, item in enumerate(invoice_data.items, 1):
            items.append(
                {
                    "po_number": item.po_number,
                    "po_item": item.po_item,
                    "tax_code": item.tax_code,
                    "item_amount": str(item.item_amount),
                    "quantity": str(item.quantity),
                    "po_unit": item.po_unit,
                    "ref_doc": item.ref_doc or "",
                    "ref_doc_it": item.ref_doc_it or "",
                }
            )

        payload["ITEM"] = items

        return payload

    async def _call_sap_bapi(
        self, endpoint: str, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Call SAP BAPI endpoint"""

        try:
            response = await self.sap_client.post(endpoint, data=payload)

            if "error" in response:
                raise Exception(f"SAP API error: {response['error']}")

            return response

        except Exception as e:
            self.logger.error(f"BAPI call failed: {str(e)}")
            raise

    def _parse_bapi_response(
        self, response_data: Union[Dict[str, Any], List[Dict[str, Any]]]
    ) -> List[SchemaSAPInvoicePostingResponse]:
        results: List[SchemaSAPInvoicePostingResponse] = []

        if isinstance(response_data, dict):
            msgs = response_data.get("RETURN", [])
        elif isinstance(response_data, list):
            msgs = response_data
        else:
            msgs = []

        for msg in msgs:
            # normalise keys
            msg_type = (msg.get("TYPE") or msg.get("MESSAGE_TYPE") or "").upper()
            item = SchemaSAPInvoicePostingResponse(
                invoice_id=UUID(msg.get("INVOICE_ID")) or UUID(int=0),
                posting_status="failed"
                if msg_type == "E"
                else (
                    "posted"
                    if msg_type == "S"
                    else ("warning" if msg_type == "W" else "unknown")
                ),
                sap_document_number=msg.get("ID_NUMBER") or None,
                sap_message_type=msg.get("MESSAGE_TYPE") or None,
                sap_response_message=msg.get("MESSAGE") or "",
                sap_error_code=msg.get("ID") or None,
                sap_error_number=msg.get("NUMBER") or None,
            )
            # try parse invoice_id if present
            raw_invoice = msg.get("INVOICE_ID") or msg.get("invoice_id")
            if raw_invoice:
                try:
                    item.invoice_id = UUID(raw_invoice)
                except Exception:
                    # keep None
                    pass
            results.append(item)

        return results

    async def post_multiple_invoices(
        self,
        invoice_list: List[SchemaSAPInvoicePostingRequest],
        sap_client: str = "120",
        batch_size: int = 10,
    ) -> List[SchemaSAPInvoicePostingResponse]:
        """
        Post multiple invoices to SAP in batches

        Args:
            invoice_list: List of invoices to post
            sap_client: SAP client number
            batch_size: Number of invoices to process concurrently

        Returns:
            List of posting responses
        """
        results = []

        # Process in batches to avoid overwhelming SAP
        for i in range(0, len(invoice_list), batch_size):
            batch = invoice_list[i : i + batch_size]

            self.logger.info(
                f"Processing invoice batch {i // batch_size + 1}: {len(batch)} invoices"
            )

            # Process batch concurrently
            import asyncio

            batch_tasks = [
                self.post_invoice_to_sap(invoice, sap_client) for invoice in batch
            ]

            batch_results = await asyncio.gather(*batch_tasks, return_exceptions=True)

            # Handle results and exceptions
            for j, result in enumerate(batch_results):
                if isinstance(result, BaseException):
                    self.logger.error(
                        f"Batch processing error for invoice {j}: {str(result)}"
                    )
                    error_response = SchemaSAPInvoicePostingResponse(
                        invoice_id=batch[j].invoice_id,
                        posting_status="failed",
                        sap_response_message=str(result),
                        sap_error_code="BATCH_ERROR",
                    )
                    results.append(error_response)
                else:
                    results.append(result)

            # Brief pause between batches to avoid SAP rate limits
            if i + batch_size < len(invoice_list):
                await asyncio.sleep(1)

        return results

    def validate_invoice_data(
        self, invoice_data: SchemaSAPInvoicePostingRequest
    ) -> Tuple[bool, List[str]]:
        """
        Validate invoice data before posting

        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        errors = []

        # Required header fields
        if not invoice_data.comp_code:
            errors.append("Company code is required")
        if not invoice_data.ref_doc_no:
            errors.append("Reference document number is required")
        if not invoice_data.currency:
            errors.append("Currency is required")
        if invoice_data.gross_amount <= 0:
            errors.append("Gross amount must be greater than 0")

        # Items validation
        if not invoice_data.items:
            errors.append("At least one invoice item is required")
        else:
            total_item_amount = Decimal("0")
            for idx, item in enumerate(invoice_data.items):
                if not item.po_number:
                    errors.append(f"Item {idx + 1}: PO number is required")
                if not item.po_item:
                    errors.append(f"Item {idx + 1}: PO item is required")
                if item.item_amount <= 0:
                    errors.append(f"Item {idx + 1}: Item amount must be greater than 0")
                if item.quantity <= 0:
                    errors.append(f"Item {idx + 1}: Quantity must be greater than 0")

                total_item_amount += item.item_amount

            # Check if total item amounts match gross amount (with tolerance)
            tolerance = Decimal("0.01")
            if abs(total_item_amount - invoice_data.gross_amount) > tolerance:
                errors.append(
                    f"Total item amounts ({total_item_amount}) do not match gross amount ({invoice_data.gross_amount})"
                )

        return len(errors) == 0, errors

    async def check_sap_connection(self, sap_client: str = "120") -> bool:
        """Test SAP connection for posting"""
        try:
            # Use a simple BAPI call to test connection
            test_endpoint = "/sap/bc/rest/rfc/RFC_READ_TABLE"

            # Simple test payload
            payload = {
                "QUERY_TABLE": "T001",  # Company codes table
                "DELIMITER": "|",
                "ROWCOUNT": 1,
            }

            response = await self.sap_client.post(test_endpoint, data=payload)

            if "error" in response:
                raise Exception(f"SAP API error: {response['error']}")

            return True

        except Exception as e:
            self.logger.error(f"SAP connection test failed: {str(e)}")
            return False
