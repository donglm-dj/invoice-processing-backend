from typing import List, Optional
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
import os

from core.database import get_db
from core.repositories import EmailMetadataRepository, InvoiceRepository
from api.models import EmailMetadata, Invoice

router = APIRouter()

# Shared storage path
SHARED_STORAGE_DIR = Path(__file__).resolve().parent.parent.parent / "shared_storage"

@router.get("/emails", response_model=List[EmailMetadata])
def list_emails(
    skip: int = 0,
    limit: int = 100,
    sender: Optional[str] = None,
    subject: Optional[str] = None,
    db: Session = Depends(get_db)
):
    repo = EmailMetadataRepository(db)
    emails = repo.get_all(
        skip=skip,
        limit=limit,
        sender=sender,
        subject=subject,
    )
    return emails

@router.get("/emails/{email_id}", response_model=EmailMetadata)
def get_email_by_id(email_id: str, db: Session = Depends(get_db)):
    repo = EmailMetadataRepository(db)
    email = repo.get_by_id(email_id)
    if email is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email not found")
    return email

@router.get("/invoices", response_model=List[Invoice])
def list_invoices(
    skip: int = 0,
    limit: int = 100,
    vendor_name: Optional[str] = None,
    invoice_number: Optional[str] = None,
    currency_code: Optional[str] = None,
    db: Session = Depends(get_db)
):
    repo = InvoiceRepository(db)
    invoices = repo.get_all(
        skip=skip,
        limit=limit,
        vendor_name=vendor_name,
        invoice_number=invoice_number,
        currency_code=currency_code
    )
    return invoices

@router.get("/invoices/{invoice_number}", response_model=Invoice)
def get_invoice_by_number(invoice_number: str, db: Session = Depends(get_db)):
    repo = InvoiceRepository(db)
    invoice = repo.get_by_invoice_number(invoice_number)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return invoice

@router.get("/invoices/{invoice_number}/attachment-info")
def get_invoice_attachment_info(invoice_number: str, db: Session = Depends(get_db)):
    """
    Get attachment file information for an invoice.
    Returns the file path, file name, and whether the file exists.
    """
    # Get invoice to find email_id
    invoice_repo = InvoiceRepository(db)
    invoice = invoice_repo.get_by_invoice_number(invoice_number)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    
    # Check if invoice has email_id
    if not invoice.email_id:
        return {
            "invoice_number": invoice_number,
            "invoice_id": str(invoice.invoice_id),
            "email_id": None,
            "has_attachment": False,
            "attachment_path": None,
            "file_name": None,
            "file_exists": False
        }
    
    # Get email metadata to find attachments_link
    email_repo = EmailMetadataRepository(db)
    email = email_repo.get_by_id(invoice.email_id)
    if email is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email metadata not found")
    
    # Check if attachments_link exists
    if not email.attachments_link:
        return {
            "invoice_number": invoice_number,
            "invoice_id": str(invoice.invoice_id),
            "email_id": email.email_id,
            "has_attachment": False,
            "attachment_path": None,
            "file_name": None,
            "file_exists": False
        }
    
    # Construct full file path
    attachment_path = Path(email.attachments_link)
    
    # If path is relative, make it absolute using SHARED_STORAGE_DIR
    if not attachment_path.is_absolute():
        attachment_path = SHARED_STORAGE_DIR / email.attachments_link
    
    file_exists = attachment_path.exists()
    file_name = attachment_path.name if attachment_path else None
    
    return {
        "invoice_number": invoice_number,
        "invoice_id": str(invoice.invoice_id),
        "email_id": email.email_id,
        "has_attachment": True,
        "attachment_path": str(attachment_path),
        "file_name": file_name,
        "file_exists": file_exists,
        "file_size": attachment_path.stat().st_size if file_exists else None
    }

@router.get("/invoices/{invoice_number}/attachment/download")
def download_invoice_attachment(invoice_number: str, db: Session = Depends(get_db)):
    """
    Download the attachment file for an invoice.
    Returns the XML file as a downloadable response.
    """
    # Get invoice to find email_id
    invoice_repo = InvoiceRepository(db)
    invoice = invoice_repo.get_by_invoice_number(invoice_number)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    
    # Check if invoice has email_id
    if not invoice.email_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="Invoice has no associated email"
        )
    
    # Get email metadata to find attachments_link
    email_repo = EmailMetadataRepository(db)
    email = email_repo.get_by_id(invoice.email_id)
    if email is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email metadata not found")
    
    # Check if attachments_link exists
    if not email.attachments_link:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="No attachment found for this invoice"
        )
    
    # Construct full file path
    attachment_path = Path(email.attachments_link)
    
    # If path is relative, make it absolute using SHARED_STORAGE_DIR
    if not attachment_path.is_absolute():
        attachment_path = SHARED_STORAGE_DIR / email.attachments_link
    
    # Check if file exists
    if not attachment_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Attachment file not found at path: {attachment_path}"
        )
    
    # Return file as download
    return FileResponse(
        path=str(attachment_path),
        filename=attachment_path.name,
        media_type="application/xml"
    )


