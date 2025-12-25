import importlib
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from typing import AsyncGenerator

from app.database.models.base import import_models
import app.database.models as models_pkg
from app.config import settings

# Create engine
async_engine = create_async_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    echo=settings.DEBUG
)

# Create async SessionLocal
AsyncSessionLocal = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Async dependency to get database session"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


# ============================================================
# Model Importer
# ============================================================
def import_all_models_configurable(
    subdirs=None,
    exclude_files=None,
    include_patterns=None,
    exclude_patterns=None,
):
    """
    Import models với cấu hình linh hoạt

    Args:
        subdirs: List các thư mục cần import (None = tất cả)
        exclude_files: List tên file cần bỏ qua
        include_patterns: List pattern file cần include
        exclude_patterns: List pattern file cần exclude
    """
     
    if exclude_files is None:
        exclude_files = ["__init__.py"]

    models_path = Path(models_pkg.__file__).parent
    base_module = models_pkg.__name__  # → "app.database.models"
    print(f"Models directory: {models_path}")

    # --- 1️⃣ Import các file .py nằm trực tiếp trong models/
    for py_file in models_path.glob("*.py"):
        if py_file.name in exclude_files:
            continue
        if include_patterns and not any(p in py_file.name for p in include_patterns):
            continue
        if exclude_patterns and any(p in py_file.name for p in exclude_patterns):
            continue

        module_name = py_file.stem
        full_module_name = f"{base_module}.{module_name}"

        try:
            importlib.import_module(full_module_name)
            print(f"  ✓ Imported: {full_module_name}")
        except Exception as e:
            print(f"  ✗ Error importing {full_module_name}: {e}")

    # --- 2️⃣ Xác định thư mục con để import (nếu có)
    if subdirs is None:
        # Auto-discover tất cả thư mục con
        target_dirs = [
            d
            for d in models_path.iterdir()
            if (
                d.is_dir()
                and not d.name.startswith("__")
                and (d / "__init__.py").exists()
            )
        ]
    else:
        target_dirs = [models_path / subdir for subdir in subdirs]

    # --- 3️⃣ Import các models trong thư mục con
    for subdir_path in target_dirs:
        if subdir_path.exists() and subdir_path.is_dir():
            subdir_name = subdir_path.name
            print(f"\nProcessing subdirectory: {subdir_name}")

            for py_file in subdir_path.glob("*.py"):
                if py_file.name in exclude_files:
                    continue

                # Check include/exclude patterns
                if include_patterns and not any(
                    pattern in py_file.name for pattern in include_patterns
                ):
                    continue

                if exclude_patterns and any(
                    pattern in py_file.name for pattern in exclude_patterns
                ):
                    continue

                module_name = py_file.stem
                full_module_name = f"{base_module}.{subdir_name}.{module_name}"

                try:
                    importlib.import_module(full_module_name)
                    print(f"  ✓ Imported: {full_module_name}")
                except ImportError as e:
                    print(f"  ✗ Failed to import {full_module_name}: {e}")
                except Exception as e:
                    print(f"  ✗ Error importing {full_module_name}: {e}")


# ============================================================
# Database Control
# ============================================================
async def create_database():
    """Create all tables asynchronously"""
    # import_all_models_configurable()

    import_models()
    from app.database.models.base import Base
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("\n✅ Database created successfully.")

async def drop_database():
    """Drop all tables asynchronously (USE WITH CAUTION)"""
    # import_all_models_configurable()

    import_models()
    from app.database.models.base import Base
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    print("\n⚠️  All tables dropped successfully.")
