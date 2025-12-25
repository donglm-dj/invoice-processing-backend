#!/usr/bin/env python3

"""
Excel-Based Data Seeding Script for Invoice Matching Engine
Reads data from Excel file with multiple sheets to create test data.

Expected Excel Structure:
- material_mappings: Material name mappings for matching
- vendor_mappings: Vendor name mappings for matching
- match_rules: Matching rules configuration
- match_tolerances: Tolerance settings for each rule
- match_config: System configuration
"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd  # type: ignore
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.settings import settings
from app.database.models import (
    ModelMatchConfig,
    ModelMatchMaterialMap,
    ModelMatchRule,
    ModelMatchTolerance,
    ModelMatchVendorMap,
)
from app.database.models.base import Base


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
                "material_mappings": "Material_Mappings",
                "vendor_mappings": "Vendor_Mappings",
                "match_rules": "Match_Rules",
                "match_tolerances": "Match_Tolerances",
                "match_config": "Match_Config",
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
            self.seed_matching_configuration()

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
            "match_rules": [
                "candidate_config",
                "matching_strategy",
                "line_matching_config",
            ],
            "match_config": [
                "config_key",
                "config_value",
                "config_type",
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

        self._seed_material_vendor_mappings()

        print("✓ Dimension tables seeded from Excel")

    def seed_matching_configuration(self):
        """Seed matching configuration from Excel"""
        print("\n⚙️ Seeding matching configuration from Excel...")

        self._seed_match_rules()
        self._seed_match_tolerances()
        self._seed_match_config()

        print("✓ Matching configuration seeded from Excel")

    def _seed_material_vendor_mappings(self):
        """Create material and vendor mappings from Excel"""
        print("  → Creating mappings from Excel...")

        # Material mappings
        try:
            df_materials = self.excel_reader.read_sheet("material_mappings")
            material_count = 0

            for _, row in df_materials.iterrows():
                mapping = ModelMatchMaterialMap(
                    company_code=str(row.get("company_code", "VN01")),
                    invoice_product_name=str(row["invoice_product_name"]),
                    material_code=str(row["material_code"]),
                    confidence_score=Decimal(str(row.get("confidence_score", 0.90))),
                    mapping_source=str(row.get("mapping_source", "excel")),
                    is_active=True,
                    created_by="excel_seeder",
                    updated_by="excel_seeder",
                )
                self.session.add(mapping)
                material_count += 1

            print(f"    Created {material_count} material mappings")

        except Exception as e:
            print(f"    ⚠️  No material mappings or error: {e}")

        # Vendor mappings
        try:
            df_vendors = self.excel_reader.read_sheet("vendor_mappings")
            vendor_count = 0

            for _, row in df_vendors.iterrows():
                mapping = ModelMatchVendorMap(
                    company_code=str(row.get("company_code", "VN01")),
                    invoice_vendor_name=str(row["invoice_vendor_name"]),
                    vendor_code=str(row["vendor_code"]),
                    confidence_score=Decimal(str(row.get("confidence_score", 0.90))),
                    mapping_source=str(row.get("mapping_source", "excel")),
                    is_active=True,
                    created_by="excel_seeder",
                    updated_by="excel_seeder",
                )
                self.session.add(mapping)
                vendor_count += 1

            print(f"    Created {vendor_count} vendor mappings")

        except Exception as e:
            print(f"    ⚠️  No vendor mappings or error: {e}")

        self.session.flush()

    def _seed_match_rules(self):
        """Create match rules from Excel"""
        print("  → Creating match rules from Excel...")

        df = self.excel_reader.read_sheet("match_rules")
        rule_count = 0

        for _, row in df.iterrows():
            # Chuyển giá trị chuỗi JSON thành dict (nếu cần)
            candidate_config = None
            if pd.notna(row.get("candidate_config")):
                try:
                    candidate_config = (
                        row["candidate_config"]
                        if isinstance(row["candidate_config"], dict)
                        else json.loads(row["candidate_config"])
                    )
                except json.JSONDecodeError:
                    candidate_config = None

            line_matching_config = None
            if pd.notna(row.get("line_matching_config")):
                try:
                    line_matching_config = (
                        row["line_matching_config"]
                        if isinstance(row["line_matching_config"], dict)
                        else json.loads(row["line_matching_config"])
                    )
                except json.JSONDecodeError:
                    line_matching_config = None
            rule = ModelMatchRule(
                rule_code=str(row["rule_code"]),
                rule_name=str(row["rule_name"]),
                description=str(row.get("description", "")),
                company_code=str(row.get("company_code", "1000")),
                invoice_type=str(row.get("invoice_type", "purchase")),
                matching_type=str(row["matching_type"]),
                priority_order=int(row.get("priority_order", 1)),
                candidate_config=candidate_config,
                matching_strategy=str(row["matching_strategy"]),
                line_matching_config=line_matching_config,
                is_active=True,
                created_by="excel_seeder",
                updated_by="excel_seeder",
            )
            self.session.add(rule)
            rule_count += 1

        self.session.flush()
        print(f"    Created {rule_count} match rules")

    def _seed_match_tolerances(self):
        """Create match tolerances from Excel"""
        print("  → Creating match tolerances from Excel...")

        df = self.excel_reader.read_sheet("match_tolerances")
        tolerance_count = 0

        # Get rule mapping
        rule_query = self.session.query(ModelMatchRule).all()
        rule_mapping = {rule.rule_code: rule.rule_id for rule in rule_query}

        for _, row in df.iterrows():
            rule_code = str(row["rule_code"])
            if rule_code not in rule_mapping:
                print(f"    ⚠️  Skipping tolerance - Rule {rule_code} not found")
                continue

            tolerance_value = None
            if pd.notna(row.get("tolerance_value")):
                tolerance_value = Decimal(str(row["tolerance_value"]))

            tolerance = ModelMatchTolerance(
                rule_id=rule_mapping[rule_code],
                field_name=str(row["field_name"]),
                tolerance_type=str(row["tolerance_type"]),
                tolerance_value=tolerance_value,
                is_mandatory=bool(row.get("is_mandatory", True)),
                weight=Decimal(str(row.get("weight", 1.0))),
                is_active=True,
                created_by="excel_seeder",
                updated_by="excel_seeder",
            )
            self.session.add(tolerance)
            tolerance_count += 1

        self.session.flush()
        print(f"    Created {tolerance_count} tolerances")

    def _seed_match_config(self):
        """Create system configuration from Excel"""
        print("  → Creating system configuration from Excel...")

        df = self.excel_reader.read_sheet("match_config")
        config_count = 0

        for _, row in df.iterrows():
            config = ModelMatchConfig(
                config_key=str(row["config_key"]),
                config_value=str(row["config_value"]),
                config_description=str(row.get("config_description", "")),
                config_type=str(row.get("config_type", "string")),
                is_active=True,
                created_by="excel_seeder",
                updated_by="excel_seeder",
            )
            self.session.add(config)
            config_count += 1

        self.session.flush()
        print(f"    Created {config_count} configurations")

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

        print("\n📋 Master Data Mappings:")
        material_maps = (
            self.session.query(ModelMatchMaterialMap)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        vendor_maps = (
            self.session.query(ModelMatchVendorMap)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        print(f"   Material Mappings: {material_maps}")
        print(f"   Vendor Mappings: {vendor_maps}")

        print("\n⚙️ Matching Configuration:")
        rules = (
            self.session.query(ModelMatchRule)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        tolerances = (
            self.session.query(ModelMatchTolerance)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        configs = (
            self.session.query(ModelMatchConfig)
            .filter_by(created_by="excel_seeder")
            .count()
        )
        print(f"   Match Rules: {rules}")
        print(f"   Tolerances: {tolerances}")
        print(f"   System Configs: {configs}")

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
    DATABASE_URL = settings.database.url or ""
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
            "match_material_map",
            "match_vendor_map",
            "match_tolerances",
            "match_rules",
            "match_config",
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

    DATABASE_URL = "postgresql://user:pass@localhost:5432/database"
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

        seeder.seed_matching_configuration()
        seeder.session.commit()
        print("✓ Configuration seeded")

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
