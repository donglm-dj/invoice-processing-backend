# ERP Integration Microservice

A comprehensive microservice for integrating with SAP ERP systems, featuring robust ETL pipelines, data validation, and real-time synchronization capabilities.

## 🏗️ Architecture Overview

This microservice implements a modern data engineering architecture with:

- **FastAPI** REST API framework
- **PostgreSQL** with SQLAlchemy ORM
- **Redis** for caching and job queues
- **Alembic** for database migrations
- **APScheduler** for background jobs
- **Pydantic** for data validation
- **Repository Pattern** for data access
- **ETL Pipeline** architecture

## 📁 Project Structure

```
erp-integration-service/
├── app/
│   ├── api/                    # FastAPI endpoints
│   ├── core/                   # Core configuration and utilities
│   ├── database/               # Database models and repositories
│   │   ├── models/            # SQLAlchemy models
│   │   │   ├── staging/       # Raw data from SAP
│   │   │   ├── main/          # Processed business data
│   │   │   └── audit/         # Pipeline logs and audit trails
│   │   └── repositories/      # Data access layer
│   ├── schemas/               # Pydantic schemas for validation
│   ├── services/              # Business logic services
│   ├── pipelines/             # ETL pipeline implementations
│   └── scheduler/             # Background job management
├── migrations/                 # Database migrations
├── config/                    # Environment configurations
├── scripts/                   # Database and utility scripts
└── tests/                     # Test suites
```

## 🚀 Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL 15+
- Redis 7+
- Docker & Docker Compose (optional)

### 1. Clone Repository

```bash
git clone <repository-url>
cd erp-integration-service
```

### 2. Setup Environment

```bash
# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
make install
# or
pip install -r requirements.txt
```

### 3. Environment Configuration

```bash
# Copy environment template
cp .env.example .env

# Edit configuration
vim .env
```

Key configuration variables:

```env
# Database
DATABASE_URL=postgresql://postgres:password@localhost:5432/erp_integration

# SAP Connection
SAP_BASE_URL=https://your-sap-server.com:8000
SAP_USERNAME=your-username
SAP_PASSWORD=your-password
SAP_CLIENT=100

# Redis
REDIS_URL=redis://localhost:6379/0
```

### 4. Database Setup

```bash
# Using Docker Compose (Recommended)
make docker-up

# Or manual setup
createdb erp_integration
make init-db
```

### 5. Run Application

```bash
# Development mode
make run

# Production mode
make run-prod
```

The API will be available at: http://localhost:8000

- **API Documentation**: http://localhost:8000/docs
- **Alternative Docs**: http://localhost:8000/redoc

## 📊 Database Schema

### Purchase Order (PO) Tables

#### Staging Tables (Raw SAP Data)

- `po_header_staging` - Raw PO header data from SAP
- `po_item_staging` - Raw PO line items from SAP

#### Main Tables (Processed Data)

- `purchase_order_headers` - Processed PO headers with business logic applied
- `purchase_order_items` - Processed PO items with calculated fields

#### Audit Tables

- `pipeline_logs` - ETL pipeline execution logs
- `data_quality_logs` - Data validation and quality metrics

### Field Mappings

| SAP Field | Description  | Staging Column | Main Table Column |
| --------- | ------------ | -------------- | ----------------- |
| EBELN     | PO Number    | ebeln          | po_number         |
| BUKRS     | Company Code | bukrs          | company_code      |
| LIFNR     | Vendor       | lifnr          | vendor_code         |
| BEDAT     | PO Date      | bedat          | document_date     |
| NETWR     | Net Value    | netwr          | net_value         |

## 🔄 ETL Pipeline Architecture

### 1. Extract Phase

- **SAP OData APIs**: Extract data via REST APIs
- **Batch Processing**: Configurable batch sizes
- **Incremental Sync**: Delta extraction based on change dates
- **Error Handling**: Retry mechanisms with exponential backoff

### 2. Transform Phase

- **Data Validation**: Schema validation using Pydantic
- **Business Rules**: Custom validation rules per entity type
- **Data Cleansing**: Standardization and normalization
- **Duplicate Detection**: Prevent duplicate records

### 3. Load Phase

- **Staging Load**: Raw data preserved for audit
- **Main Load**: Processed data with business logic
- **Upsert Operations**: Handle updates and inserts
- **Transaction Management**: Ensure data consistency

## 🛠️ Available Commands

```bash
# Development
make dev-install       # Install with dev dependencies
make test             # Run test suite
make lint             # Code linting
make format           # Format code with Black/isort

# Database
make migrate msg="description"  # Create new migration
make upgrade          # Apply migrations
make downgrade        # Rollback migration
make init-db          # Initialize database
make reset-db         # Reset database (⚠️  destroys data)
make seed-data        # Insert sample data

# Docker
make docker-up        # Start services with Docker Compose
make docker-down      # Stop Docker services
make docker-logs      # View container logs

# Application
make run              # Development server
make run-prod         # Production server
```

