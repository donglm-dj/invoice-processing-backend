"""
Database configuration and connection management (Refactored)
Enhanced with improved error handling, type safety, and better architecture
"""

import asyncio
import importlib
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, Generator, Optional

from sqlalchemy import MetaData, create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import Pool, QueuePool, StaticPool

import app.database.models as models_pkg
from app.config.settings import Settings, get_settings
from app.utils.exceptions import DatabaseConnectionError, DatabaseError
from app.utils.logging import get_logger

# Initialize logger
logger = get_logger(__name__)

# Get settings instance
settings: Settings = get_settings()


# ============================================================================
# Database Engine Configuration
# ============================================================================
class DatabaseConfig:
    """Centralized database configuration"""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._sync_engine: Optional[Engine] = None
        self._async_engine: Optional[Any] = None
        self._session_factory: Optional[sessionmaker[Session]] = None
        self._async_session_factory: Optional[async_sessionmaker[AsyncSession]] = None

    @property
    def sync_engine(self) -> Engine:
        """Get or create synchronous database engine"""
        if self._sync_engine is None:
            self._sync_engine = self._create_sync_engine()
        return self._sync_engine

    @property
    def async_engine(self) -> Any:
        """Get or create asynchronous database engine"""
        if self._async_engine is None:
            self._async_engine = self._create_async_engine()
        return self._async_engine

    @property
    def session_factory(self) -> sessionmaker[Session]:
        """Get or create session factory"""
        if self._session_factory is None:
            self._session_factory = sessionmaker(
                bind=self.sync_engine,
                class_=Session,
                autocommit=False,
                autoflush=False,
                expire_on_commit=False,
            )
        return self._session_factory

    @property
    def async_session_factory(self) -> async_sessionmaker[AsyncSession]:
        """Get or create async session factory"""
        if self._async_session_factory is None:
            self._async_session_factory = async_sessionmaker(
                bind=self.async_engine,
                class_=AsyncSession,
                autocommit=False,
                autoflush=False,
                expire_on_commit=False,
            )
        return self._async_session_factory

    def _create_sync_engine(self) -> Engine:
        """Create synchronous database engine with optimized settings"""
        try:
            # Determine pool class based on database URL
            pool_class = (
                StaticPool if "sqlite" in str(self.settings.database.url) else QueuePool
            )

            engine = create_engine(
                str(self.settings.database.url),
                poolclass=pool_class,
                pool_size=self.settings.database.pool_size,
                max_overflow=self.settings.database.pool_overflow,
                pool_timeout=30,  # Fixed timeout
                pool_recycle=self.settings.database.pool_recycle,
                pool_pre_ping=True,
                echo=self.settings.database.echo,
                echo_pool=self.settings.database.echo_pool,
                future=True,  # Use SQLAlchemy 2.0 style
                # Performance optimizations
                connect_args=(
                    {
                        "options": "-c timezone=utc",
                        "application_name": f"{self.settings.app_name}_sync",
                    }
                    if "postgresql" in str(self.settings.database.url)
                    else {}
                ),
            )

            logger.info(
                f"Created sync database engine: {self._mask_url(str(self.settings.database.url))}"
            )
            return engine

        except Exception as e:
            logger.error(f"Failed to create sync database engine: {e}")
            raise DatabaseConnectionError(f"Cannot create database engine: {str(e)}")

    def _create_async_engine(self) -> Any:
        """Create asynchronous database engine"""
        try:
            # Convert sync URL to async URL if needed
            async_url = (
                str(self.settings.database.url)
                .replace("postgresql://", "postgresql+asyncpg://")
                .replace("sqlite:///", "sqlite+aiosqlite:///")
            )

            from sqlalchemy.ext.asyncio import create_async_engine

            engine = create_async_engine(
                async_url,
                pool_size=self.settings.database.pool_size,
                max_overflow=self.settings.database.pool_overflow,
                pool_timeout=30,
                pool_recycle=self.settings.database.pool_recycle,
                pool_pre_ping=True,
                echo=self.settings.database.echo,
                future=True,
                # Performance optimizations
                connect_args=(
                    {
                        "server_settings": {
                            "application_name": f"{self.settings.app_name}_async"
                        }
                    }
                    if "postgresql" in async_url
                    else {}
                ),
            )

            logger.info(f"Created async database engine: {self._mask_url(async_url)}")
            return engine

        except Exception as e:
            logger.error(f"Failed to create async database engine: {e}")
            raise DatabaseConnectionError(
                f"Cannot create async database engine: {str(e)}"
            )

    def _mask_url(self, url: str) -> str:
        """Mask sensitive information in database URL"""
        if "://" in url:
            protocol, rest = url.split("://", 1)
            if "@" in rest:
                credentials, host_part = rest.split("@", 1)
                if ":" in credentials:
                    username, _ = credentials.split(":", 1)
                    return f"{protocol}://{username}:***@{host_part}"
        return url

    def dispose_engines(self) -> None:
        """Dispose all database engines"""
        try:
            if self._sync_engine:
                self._sync_engine.dispose()
                logger.info("Sync database engine disposed")

            if self._async_engine:
                asyncio.create_task(self._async_engine.dispose())
                logger.info("Async database engine disposed")

        except Exception as e:
            logger.error(f"Error disposing database engines: {e}")


