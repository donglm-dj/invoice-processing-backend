from typing import List, Optional
from uuid import UUID
from sqlalchemy.orm import Session
from core.db_models import EmailMetadataDB, InvoiceDB, InvoiceItemDB
from api.models import EmailMetadata, InvoiceBase, InvoiceItemBase

class EmailMetadataRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, email_id: UUID) -> Optional[EmailMetadataDB]:
        return self.db.query(EmailMetadataDB).filter(EmailMetadataDB.email_id == email_id).first()

    def get_all(
        self,
        skip: int = 0,
        limit: int = 100,
        sender: Optional[str] = None,
        subject: Optional[str] = None,
    ) -> List[EmailMetadataDB]:
        query = self.db.query(EmailMetadataDB)
        if sender:
            query = query.filter(EmailMetadataDB.sender.ilike(f"%{sender}%"))
        if subject:
            query = query.filter(EmailMetadataDB.subject.ilike(f"%{subject}%"))
        return query.offset(skip).limit(limit).all()

    def create(self, email_data: EmailMetadata) -> EmailMetadataDB:
        db_email = EmailMetadataDB(**email_data.model_dump())
        self.db.add(db_email)
        self.db.commit()
        self.db.refresh(db_email)
        return db_email

    def update(self, email_id: UUID, email_data: EmailMetadata) -> Optional[EmailMetadataDB]:
        db_email = self.get_by_id(email_id)
        if db_email:
            for key, value in email_data.model_dump(exclude_unset=True).items():
                setattr(db_email, key, value)
            self.db.commit()
            self.db.refresh(db_email)
        return db_email

    def delete(self, email_id: UUID) -> bool:
        db_email = self.get_by_id(email_id)
        if db_email:
            self.db.delete(db_email)
            self.db.commit()
            return True
        return False

class InvoiceRepository:
    def __init__(self, db: Session):
        self.db = db
        
    def get_by_invoice_number(self, invoice_number: str) -> Optional[InvoiceDB]:
        """Get invoice by invoice_number field"""
        return self.db.query(InvoiceDB).filter(InvoiceDB.invoice_number == invoice_number).first()

    def get_all(
        self,
        skip: int = 0,
        limit: int = 100,
        vendor_name: Optional[str] = None,
        invoice_number: Optional[str] = None,
        currency_code: Optional[str] = None
    ) -> List[InvoiceDB]:
        query = self.db.query(InvoiceDB)
        if vendor_name:
            query = query.filter(InvoiceDB.vendor_name.ilike(f"%{vendor_name}%"))
        if invoice_number:
            query = query.filter(InvoiceDB.invoice_number == invoice_number)
        if currency_code:
            query = query.filter(InvoiceDB.currency_code == currency_code)
        return query.offset(skip).limit(limit).all()

    def create(self, invoice_data: InvoiceBase, items_data: List[InvoiceItemBase]) -> InvoiceDB:
        db_invoice = InvoiceDB(**invoice_data.model_dump(exclude={"items"}))
        self.db.add(db_invoice)
        self.db.flush() # Flush to get invoice_id for items

        for item_data in items_data:
            db_item = InvoiceItemDB(**item_data.model_dump(), invoice_id=db_invoice.invoice_id)
            self.db.add(db_item)
        
        self.db.commit()
        self.db.refresh(db_invoice)
        return db_invoice

    def update(self, invoice_id: UUID, invoice_data: InvoiceBase, items_data: Optional[List[InvoiceItemBase]] = None) -> Optional[InvoiceDB]:
        db_invoice = self.get_by_id(invoice_id)
        if db_invoice:
            for key, value in invoice_data.model_dump(exclude_unset=True, exclude={"items"}).items():
                setattr(db_invoice, key, value)
            
            if items_data is not None:
                # Simple update: delete existing items and recreate
                self.db.query(InvoiceItemDB).filter(InvoiceItemDB.invoice_id == invoice_id).delete()
                for item_data in items_data:
                    db_item = InvoiceItemDB(**item_data.model_dump(), invoice_id=invoice_id)
                    self.db.add(db_item)

            self.db.commit()
            self.db.refresh(db_invoice)
        return db_invoice

    def delete(self, invoice_id: UUID) -> bool:
        db_invoice = self.get_by_id(invoice_id)
        if db_invoice:
            self.db.delete(db_invoice)
            self.db.commit()
            return True
        return False