## 📡 API Endpoints

### Health & Monitoring

- `GET /health` - Application health check
- `GET /metrics` - Prometheus metrics

### Pipeline Management

- `POST /api/v1/pipeline/po/sync` - Trigger PO sync
- `GET /api/v1/pipeline/status/{execution_id}` - Get pipeline status
- `GET /api/v1/pipeline/logs` - View pipeline execution logs

### Data Sync

- `POST /api/v1/data-sync/po` - Manual PO data sync
- `GET /api/v1/data-sync/status` - Sync status overview

### Purchase Orders

- `GET /api/v1/po` - List purchase orders
- `GET /api/v1/po/{po_number}` - Get specific PO with items
- `GET /api/v1/po/vendor/{vendor_code}` - Get POs by vendor

## ⚡ Pipeline Configuration

### PO Sync Pipeline

```yaml
# config/pipelines/po_pipeline_config.yaml
pipeline:
  name: "purchase_order_sync"
  description: "Sync Purchase Orders from SAP to DWH"

  extract:
    sap_endpoint: "/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV"
    batch_size: 1000
    timeout: 300
    retry_attempts: 3

  transform:
    business_rules:
      - validate_po_amount
      - check_vendor_exists
      - validate_currency_code

  load:
    staging_table: "po_staging"
    main_table: "purchase_orders"

  schedule:
    cron: "0 */4 * * *" # Every 4 hours
    timezone: "Asia/Ho_Chi_Minh"
```

### Data Validation Rules

```yaml
# config/validation/data_quality_rules.yaml
po_header_rules:
  required_fields:
    - ebeln
    - bukrs
    - lifnr

  business_rules:
    - name: valid_company_code
      description: "Company code must exist in master data"
      type: reference_check

    - name: po_amount_positive
      description: "PO total amount must be positive"
      type: range_check
      min_value: 0
```

## 🔐 Security & Authentication

- **API Key Authentication**: For external system access
- **JWT Tokens**: For user session management
- **Role-Based Access Control**: Different permissions for different operations
- **Input Validation**: All inputs validated using Pydantic schemas
- **SQL Injection Protection**: Using SQLAlchemy ORM

## 📈 Monitoring & Observability

### Metrics (Prometheus)

- Pipeline execution metrics
- API response times
- Database connection pool status
- Error rates and success rates

### Logging (Structured)

- JSON-formatted logs for easy parsing
- Pipeline execution logs with correlation IDs
- Error tracking with stack traces
- Performance metrics

### Health Checks

```python
# Health check endpoint returns:
{
  "status": "healthy",
  "database": "connected",
  "redis": "connected",
  "sap_connection": "available",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

## 🧪 Testing

```bash
# Run all tests
make test

# Run specific test categories
pytest tests/unit/           # Unit tests
pytest tests/integration/    # Integration tests
pytest tests/e2e/           # End-to-end tests

# With coverage
pytest --cov=app --cov-report=html
```

### Test Structure

- **Unit Tests**: Individual components (repositories, services)
- **Integration Tests**: Database operations, API endpoints
- **End-to-End Tests**: Complete pipeline execution

## 🚀 Deployment

### Docker Deployment

```bash
# Build image
docker build -t erp-integration-service .

# Run with Docker Compose
docker-compose up -d
```

### Production Considerations

- **Database Connection Pooling**: Configured for high concurrency
- **Redis Clustering**: For high availability
- **Load Balancing**: Multiple application instances
- **Monitoring**: Prometheus + Grafana dashboards
- **Logging**: Centralized logging with ELK stack

## 🛠️ Development Guidelines

### Code Style

- **Black**: Code formatting
- **isort**: Import sorting
- **flake8**: Code linting
- **mypy**: Type checking

### Database Development

1. Always create migrations for schema changes
2. Use repository pattern for data access
3. Implement proper indexing for performance
4. Add data validation at schema level

### Pipeline Development

1. Follow Extract → Validate → Transform → Load pattern
2. Implement proper error handling and retry logic
3. Add comprehensive logging for troubleshooting
4. Include data quality checks

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Make your changes
4. Run tests (`make test`)
5. Format code (`make format`)
6. Commit your changes (`git commit -m 'Add amazing feature'`)
7. Push to the branch (`git push origin feature/amazing-feature`)
8. Open a Pull Request

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🆘 Support

- **Documentation**: Check `/docs` folder for detailed guides
- **Issues**: Create GitHub issues for bugs and feature requests
- **Discussions**: Use GitHub Discussions for questions

---

**Built with ❤️ using modern Python and data engineering best practices**