# ============================================================================
# Database Event Listeners
# ============================================================================
@event.listens_for(Engine, "connect")
def configure_database_connection(dbapi_connection, connection_record):
    """Configure database connection with optimal settings"""
    try:
        # Không dùng dbapi_connection.info
        # Thay bằng kiểm tra loại connection
        if hasattr(dbapi_connection, "cursor"):  # PostgreSQL, SQLite đều có cursor
            cursor = dbapi_connection.cursor()

            # PostgreSQL
            if "psycopg2" in str(type(dbapi_connection)):
                cursor.execute("SET timezone TO 'UTC'")
                cursor.execute("SET statement_timeout = '300s'")
                cursor.execute("SET lock_timeout = '30s'")
                cursor.execute("SET idle_in_transaction_session_timeout = '600s'")
                logger.debug("PostgreSQL connection configured with optimizations")

            # SQLite
            elif "sqlite3" in str(type(dbapi_connection)):
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.execute("PRAGMA cache_size=10000")
                cursor.execute("PRAGMA temp_store=MEMORY")
                logger.debug("SQLite connection configured with optimizations")

            cursor.close()

    except Exception as e:
        logger.warning(f"Failed to configure database connection: {e}")


@event.listens_for(Pool, "checkout")
def receive_checkout(dbapi_connection, connection_record, connection_proxy):
    """Log connection checkout for monitoring"""
    if settings.debug:
        try:
            logger.debug("Connection checked out from pool")
        except Exception as e:
            logger.warning(f"Error logging checkout: {e}")


@event.listens_for(Pool, "checkin")
def receive_checkin(dbapi_connection, connection_record):
    """Log connection checkin for monitoring"""
    if settings.debug:
        try:
            logger.debug("Connection returned to pool")
        except Exception as e:
            logger.warning(f"Error logging checkin: {e}")


# ============================================================================
# Session Management
# ============================================================================
class DatabaseSessionManager:
    """Enhanced session management with comprehensive error handling"""

    def __init__(self, config: DatabaseConfig):
        self.config = config
        self.metadata = MetaData()

    def get_session(self) -> Session:
        """Get a new database session"""
        try:
            return self.config.session_factory()
        except Exception as e:
            logger.error(f"Failed to create database session: {e}")
            raise DatabaseError(f"Cannot create database session: {str(e)}")

    @contextmanager
    def session_scope(self, auto_commit: bool = True) -> Generator[Session, None, None]:
        """
        Database session context manager with automatic transaction handling

        Args:
            auto_commit: Whether to auto-commit on success
        """
        session = self.get_session()
        try:
            yield session
            if auto_commit:
                session.commit()
        except Exception as e:
            session.rollback()
            logger.error(f"Database session error: {e}")
            raise DatabaseError(f"Database operation failed: {str(e)}")
        finally:
            session.close()

    @asynccontextmanager
    async def async_session_scope(
        self, auto_commit: bool = True
    ) -> AsyncGenerator[AsyncSession, None]:
        """
        Async database session context manager

        Args:
            auto_commit: Whether to auto-commit on success
        """
        session = self.config.async_session_factory()
        try:
            yield session
            if auto_commit:
                await session.commit()
        except Exception as e:
            await session.rollback()
            logger.error(f"Async database session error: {e}")
            raise DatabaseError(f"Async database operation failed: {str(e)}")
        finally:
            await session.close()

    def execute_raw_sql(
        self, sql: str, parameters: Optional[Dict[str, Any]] = None
    ) -> Any:
        """Execute raw SQL with proper error handling"""
        with self.session_scope() as session:
            try:
                result = session.execute(text(sql), parameters or {})
                return result
            except SQLAlchemyError as e:
                logger.error(f"Raw SQL execution failed: {e}")
                raise DatabaseError(f"SQL execution error: {str(e)}")

    async def execute_raw_sql_async(
        self, sql: str, parameters: Optional[Dict[str, Any]] = None
    ) -> Any:
        """Execute raw SQL asynchronously"""
        async with self.async_session_scope() as session:
            try:
                result = await session.execute(text(sql), parameters or {})
                return result
            except SQLAlchemyError as e:
                logger.error(f"Async raw SQL execution failed: {e}")
                raise DatabaseError(f"Async SQL execution error: {str(e)}")


