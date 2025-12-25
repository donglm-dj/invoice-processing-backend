#!/usr/bin/env python3

"""
Excel-Based Data Seeding Script for Invoice Matching Engine
Reads data from Excel file with multiple sheets to create test data.

Expected Excel Structure:
- companies: Company master data
- branches: Branch data
- departments: Department data
- materials: Material master data
- vendors: Vendor master data
- po_headers: Purchase order headers
- po_items: Purchase order items
- gr_headers: Goods receipt headers
- gr_items: Goods receipt items
- invoice_headers: Invoice headers
- invoice_items: Invoice items
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd  # type: ignore
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.database.models.base import Base
from app.database.models.main.dim_branch import ModelBranch
from app.database.models.main.dim_company import ModelCompany
from app.database.models.main.dim_department import ModelDepartment
from app.database.models.main.dim_material import ModelMaterial
from app.database.models.main.dim_vendor import ModelVendor
from app.database.models.main.fact_goods_receipt import (
    ModelGoodsReceiptHeader,
    ModelGoodsReceiptItem,
)
from app.database.models.main.fact_invoice import ModelInvoiceHeader, ModelInvoiceItem
from app.database.models.main.fact_purchase_order import (
    ModelPurchaseOrderHeader,
    ModelPurchaseOrderItem,
)


@dataclass
class ExcelConfig:
    """Configuration for Excel file structure"""

    file_path: str
    sheet_mapping: Dict[str, str]

    @classmethod
    def default(cls, file_path: str) -> "ExcelConfig":
        """Default sheet mapping configuration"""
        return cls(
            file_path=file_path,
            sheet_mapping={
                "companies": "Companies",
                "branches": "Branches",
                "departments": "Departments",
                "materials": "Materials",
                "vendors": "Vendors",
                "po_headers": "PO_Headers",
                "po_items": "PO_Items",
                "gr_headers": "GR_Headers",
                "gr_items": "GR_Items",
                "invoice_headers": "Invoice_Headers",
                "invoice_items": "Invoice_Items",
            },
        )


class ExcelDataReader:
    """Utility class for reading and validating Excel data"""

    def __init__(self, config: ExcelConfig):
        self.config = config
        self.data_cache: Dict[str, pd.DataFrame] = {}

    def read_sheet(self, sheet_key: str) -> pd.DataFrame:
        """Read a specific sheet with caching and validation"""
        if sheet_key in self.data_cache:
            return self.data_cache[sheet_key]

        sheet_name = self.config.sheet_mapping.get(sheet_key)
        if not sheet_name:
            raise ValueError(f"Unknown sheet key: {sheet_key}")

        try:
            df = pd.read_excel(self.config.file_path, sheet_name=sheet_name)
            # Clean column names
            df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")

            # Cache the data
            self.data_cache[sheet_key] = df
            print(f"✓ Loaded {len(df)} rows from sheet '{sheet_name}'")
            return df

        except Exception as e:
            print(f"❌ Error reading sheet '{sheet_name}': {str(e)}")
            raise

    def validate_required_columns(
        self, sheet_key: str, required_cols: List[str]
    ) -> bool:
        """Validate that required columns exist in the sheet"""
        df = self.read_sheet(sheet_key)
        missing_cols = set(required_cols) - set(df.columns)

        if missing_cols:
            print(f"❌ Missing columns in {sheet_key}: {missing_cols}")
            return False
        return True

    def get_sheet_info(self) -> Dict[str, Dict[str, Any]]:
        """Get information about all sheets"""
        info = {}
        for sheet_key in self.config.sheet_mapping.keys():
            try:
                df = self.read_sheet(sheet_key)
                info[sheet_key] = {
                    "rows": len(df),
                    "columns": list(df.columns),
                    "has_data": len(df) > 0,
                }
            except Exception as e:
                info[sheet_key] = {"error": str(e)}
        return info


class ExcelDataSeeder:
    """Main data seeding class that reads from Excel"""

    def __init__(self, database_url: str, excel_config: ExcelConfig):
        self.engine = create_engine(database_url)
        self.SessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=self.engine
        )
        self.session = self.SessionLocal()

        self.excel_reader = ExcelDataReader(excel_config)

        # Data containers for relationships
        self.companies: Dict[str, ModelCompany] = {}
        self.materials: Dict[str, ModelMaterial] = {}
        self.vendors: Dict[str, ModelVendor] = {}
        self.po_headers: Dict[str, ModelPurchaseOrderHeader] = {}
        self.gr_headers: Dict[str, ModelGoodsReceiptHeader] = {}

    def create_tables(self):
        """Create all tables"""
        print("Creating database tables...")
        Base.metadata.create_all(bind=self.engine)
        print("✓ Tables created successfully")

    def seed_all(self):
        """Master function to seed all data from Excel"""
        print("\n🌱 Starting Excel-based data seeding...")

        try:
            # self.create_tables()
            self._validate_excel_structure()

            # Seed in dependency order
            self.seed_dimensions()
            self.seed_transactional_data()

            self.session.commit()
            print("\n🎉 Excel data seeding completed successfully!")

        except Exception as e:
            print(f"\n❌ Error during seeding: {str(e)}")
            self.session.rollback()
            raise
        finally:
            self.session.close()

    def _validate_excel_structure(self):
        """Validate Excel file structure and required columns"""
        print("📋 Validating Excel file structure...")

        required_columns = {
            "companies": ["company_code", "company_short_name", "company_full_name"],
            "materials": [
                "material_code",
                "material_short_name",
                "material_long_name",
                "base_unit",
            ],
            "vendors": ["vendor_code", "vendor_short_name", "vendor_full_name"],
            "po_headers": ["po_number", "company_code", "vendor_code"],
            "po_items": [
                "po_number",
                "item_number",
                "material_number",
                "order_quantity",
            ],
            "invoice_headers": ["invoice_number", "company_code", "vendor_name"],
            "invoice_items": [
                "invoice_number",
                "line_number",
                "product_name",
                "quantity",
            ],
        }

        all_valid = True
        for sheet_key, cols in required_columns.items():
            if not self.excel_reader.validate_required_columns(sheet_key, cols):
                all_valid = False

        if not all_valid:
            raise ValueError("Excel validation failed - please check required columns")

        print("✓ Excel structure validation passed")

    def seed_dimensions(self):
        """Seed all dimension tables from Excel"""
        print("\n📊 Seeding dimension tables from Excel...")

        self._seed_companies()
        self._seed_branches()
        self._seed_departments()
        self._seed_materials()
        self._seed_vendors()

        print("✓ Dimension tables seeded from Excel")

    def seed_transactional_data(self):
        """Seed transactional data from Excel"""
        print("\n📋 Seeding transactional data from Excel...")

        self._seed_purchase_orders()
        self._seed_goods_receipts()
        self._seed_invoices()

        print("✓ Transactional data seeded from Excel")

    def _seed_companies(self):
        """Create companies from Excel data"""
        print("  → Creating companies from Excel...")

        df = self.excel_reader.read_sheet("companies")

        for _, row in df.iterrows():
            company = ModelCompany(
                company_code=str(row["company_code"]),
                company_short_name=str(row["company_short_name"]),
                company_full_name=str(row["company_full_name"]),
                company_address=str(row.get("company_address", "")),
                company_tax_code=str(row.get("company_tax_code", "")),
                is_holding_company=bool(row.get("is_holding_company", False)),
                is_active=True,
                created_by="excel_seeder",
                updated_by="excel_seeder",
            )

            self.session.add(company)
            self.companies[company.company_code] = company

        self.session.flush()
        print(f"    Created {len(self.companies)} companies")

    def _seed_branches(self):
        """Create branches from Excel data"""
        try:
            print("  → Creating branches from Excel...")
            df = self.excel_reader.read_sheet("branches")

            branch_count = 0
            for _, row in df.iterrows():
                company_code = str(row["company_code"])
                if company_code not in self.companies:
                    print(f"    ⚠️  Skipping branch - Company {company_code} not found")
                    continue

                branch = ModelBranch(
                    company_id=self.companies[company_code].id,
                    branch_code=str(row["branch_code"]),
                    branch_short_name=str(row["branch_short_name"]),
                    branch_full_name=str(row["branch_full_name"]),
                    branch_address=str(row.get("branch_address", "")),
                    region=str(row.get("region", "")),
                    country_code=str(row.get("country_code", "VN")),
                    is_active=True,
                    created_by="excel_seeder",
                    updated_by="excel_seeder",
                )

                self.session.add(branch)
                branch_count += 1

            self.session.flush()
            print(f"    Created {branch_count} branches")

        except Exception as e:
            print(f"    ⚠️  No branches sheet found or error: {e}")

    def _seed_departments(self):
        """Create departments from Excel data"""
        try:
            print("  → Creating departments from Excel...")
            df = self.excel_reader.read_sheet("departments")

            dept_count = 0
            for _, row in df.iterrows():
                company_code = str(row["company_code"])
                if company_code not in self.companies:
                    print(
                        f"    ⚠️  Skipping department - Company {company_code} not found"
                    )
                    continue

                department = ModelDepartment(
                    company_id=self.companies[company_code].id,
                    department_code=str(row["department_code"]),
                    department_short_name=str(row["department_short_name"]),
                    department_full_name=str(row["department_full_name"]),
                    department_type=str(row.get("department_type", "OPERATIONS")),
                    cost_center=str(row.get("cost_center", "")),
                    is_active=True,
                    created_by="excel_seeder",
                    updated_by="excel_seeder",
                )

                self.session.add(department)
                dept_count += 1

            self.session.flush()
            print(f"    Created {dept_count} departments")

        except Exception as e:
            print(f"    ⚠️  No departments sheet found or error: {e}")

    def _seed_materials(self):
        """Create materials from Excel data"""
        print("  → Creating materials from Excel...")

        df = self.excel_reader.read_sheet("materials")

        for _, row in df.iterrows():
            effective_from = self._parse_date(
                row.get("effective_from"), default=date(2023, 1, 1)
            )
            effective_to = self._parse_date(row.get("effective_to"))
            created_date = self._parse_date(
                row.get("created_date"), default=date(2023, 1, 1)
            )

            material = ModelMaterial(
                material_code=str(row["material_code"]),
                material_short_name=str(row["material_short_name"]),
                material_long_name=str(row["material_long_name"]),
                material_type=str(row.get("material_type", "ZRAW")),
                material_group=str(row.get("material_group", "GENERAL")),
                base_unit=str(row["base_unit"]),
                created_date=created_date,
                updated_date=created_date,
                effective_from=effective_from,
                effective_to=effective_to,
                source_system=str(row.get("source_system", "SAP_ECC")),
                sync_timestamp=datetime.now(timezone.utc),
                is_active=True,
                created_by="excel_seeder",
                updated_by="excel_seeder",
            )

            self.session.add(material)
            self.materials[material.material_code] = material

        self.session.flush()
        print(f"    Created {len(self.materials)} materials")

    def _seed_vendors(self):
        """Create vendors from Excel data"""
        print("  → Creating vendors from Excel...")

        df = self.excel_reader.read_sheet("vendors")

        for _, row in df.iterrows():
            effective_from = self._parse_date(
                row.get("effective_from"), default=date(2023, 1, 1)
            )
            effective_to = self._parse_date(row.get("effective_to"))
            created_date = self._parse_date(
                row.get("created_date"), default=date(2023, 1, 1)
            )

            vendor = ModelVendor(
                vendor_code=str(row["vendor_code"]),
                vendor_short_name=str(row["vendor_short_name"]),
                vendor_full_name=str(row["vendor_full_name"]),
                vendor_address=str(row.get("vendor_address", "")),
                vendor_tax_code=str(row.get("vendor_tax_code", "")),
                created_date=created_date,
                effective_from=effective_from,
                effective_to=effective_to,
                source_system=str(row.get("source_system", "SAP_ECC")),
                sync_timestamp=datetime.now(timezone.utc),
                is_active=True,
                created_by="excel_seeder",
                updated_by="excel_seeder",
            )

            self.session.add(vendor)
            self.vendors[vendor.vendor_code] = vendor

        self.session.flush()
        print(f"    Created {len(self.vendors)} vendors")

    def _seed_purchase_orders(self):
        """Create purchase orders from Excel"""
        print("  → Creating purchase orders from Excel...")

        # Read headers
        df_headers = self.excel_reader.read_sheet("po_headers")
        df_items = self.excel_reader.read_sheet("po_items")

        # Group items by PO number
        items_by_po = df_items.groupby("po_number")

        for _, header_row in df_headers.iterrows():
            po_number = str(header_row["po_number"])

            # Create header
            po_header = ModelPurchaseOrderHeader(
                po_number=po_number,
                company_code=str(header_row.get("company_code", "VN01")),
                purchasing_org=str(header_row.get("purchasing_org", "1000")),
                purchasing_group=str(header_row.get("purchasing_group", "001")),
                document_type_category=str(
                    header_row.get("document_type_category", "F")
                ),
                document_type=str(header_row.get("document_type", "NB")),
                creation_date=self._parse_date(
                    header_row.get("creation_date"), default=date.today()
                ),
                document_date=self._parse_date(
                    header_row.get("document_date"), default=date.today()
                ),
                created_by_user=str(header_row.get("created_by_user", "BUYER001")),
                vendor_code=str(header_row["vendor_code"]),
                payment_terms=str(header_row.get("payment_terms", "Z030")),
                currency_code=str(header_row.get("currency_code", "VND")),
                your_reference=str(header_row.get("your_reference", "")),
                our_reference=str(header_row.get("our_reference", "")),
                issuing_plant=str(header_row.get("issuing_plant", "1000")),
                overall_status=str(header_row.get("overall_status", "02")),
                approval_status=str(header_row.get("approval_status", "02")),
                source_system=str(header_row.get("source_system", "SAP_ECC")),
                sync_timestamp=datetime.now(),
                is_active=True,
                created_by="excel_seeder",
                updated_by="excel_seeder",
                items=[],
            )

            total_net = Decimal("0")
            total_gross = Decimal("0")

            # Add items if they exist
            if po_number in items_by_po.groups:
                po_items_df = items_by_po.get_group(po_number)

                for _, item_row in po_items_df.iterrows():
                    net_value = Decimal(str(item_row.get("net_value", "0")))
                    gross_value = net_value * Decimal("1.1")  # Assume 10% VAT

                    po_item = ModelPurchaseOrderItem(
                        po_number=po_number,
                        item_number=str(item_row["item_number"]),
                        short_text=str(item_row.get("short_text", "")),
                        material_number=str(item_row["material_number"]),
                        plant=str(item_row.get("plant", "1000")),
                        storage_location=str(item_row.get("storage_location", "0001")),
                        material_group=str(item_row.get("material_group", "GENERAL")),
                        order_quantity=Decimal(str(item_row["order_quantity"])),
                        order_unit=str(item_row.get("order_unit", "PC")),
                        price_unit=str(item_row.get("price_unit", "PC")),
                        net_price=Decimal(str(item_row.get("net_price", "0"))),
                        price_per_unit=Decimal(
                            str(item_row.get("price_per_unit", "1"))
                        ),
                        net_value=net_value,
                        gross_value=gross_value,
                        tax_code=str(item_row.get("tax_code", "V1")),
                        overdelivery_tolerance=Decimal(
                            str(item_row.get("overdelivery_tolerance", "10.0"))
                        ),
                        underdelivery_tolerance=Decimal(
                            str(item_row.get("underdelivery_tolerance", "5.0"))
                        ),
                        goods_receipt_indicator=str(
                            item_row.get("goods_receipt_indicator", "X")
                        ),
                        invoice_receipt_indicator=str(
                            item_row.get("invoice_receipt_indicator", "X")
                        ),
                        gr_based_invoice_verification=str(
                            item_row.get("gr_based_invoice_verification", "X")
                        ),
                        delivery_status=str(item_row.get("delivery_status", "01")),
                        invoice_status=str(item_row.get("invoice_status", "01")),
                        source_system=str(item_row.get("source_system", "SAP_ECC")),
                        sync_timestamp=datetime.now(),
                        is_active=True,
                        created_by="excel_seeder",
                        updated_by="excel_seeder",
                    )

                    po_header.items.append(po_item)
                    total_net += net_value
                    total_gross += gross_value

            po_header.total_net_value = total_net
            po_header.total_gross_value = total_gross
            po_header.items_count = len(po_header.items)

            self.session.add(po_header)
            self.po_headers[po_number] = po_header

        self.session.flush()
        print(f"    Created {len(self.po_headers)} purchase orders")

    def _seed_goods_receipts(self):
        """Create goods receipts from Excel"""
        try:
            print("  → Creating goods receipts from Excel...")

            df_headers = self.excel_reader.read_sheet("gr_headers")
            df_items = self.excel_reader.read_sheet("gr_items")

            # Group items by GR number
            items_by_gr = df_items.groupby("material_document_number")

            for _, header_row in df_headers.iterrows():
                gr_number = str(header_row["material_document_number"])

                gr_header = ModelGoodsReceiptHeader(
                    material_document_number=gr_number,
                    fiscal_year=int(header_row.get("fiscal_year", 2024)),
                    document_date=self._parse_date(
                        header_row.get("document_date"), default=date.today()
                    ),
                    posting_date=self._parse_date(
                        header_row.get("posting_date"), default=date.today()
                    ),
                    entry_date=self._parse_date(
                        header_row.get("entry_date"), default=date.today()
                    ),
                    entry_time=self._parse_time(
                        header_row.get("entry_time"), default=time(9, 0, 0)
                    ),
                    document_type=str(header_row.get("document_type", "WE")),
                    reference=str(header_row.get("reference", "")),
                    header_text=str(header_row.get("header_text", "")),
                    created_by_user=str(
                        header_row.get("created_by_user", "WAREHOUSE01")
                    ),
                    overall_status=str(header_row.get("overall_status", "02")),
                    processing_status=str(header_row.get("processing_status", "02")),
                    source_system=str(header_row.get("source_system", "SAP_ECC")),
                    sync_timestamp=datetime.now(timezone.utc),
                    is_active=True,
                    created_by="excel_seeder",
                    updated_by="excel_seeder",
                    items=[],
                )

                total_qty = Decimal("0")
                total_amount = Decimal("0")

                # Add items if they exist
                if gr_number in items_by_gr.groups:
                    gr_items_df = items_by_gr.get_group(gr_number)

                    for _, item_row in gr_items_df.iterrows():
                        quantity = Decimal(str(item_row.get("quantity", "0")))
                        amount_local = Decimal(
                            str(item_row.get("amount_local_currency", "0"))
                        )

                        gr_item = ModelGoodsReceiptItem(
                            material_document_number=gr_number,
                            fiscal_year=int(header_row.get("fiscal_year", 2024)),
                            item_number=Decimal(str(item_row.get("item_number", "1"))),
                            movement_type=str(item_row.get("movement_type", "101")),
                            material_number=str(item_row.get("material_number", "")),
                            plant=str(item_row.get("plant", "1000")),
                            storage_location=str(
                                item_row.get("storage_location", "0001")
                            ),
                            vendor_code=str(item_row.get("vendor_code", "")),
                            purchase_order_number=str(
                                item_row.get("purchase_order_number", "")
                            ),
                            purchase_order_item=str(
                                item_row.get("purchase_order_item", "")
                            ),
                            quantity=quantity,
                            base_unit=str(item_row.get("base_unit", "PC")),
                            entry_quantity=quantity,
                            entry_unit=str(item_row.get("entry_unit", "PC")),
                            po_price_quantity=quantity,
                            po_price_unit=str(item_row.get("po_price_unit", "PC")),
                            currency=str(item_row.get("currency", "VND")),
                            amount_local_currency=amount_local,
                            item_status=str(item_row.get("item_status", "02")),
                            posting_status=str(item_row.get("posting_status", "02")),
                            source_system=str(item_row.get("source_system", "SAP_ECC")),
                            sync_timestamp=datetime.now(),
                            is_active=True,
                            created_by="excel_seeder",
                            updated_by="excel_seeder",
                        )

                        gr_header.items.append(gr_item)
                        total_qty += quantity
                        total_amount += amount_local

                gr_header.total_quantity = total_qty
                gr_header.total_amount = total_amount
                gr_header.items_count = len(gr_header.items)

                self.session.add(gr_header)
                self.gr_headers[gr_number] = gr_header

            self.session.flush()
            print(f"    Created {len(self.gr_headers)} goods receipts")

        except Exception as e:
            print(f"    ⚠️  No goods receipts or error: {e}")

    def _seed_invoices(self):
        """Create invoices from Excel"""
        print("  → Creating invoices from Excel...")

        df_headers = self.excel_reader.read_sheet("invoice_headers")
        df_items = self.excel_reader.read_sheet("invoice_items")

        # Group items by invoice number
        items_by_invoice = df_items.groupby("invoice_number")

        invoice_count = 0

        for _, header_row in df_headers.iterrows():
            invoice_number = str(header_row["invoice_number"])

            # Calculate totals from items first
            total_before_vat = Decimal("0")
            total_vat = Decimal("0")
            vat_summary = {}

            if invoice_number in items_by_invoice.groups:
                invoice_items_df = items_by_invoice.get_group(invoice_number)

                for _, item_row in invoice_items_df.iterrows():
                    amount = Decimal(str(item_row.get("amount_before_vat", "0")))
                    vat_rate = Decimal(str(item_row.get("vat_rate", "0")))
                    vat_amount = amount * vat_rate / 100

                    total_before_vat += amount
                    total_vat += vat_amount

                    # VAT summary
                    vat_key = f"{vat_rate}%"
                    if vat_key not in vat_summary:
                        vat_summary[vat_key] = {
                            "amount": Decimal("0"),
                            "vat": Decimal("0"),
                        }
                    vat_summary[vat_key]["amount"] += amount
                    vat_summary[vat_key]["vat"] += vat_amount

            # Create header
            invoice_header = ModelInvoiceHeader(
                invoice_id=uuid.uuid4(),
                company_code=str(header_row.get("company_code", "1000")),
                branch_code=str(header_row.get("branch_code", "HCM")),
                department_code=str(header_row.get("department_code", "PROC")),
                team_code=str(header_row.get("team_code", "PROC01")),
                invoice_type=str(header_row.get("invoice_type", "purchase")),
                vendor_tax_code=str(header_row.get("vendor_tax_code", "")),
                vendor_name=str(header_row["vendor_name"]),
                vendor_address=str(header_row.get("vendor_address", "")),
                buyer_tax_code=str(header_row.get("buyer_tax_code", "0123456789")),
                buyer_name=str(header_row.get("buyer_name", "ABC Vietnam")),
                buyer_address=str(header_row.get("buyer_address", "")),
                invoice_number=invoice_number,
                template_code=str(header_row.get("template_code", "TEMP01")),
                invoice_series=str(header_row.get("invoice_series", "AA")),
                issued_date=self._parse_date(
                    header_row.get("issued_date"), default=date.today()
                ),
                received_at=self._parse_datetime(
                    header_row.get("received_at"), default=datetime.now()
                ),
                currency_code=str(header_row.get("currency_code", "VND")),
                signature_valid=bool(header_row.get("signature_valid", True)),
                verified_by_gdt=bool(header_row.get("verified_by_gdt", True)),
                approval_status=str(header_row.get("approval_status", "pending")),
                matching_status=str(header_row.get("matching_status", "not_started")),
                posting_status=str(header_row.get("posting_status", "not_posted")),
                is_active=True,
                created_by="excel_seeder",
                updated_by="excel_seeder",
                total_amount_before_vat=total_before_vat,
                total_vat_amount=total_vat,
                total_amount_after_vat=total_before_vat + total_vat,
                vat_rate_summary=self._convert_vat_summary_to_str(vat_summary),
            )

            self.session.add(invoice_header)
            self.session.flush()

            # Add items
            if invoice_number in items_by_invoice.groups:
                invoice_items_df = items_by_invoice.get_group(invoice_number)

                for _, item_row in invoice_items_df.iterrows():
                    amount_before_vat = Decimal(
                        str(item_row.get("amount_before_vat", "0"))
                    )
                    vat_rate = Decimal(str(item_row.get("vat_rate", "0")))
                    vat_amount = amount_before_vat * vat_rate / 100

                    invoice_item = ModelInvoiceItem(
                        invoice_item_id=uuid.uuid4(),
                        invoice_id=invoice_header.invoice_id,
                        line_number=int(item_row.get("line_number", 1)),
                        product_code=str(item_row.get("product_code", "")),
                        product_name=str(item_row["product_name"]),
                        unit_name=str(item_row.get("unit_name", "PC")),
                        quantity=Decimal(str(item_row["quantity"])),
                        unit_price=Decimal(str(item_row.get("unit_price", "0"))),
                        amount_before_vat=amount_before_vat,
                        vat_rate=vat_rate,
                        vat_amount=vat_amount,
                        amount_after_vat=amount_before_vat + vat_amount,
                        promotion_flag=bool(item_row.get("promotion_flag", False)),
                        line_type=str(item_row.get("line_type", "goods")),
                        matching_status=str(
                            item_row.get("matching_status", "not_started")
                        ),
                        matching_count=int(item_row.get("matching_count", 0)),
                        tolerance_status=str(
                            item_row.get("tolerance_status", "within_tolerance")
                        ),
                        is_active=True,
                        created_by="excel_seeder",
                        updated_by="excel_seeder",
                    )

                    self.session.add(invoice_item)

            invoice_count += 1

        self.session.flush()
        print(f"    Created {invoice_count} invoices")

    def _parse_date(
        self, date_value: Any, default: Optional[date] = None
    ) -> Optional[date]:
        """Parse date from Excel with fallback to default"""
        if pd.isna(date_value) or date_value is None:
            return default

        if isinstance(date_value, str):
            try:
                return datetime.strptime(date_value, "%Y-%m-%d").date()
            except ValueError:
                try:
                    return datetime.strptime(date_value, "%d/%m/%Y").date()
                except ValueError:
                    return default
        elif hasattr(date_value, "date"):
            return date_value.date()
        elif isinstance(date_value, date):
            return date_value
        else:
            return default

    def _parse_datetime(
        self, datetime_value: Any, default: Optional[datetime] = None
    ) -> Optional[datetime]:
        """Parse datetime from Excel with fallback to default"""
        if pd.isna(datetime_value) or datetime_value is None:
            return default

        if isinstance(datetime_value, str):
            try:
                return datetime.strptime(datetime_value, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                try:
                    return datetime.strptime(datetime_value, "%d/%m/%Y %H:%M")
                except ValueError:
                    return default
        elif isinstance(datetime_value, datetime):
            return datetime_value
        else:
            return default

    def _parse_time(
        self, time_value: Any, default: Optional[time] = None
    ) -> Optional[time]:
        """Parse time from Excel with fallback to default"""
        if pd.isna(time_value) or time_value is None:
            return default

        if isinstance(time_value, str):
            try:
                return datetime.strptime(time_value, "%H:%M:%S").time()
            except ValueError:
                try:
                    return datetime.strptime(time_value, "%H:%M").time()
                except ValueError:
                    return default
        elif isinstance(time_value, time):
            return time_value
        else:
            return default

    def _convert_vat_summary_to_str(
        self, vat_summary: Dict[str, Dict[str, Decimal]]
    ) -> Dict[str, Dict[str, str]]:
        """Convert VAT summary with Decimal values to string values for JSON storage"""
        result = {}
        for rate, values in vat_summary.items():
            result[rate] = {"amount": str(values["amount"]), "vat": str(values["vat"])}
        return result

    def print_excel_info(self):
        """Print information about Excel file structure"""
        print("\n" + "=" * 60)
        print("EXCEL FILE ANALYSIS")
        print("=" * 60)

        sheet_info = self.excel_reader.get_sheet_info()

        for sheet_key, info in sheet_info.items():
            if "error" in info:
                print(f"\n❌ {sheet_key.upper()}: {info['error']}")
            else:
                print(f"\n✅ {sheet_key.upper()}:")
                print(f"   Rows: {info['rows']}")
                print(f"   Columns: {', '.join(info['columns'][:10])}")
                if len(info["columns"]) > 10:
                    print(f"   ... and {len(info['columns']) - 10} more columns")

    def print_summary(self):
        """Print summary of seeded data"""
        print("\n" + "=" * 60)
        print("EXCEL DATA SEEDING SUMMARY")
        print("=" * 60)

        print("📊 Dimension Data:")
        companies = (
            self.session.query(ModelCompany)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        branches = (
            self.session.query(ModelBranch).filter_by(created_by="excel_seeder").count()
        )
        departments = (
            self.session.query(ModelDepartment)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        materials = (
            self.session.query(ModelMaterial)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        vendors = (
            self.session.query(ModelVendor).filter_by(created_by="excel_seeder").count()
        )

        print(f"   Companies: {companies}")
        print(f"   Branches: {branches}")
        print(f"   Departments: {departments}")
        print(f"   Materials: {materials}")
        print(f"   Vendors: {vendors}")

        print("\n📈 Transactional Data:")
        pos = (
            self.session.query(ModelPurchaseOrderHeader)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        grs = (
            self.session.query(ModelGoodsReceiptHeader)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        invoices = (
            self.session.query(ModelInvoiceHeader)
            .filter_by(created_by="excel_seeder")
            .count()
        )

        print(f"   Purchase Orders: {pos}")
        print(f"   Goods Receipts: {grs}")
        print(f"   Invoices: {invoices}")

        print("\n" + "=" * 60)


def create_sample_excel_template(file_path: str):
    """Create a sample Excel template with the expected structure"""
    print(f"Creating sample Excel template: {file_path}")

    with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
        # Companies sheet
        companies_data = {
            "company_code": ["VN01", "VN02"],
            "company_short_name": ["ABC Vietnam", "XYZ Vietnam"],
            "company_full_name": [
                "ABC Company Vietnam Limited",
                "XYZ Company Vietnam Limited",
            ],
            "company_address": [
                "123 Nguyen Hue St, District 1, Ho Chi Minh City",
                "456 Le Loi St, District 3, Ho Chi Minh City",
            ],
            "company_tax_code": ["0123456789", "0987654321"],
            "is_holding_company": ["N", "N"],
            "is_active": ["Y", "Y"],
        }
        pd.DataFrame(companies_data).to_excel(
            writer, sheet_name="Companies", index=False
        )

        # Materials sheet
        materials_data = {
            "material_code": ["MAT001", "MAT002", "MAT003"],
            "material_short_name": ["A4 Paper", "Blue Pen", "Stapler"],
            "material_long_name": [
                "A4 Copy Paper 80gsm White",
                "Blue Ballpoint Pen",
                "Desktop Stapler Heavy Duty",
            ],
            "material_type": ["ZRAW", "ZRAW", "ZRAW"],
            "material_group": ["OFFICE", "OFFICE", "OFFICE"],
            "base_unit": ["BOX", "PC", "PC"],
            "effective_from": ["2023-01-01", "2023-01-01", "2023-01-01"],
            "procurement_type": ["F", "F", "F"],
            "valuation_class": ["3000", "3000", "3000"],
            "plant_code": ["1000", "1000", "1000"],
            "is_active": ["Y", "Y", "Y"],
        }
        pd.DataFrame(materials_data).to_excel(
            writer, sheet_name="Materials", index=False
        )

        # Vendors sheet
        vendors_data = {
            "vendor_code": ["VEN001", "VEN002"],
            "vendor_short_name": ["Office Plus", "Stationery World"],
            "vendor_full_name": [
                "Office Plus Vietnam Co., Ltd",
                "Stationery World Enterprise",
            ],
            "vendor_tax_code": ["0001222333", "0222333444"],
            "vendor_category": ["GOODS", "GOODS"],
            "payment_terms": ["Z030", "Z030"],
            "currency_code": ["VND", "VND"],
            "country_code": ["VN", "VN"],
            "effective_from": ["2023-01-01", "2023-01-01"],
            "risk_rating": ["LOW", "LOW"],
            "is_blocked": ["N", "N"],
            "is_active": ["Y", "Y"],
        }
        pd.DataFrame(vendors_data).to_excel(writer, sheet_name="Vendors", index=False)

        # PO Headers sheet
        po_headers_data = {
            "po_number": ["PO45000001", "PO45000002"],
            "company_code": ["VN01", "VN01"],
            "vendor_code": ["VEN001", "VEN002"],
            "purchasing_org": ["1000", "1000"],
            "purchasing_group": ["001", "001"],
            "creation_date": ["2024-01-15", "2024-01-16"],
            "document_date": ["2024-01-15", "2024-01-16"],
            "payment_terms": ["Z030", "Z030"],
            "currency_code": ["VND", "VND"],
            "overall_status": ["02", "02"],
            "approval_status": ["02", "02"],
        }
        pd.DataFrame(po_headers_data).to_excel(
            writer, sheet_name="PO_Headers", index=False
        )

        # PO Items sheet
        po_items_data = {
            "po_number": ["PO45000001", "PO45000001", "PO45000002"],
            "item_number": ["00010", "00020", "00010"],
            "material_number": ["MAT001", "MAT002", "MAT003"],
            "short_text": ["A4 Copy Paper", "Blue Pen", "Heavy Duty Stapler"],
            "order_quantity": [10, 20, 5],
            "order_unit": ["BOX", "PC", "PC"],
            "net_price": [50000, 15000, 200000],
            "net_value": [500000, 300000, 1000000],
            "plant": ["1000", "1000", "1000"],
            "storage_location": ["0001", "0001", "0001"],
            "material_group": ["OFFICE", "OFFICE", "OFFICE"],
        }
        pd.DataFrame(po_items_data).to_excel(writer, sheet_name="PO_Items", index=False)

        # Invoice Headers sheet
        invoice_headers_data = {
            "invoice_number": ["INV001001", "INV001002"],
            "company_code": ["VN01", "VN01"],
            "vendor_name": ["Office Plus Vietnam", "Stationery World"],
            "vendor_tax_code": ["0001222333", "0222333444"],
            "issued_date": ["2024-01-20", "2024-01-21"],
            "currency_code": ["VND", "VND"],
            "invoice_type": ["purchase", "purchase"],
            "approval_status": ["pending", "pending"],
            "matching_status": ["not_started", "not_started"],
        }
        pd.DataFrame(invoice_headers_data).to_excel(
            writer, sheet_name="Invoice_Headers", index=False
        )

        # Invoice Items sheet
        invoice_items_data = {
            "invoice_number": ["INV001001", "INV001001", "INV001002"],
            "line_number": [1, 2, 1],
            "product_name": ["A4 Copy Paper", "Blue Pen", "Heavy Duty Stapler"],
            "quantity": [10, 20, 5],
            "unit_price": [50000, 15000, 205000],
            "amount_before_vat": [500000, 300000, 1025000],
            "vat_rate": [10, 10, 10],
            "unit_name": ["BOX", "PC", "PC"],
            "line_type": ["goods", "goods", "goods"],
        }
        pd.DataFrame(invoice_items_data).to_excel(
            writer, sheet_name="Invoice_Items", index=False
        )

        # Match Rules sheet
        match_rules_data = {
            "rule_code": ["2WAY_STD", "3WAY_STD"],
            "rule_name": ["Standard 2-Way Matching", "Standard 3-Way Matching"],
            "description": [
                "Standard 2-way matching between Invoice and Purchase Order",
                "3-way matching with Goods Receipt",
            ],
            "company_code": ["VN01", "VN01"],
            "invoice_type": ["expense", "purchase"],
            "matching_type": ["2way", "3way"],
            "priority_order": [1, 1],
            "is_active": ["Y", "Y"],
        }
        pd.DataFrame(match_rules_data).to_excel(
            writer, sheet_name="Match_Rules", index=False
        )

        # Match Tolerances sheet
        match_tolerances_data = {
            "rule_code": ["2WAY_STD", "2WAY_STD", "2WAY_STD", "3WAY_STD", "3WAY_STD"],
            "field_name": [
                "quantity",
                "unit_price",
                "total_amount",
                "quantity",
                "unit_price",
            ],
            "tolerance_type": [
                "percentage",
                "percentage",
                "percentage",
                "percentage",
                "percentage",
            ],
            "tolerance_value": [5.0, 10.0, 5.0, 3.0, 5.0],
            "is_mandatory": [True, True, True, True, True],
            "weight": [1.0, 1.0, 1.0, 1.0, 1.0],
            "is_active": ["Y", "Y", "Y", "Y", "Y"],
        }
        pd.DataFrame(match_tolerances_data).to_excel(
            writer, sheet_name="Match_Tolerances", index=False
        )

        # Match Config sheet
        match_config_data = {
            "config_key": [
                "auto_approval_threshold",
                "manual_review_threshold",
                "max_po_candidates",
            ],
            "config_value": ["0.95", "0.80", "10"],
            "config_description": [
                "Minimum score for auto-approval",
                "Minimum score for manual review",
                "Maximum PO candidates",
            ],
            "config_type": ["decimal", "decimal", "integer"],
            "is_active": ["Y", "Y", "Y"],
        }
        pd.DataFrame(match_config_data).to_excel(
            writer, sheet_name="Match_Config", index=False
        )

    print(f"✅ Sample Excel template created: {file_path}")


def main():
    """Main execution function"""

    # Configuration
    DATABASE_URL = settings.DATABASE_URL
    EXCEL_FILE_PATH = "invoice_matching_data.xlsx"

    # Check if Excel file exists, create template if not
    if not Path(EXCEL_FILE_PATH).exists():
        print("📋 Excel file not found. Creating sample template...")
        create_sample_excel_template(EXCEL_FILE_PATH)
        print(f"\n✅ Please fill in your data in: {EXCEL_FILE_PATH}")
        print("Then run this script again to seed the database.")
        return

    try:
        # Initialize configuration and seeder
        excel_config = ExcelConfig.default(EXCEL_FILE_PATH)
        seeder = ExcelDataSeeder(DATABASE_URL, excel_config)

        # Print Excel file info
        seeder.print_excel_info()

        # Confirm before proceeding
        response = input("\n🤔 Do you want to proceed with seeding? (y/N): ")
        if response.lower() != "y":
            print("❌ Seeding cancelled.")
            return

        # Run seeding process
        seeder.seed_all()

        # Print summary
        seeder.print_summary()

        print("\n🎯 Next Steps:")
        print("   1. Verify data in your database")
        print("   2. Run your matching engine tests")
        print("   3. Update Excel file with additional test scenarios")
        print("   4. Re-run seeder to add more data")

    except Exception as e:
        print(f"\n❌ Seeding failed with error: {str(e)}")
        raise


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        if sys.argv[1] == "template":
            # Create template mode
            file_path = (
                sys.argv[2] if len(sys.argv) > 2 else "invoice_matching_template.xlsx"
            )
            create_sample_excel_template(file_path)
            sys.exit(0)

        elif sys.argv[1] == "info":
            # Info mode - just analyze Excel file
            file_path = (
                sys.argv[2] if len(sys.argv) > 2 else "invoice_matching_data.xlsx"
            )
            if Path(file_path).exists():
                config = ExcelConfig.default(file_path)
                reader = ExcelDataReader(config)
                info = reader.get_sheet_info()

                print("\n📋 EXCEL FILE ANALYSIS")
                print("=" * 50)
                for sheet, data in info.items():
                    if "error" in data:
                        print(f"{sheet}: ❌ {data['error']}")
                    else:
                        print(
                            f"{sheet}: ✅ {data['rows']} rows, {len(data['columns'])} columns"
                        )
            else:
                print(f"❌ File not found: {file_path}")
            sys.exit(0)

    main()


def cleanup_excel_seeded_data(database_url: str):
    """Utility to clean up Excel-seeded data"""
    from sqlalchemy import create_engine, text

    engine = create_engine(database_url)

    with engine.connect() as conn:
        # Delete in reverse order of dependencies
        tables_to_clean = [
            "fact_invoice_items",
            "fact_invoice_header",
            "fact_good_receipt_item",
            "fact_good_receipt_header",
            "fact_purchase_order_item",
            "fact_purchase_order_header",
            "dim_material",
            "dim_vendor",
            "dim_team",
            "dim_department",
            "dim_branch",
            "dim_company",
        ]

        for table in tables_to_clean:
            try:
                conn.execute(
                    text(f"DELETE FROM {table} WHERE created_by = 'excel_seeder'")
                )
                print(f"✓ Cleaned {table}")
            except Exception as e:
                print(f"⚠️  Warning cleaning {table}: {e}")

        conn.commit()

    print("✓ Excel seeded data cleanup completed")


class ExcelValidationError(Exception):
    """Custom exception for Excel validation errors"""

    pass


class DataSeederConfig:
    """Configuration class for advanced seeding options"""

    def __init__(self):
        self.batch_size = 1000
        self.skip_existing = True
        self.validate_references = True
        self.auto_create_missing_refs = False
        self.date_format = "%Y-%m-%d"
        self.datetime_format = "%Y-%m-%d %H:%M:%S"
        self.decimal_precision = 2

    def with_batch_size(self, size: int) -> "DataSeederConfig":
        self.batch_size = size
        return self

    def with_validation(self, validate: bool) -> "DataSeederConfig":
        self.validate_references = validate
        return self

    def with_auto_create_refs(self, auto_create: bool) -> "DataSeederConfig":
        self.auto_create_missing_refs = auto_create
        return self


# Advanced usage example with configuration
def advanced_seeding_example():
    """Example of advanced seeding with custom configuration"""

    DATABASE_URL = settings.DATABASE_URL
    EXCEL_FILE = "large_dataset.xlsx"

    # Custom sheet mapping for different file structure
    custom_config = ExcelConfig(
        file_path=EXCEL_FILE,
        sheet_mapping={
            "companies": "Master_Companies",
            "materials": "Product_Master",
            "vendors": "Supplier_Data",
            "po_headers": "Purchase_Orders",
            "po_items": "PO_Line_Items",
            "invoice_headers": "Invoice_Master",
            "invoice_items": "Invoice_Details",
        },
    )

    # Advanced configuration
    seeder_config = (
        DataSeederConfig()
        .with_batch_size(500)
        .with_validation(True)
        .with_auto_create_refs(True)
    )

    # Initialize seeder
    seeder = ExcelDataSeeder(DATABASE_URL, custom_config)

    try:
        # Selective seeding with error handling
        print("Starting selective seeding...")

        seeder.seed_dimensions()
        seeder.session.commit()
        print("✓ Dimensions seeded")

        seeder.seed_transactional_data()
        seeder.session.commit()
        print("✓ Transactional data seeded")

        seeder.print_summary()

    except Exception as e:
        print(f"❌ Error during advanced seeding: {e}")
        seeder.session.rollback()
        raise
    finally:
        seeder.session.close()


# Utility functions for data validation and analysis
def validate_excel_data_integrity(excel_config: ExcelConfig) -> Dict[str, List[str]]:
    """Validate data integrity across Excel sheets"""

    reader = ExcelDataReader(excel_config)
    issues: Dict[str, List[str]] = {}

    try:
        # Check referential integrity
        companies_df = reader.read_sheet("companies")
        materials_df = reader.read_sheet("materials")
        vendors_df = reader.read_sheet("vendors")
        po_headers_df = reader.read_sheet("po_headers")
        po_items_df = reader.read_sheet("po_items")

        company_codes = set(companies_df["company_code"].astype(str))
        material_codes = set(materials_df["material_code"].astype(str))
        vendor_codes = set(vendors_df["vendor_code"].astype(str))
        po_numbers = set(po_headers_df["po_number"].astype(str))

        # Check PO header references
        invalid_companies = (
            set(po_headers_df["company_code"].astype(str)) - company_codes
        )
        if invalid_companies:
            issues["po_headers"] = issues.get("po_headers", [])
            issues["po_headers"].append(f"Invalid company codes: {invalid_companies}")

        invalid_vendors = set(po_headers_df["vendor_code"].astype(str)) - vendor_codes
        if invalid_vendors:
            issues["po_headers"] = issues.get("po_headers", [])
            issues["po_headers"].append(f"Invalid vendor codes: {invalid_vendors}")

        # Check PO item references
        invalid_pos = set(po_items_df["po_number"].astype(str)) - po_numbers
        if invalid_pos:
            issues["po_items"] = issues.get("po_items", [])
            issues["po_items"].append(f"Invalid PO numbers: {invalid_pos}")

        invalid_materials = (
            set(po_items_df["material_number"].astype(str)) - material_codes
        )
        if invalid_materials:
            issues["po_items"] = issues.get("po_items", [])
            issues["po_items"].append(f"Invalid material codes: {invalid_materials}")

    except Exception as e:
        issues["general"] = [f"Validation error: {str(e)}"]

    return issues


def analyze_excel_data_statistics(excel_config: ExcelConfig) -> Dict[str, Any]:
    """Analyze Excel data and provide statistics"""

    reader = ExcelDataReader(excel_config)
    stats = {}

    try:
        # Analyze each sheet
        for sheet_key in excel_config.sheet_mapping.keys():
            try:
                df = reader.read_sheet(sheet_key)

                sheet_stats = {
                    "row_count": len(df),
                    "column_count": len(df.columns),
                    "null_counts": df.isnull().sum().to_dict(),
                    "duplicate_rows": df.duplicated().sum(),
                }

                # Specific analysis for key sheets
                if sheet_key == "po_items":
                    sheet_stats["total_value"] = (
                        df["net_value"].astype(float).sum()
                        if "net_value" in df.columns
                        else 0
                    )
                    sheet_stats["avg_quantity"] = (
                        df["order_quantity"].astype(float).mean()
                        if "order_quantity" in df.columns
                        else 0
                    )

                elif sheet_key == "invoice_items":
                    sheet_stats["total_amount"] = (
                        df["amount_before_vat"].astype(float).sum()
                        if "amount_before_vat" in df.columns
                        else 0
                    )
                    sheet_stats["avg_unit_price"] = (
                        df["unit_price"].astype(float).mean()
                        if "unit_price" in df.columns
                        else 0
                    )

                stats[sheet_key] = sheet_stats

            except Exception as e:
                stats[sheet_key] = {"error": str(e)}

    except Exception as e:
        stats["general_error"] = {"error": str(e)}

    return stats


# Usage Examples:
"""
1. Create template:
   python excel_seeder.py template [filename.xlsx]

2. Analyze Excel file:
   python excel_seeder.py info [filename.xlsx]

3. Normal seeding:
   python excel_seeder.py

4. Custom usage:
   DATABASE_URL = "your_db_url"
   EXCEL_FILE = "your_file.xlsx"
   
   config = ExcelConfig.default(EXCEL_FILE)
   seeder = ExcelDataSeeder(DATABASE_URL, config)
   seeder.seed_all()
   
5. Selective seeding:
   seeder = ExcelDataSeeder(DATABASE_URL, config)
   seeder.seed_dimensions()  # Only seed master data
   seeder.session.commit()
   
6. Custom sheet mapping:
   config = ExcelConfig(
       file_path="custom_file.xlsx",
       sheet_mapping={
           'companies': 'Company_Master',
           'materials': 'Material_Data',
           # ... custom sheet names
       }
   )
"""