# ============================================================================
# Health Check and Monitoring
# ============================================================================
class DatabaseHealthChecker:
    """Database health monitoring utilities"""

    def __init__(self, session_manager: DatabaseSessionManager):
        self.session_manager = session_manager

    def check_sync_connection(self) -> Dict[str, Any]:
        """Check synchronous database connection health"""
        start_time = time.time()
        try:
            with self.session_manager.session_scope() as session:
                result = session.execute(
                    text("SELECT 1 as health_check, NOW() as server_time")
                )
                row = result.fetchone()

            response_time = round((time.time() - start_time) * 1000, 2)

            return {
                "status": "healthy",
                "response_time_ms": response_time,
                "health_check_result": row.health_check if row else None,
                "server_time": str(row.server_time) if row else None,
                "connection_type": "synchronous",
            }

        except Exception as e:
            logger.error(f"Sync database health check failed: {e}")
            return {
                "status": "unhealthy",
                "error": str(e),
                "response_time_ms": round((time.time() - start_time) * 1000, 2),
                "connection_type": "synchronous",
            }

    async def check_async_connection(self) -> Dict[str, Any]:
        """Check asynchronous database connection health"""
        start_time = time.time()
        try:
            async with self.session_manager.async_session_scope() as session:
                result = await session.execute(
                    text("SELECT 1 as health_check, NOW() as server_time")
                )
                row = result.fetchone()

            response_time = round((time.time() - start_time) * 1000, 2)

            return {
                "status": "healthy",
                "response_time_ms": response_time,
                "health_check_result": row.health_check if row else None,
                "server_time": str(row.server_time) if row else None,
                "connection_type": "asynchronous",
            }

        except Exception as e:
            logger.error(f"Async database health check failed: {e}")
            return {
                "status": "unhealthy",
                "error": str(e),
                "response_time_ms": round((time.time() - start_time) * 1000, 2),
                "connection_type": "asynchronous",
            }

    def get_connection_pool_status(self) -> Dict[str, Any]:
        """Get detailed connection pool status"""
        try:
            engine = self.session_manager.config.sync_engine
            pool = engine.pool

            if isinstance(pool, QueuePool):
                return {
                    "pool_size": pool.size(),
                    "checked_out": pool.checkedout(),
                    "overflow": pool.overflow(),
                    "total": pool.size() + pool.overflow(),
                }

            # fallback nếu không phải QueuePool
            return {"info": f"Pool type {type(pool)} does not support detailed stats"}

        except Exception as e:
            logger.error(f"Failed to get pool status: {e}")
            return {"error": str(e)}


# ============================================================================
# Database Manager (Main Interface)
# ============================================================================
class DatabaseManager:
    """Main database management interface with enhanced functionality"""

    def __init__(self, settings: Optional[Settings] = None):
        self._settings = settings or get_settings()
        self._config = DatabaseConfig(self._settings)
        self._session_manager = DatabaseSessionManager(self._config)
        self._health_checker = DatabaseHealthChecker(self._session_manager)
        self._initialized = False

    @property
    def config(self) -> DatabaseConfig:
        return self._config

    @property
    def session_manager(self) -> DatabaseSessionManager:
        return self._session_manager

    @property
    def health_checker(self) -> DatabaseHealthChecker:
        return self._health_checker

    def initialize(self) -> None:
        """Initialize database connections and perform health checks"""
        if self._initialized:
            logger.warning("Database manager already initialized")
            return

        try:
            # Test sync connection
            health_result = self._health_checker.check_sync_connection()
            if health_result["status"] != "healthy":
                raise DatabaseConnectionError(
                    f"Database health check failed: {health_result.get('error')}"
                )

            logger.info(
                f"Database initialized successfully - Response time: {health_result['response_time_ms']}ms"
            )
            self._initialized = True

        except Exception as e:
            logger.error(f"Database initialization failed: {e}")
            raise DatabaseConnectionError(f"Cannot initialize database: {str(e)}")

    def create_tables(self) -> None:
        """Create all database tables"""
        try:
            # Import models (này sẽ trigger tất cả imports cần thiết)
            self.import_all_models_configurable(subdirs=[])
            
            # Lấy metadata TỪ MODEL đã được import (không import Base riêng)
            from app.database.models.model_match_rule import ModelMatchRule
            
            # Dùng metadata của model
            metadata = ModelMatchRule.__table__.metadata
            
            logger.info(f"📊 Found {len(metadata.tables)} tables to create")
            
            if len(metadata.tables) == 0:
                raise DatabaseError("❌ No tables found!")
            
            for table_name in metadata.tables.keys():
                logger.info(f"  - {table_name}")
            
            # Tạo tables
            metadata.create_all(bind=self._config.sync_engine)
            
            logger.info("✅ Database tables created successfully")
            
        except Exception as e:
            logger.error(f"❌ Error creating database tables: {e}")
            import traceback
            traceback.print_exc()
            raise DatabaseError(f"Failed to create tables: {str(e)}")


    def drop_tables(self) -> None:
        """Drop all database tables"""
        if self._settings.environment == "production":
            raise DatabaseError("Cannot drop tables in production environment")

        try:
            # Import models
            self.import_all_models_configurable(subdirs=[])
            
            # Lấy metadata từ model
            from app.database.models.model_match_rule import ModelMatchRule
            metadata = ModelMatchRule.__table__.metadata
            
            logger.info(f"📊 Found {len(metadata.tables)} tables to drop")
            
            # Drop tables
            metadata.drop_all(bind=self._config.sync_engine)

            logger.warning("All database tables dropped")
            
        except Exception as e:
            logger.error(f"Error dropping database tables: {e}")
            raise DatabaseError(f"Failed to drop tables: {str(e)}")
    
    def get_health_status(self) -> Dict[str, Any]:
        """Get comprehensive database health status"""
        sync_health = self._health_checker.check_sync_connection()
        pool_status = self._health_checker.get_connection_pool_status()

        return {
            "database_url": self._config._mask_url(str(self._settings.database.url)),
            "sync_connection": sync_health,
            "connection_pool": pool_status,
            "initialized": self._initialized,
            "settings": {
                "pool_size": self._settings.database.pool_size,
                "pool_overflow": self._settings.database.pool_overflow,
                "pool_recycle": self._settings.database.pool_recycle,
            },
        }

    async def get_async_health_status(self) -> Dict[str, Any]:
        """Get async database health status"""
        async_health = await self._health_checker.check_async_connection()
        return {
            "async_connection": async_health,
            "initialized": self._initialized,
        }

    def cleanup(self) -> None:
        """Cleanup database connections and resources"""
        try:
            self._config.dispose_engines()
            self._initialized = False
            logger.info("Database cleanup completed")
        except Exception as e:
            logger.error(f"Database cleanup error: {e}")
            raise DatabaseError(f"Failed to cleanup database: {str(e)}")

    def import_all_models_configurable(
        self,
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
            if include_patterns and not any(
                p in py_file.name for p in include_patterns
            ):
                continue
            if exclude_patterns and any(p in py_file.name for p in exclude_patterns):
                continue

            module_name = py_file.stem
            full_module_name = f"{base_module}.{module_name}"

            try:
                importlib.import_module(full_module_name)
                logger.info(f"  ✓ Imported: {full_module_name}")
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
                        logger.info(f"  ✓ Imported: {full_module_name}")
                    except ImportError as e:
                        print(f"  ✗ Failed to import {full_module_name}: {e}")
                    except Exception as e:
                        print(f"  ✗ Error importing {full_module_name}: {e}")


# ============================================================================
# FastAPI Dependencies
# ============================================================================
def get_db_session() -> Generator[Session, None, None]:
    """
    FastAPI dependency to get database session
    Main function used in FastAPI endpoints
    """
    with db_manager.session_manager.session_scope() as session:
        yield session


async def get_async_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency for async database session"""
    async with db_manager.session_manager.async_session_scope() as session:
        yield session


def get_db_manager() -> DatabaseManager:
    """FastAPI dependency to get database manager"""
    return db_manager


# ============================================================================
# Module Level Functions (Backward Compatibility)
# ============================================================================
def get_db() -> Generator[Session, None, None]:
    """Backward compatibility function"""
    return get_db_session()


@contextmanager
def get_db_context() -> Generator[Session, None, None]:
    """Backward compatibility context manager"""
    with db_manager.session_manager.session_scope() as session:
        yield session


def init_database() -> None:
    """Initialize database - backward compatibility"""
    db_manager.initialize()


def cleanup_database() -> None:
    """Cleanup database - backward compatibility"""
    db_manager.cleanup()


async def check_database_health() -> Dict[str, Any]:
    """Check database health - backward compatibility"""
    return db_manager.get_health_status()


# ============================================================================
# Global Instance
# ============================================================================
# Create global database manager instance
db_manager = DatabaseManager(settings)

# Expose commonly used components
engine = db_manager.config.sync_engine
SessionLocal = db_manager.config.session_factory
Base = None  # Will be imported from models.base
metadata = db_manager.session_manager.metadata

# Auto-initialize if not in testing mode
if settings.environment != "testing":
    try:
        db_manager.initialize()
    except Exception as e:
        logger.warning(f"Database auto-initialization failed: {e}")
        logger.info("Database will be initialized on first use")
