# Invoice Attachment APIs - README

## 📋 Tổng quan

API để frontend truy xuất và tải xuống file XML attachment của invoice. Sử dụng `invoice_number` (số hóa đơn) để tra cứu thay vì `invoice_id` (UUID).

## 🚀 Quick Start

### 1. Start Service
```bash
cd /mnt/data_volume/ai-products/staging/invoice-processing-backend/DWHAI_data_persistance
.venv/bin/python main.py
```

Service sẽ chạy tại: `http://localhost:8110`

### 2. Test APIs

**Option 1: Python Test Script**
```bash
python test_attachment_api_by_number.py
```

**Option 2: Bash/cURL Script**
```bash
./test_api_curl.sh
```

**Option 3: Swagger UI**
Mở browser: `http://localhost:8110/docs`

## 📡 API Endpoints

### Base URL
```
http://localhost:8110/api/v1
```

### 1. Get Invoice by Number
```http
GET /invoices/{invoice_number}
```

**Example:**
```bash
curl http://localhost:8110/api/v1/invoices/9991
```

**Response:**
```json
{
  "invoice_id": "7c21a729-d52b-43a3-b3d7-d7426de6b836",
  "invoice_number": "9991",
  "email_id": "AQMkADAwATM3ZmYBLTk5ADBhLWEzZjktMDACLTAwCgBG...",
  "vendor_name": "CÔNG TY CỔ PHẦN CHUỖI THỰC PHẨM TH",
  "total_amount_after_vat": 4118792.0,
  "currency_code": "VND",
  ...
}
```

---

### 2. Get Attachment Info
```http
GET /invoices/{invoice_number}/attachment-info
```

**Example:**
```bash
curl http://localhost:8110/api/v1/invoices/9991/attachment-info
```

**Response (có attachment):**
```json
{
  "invoice_number": "9991",
  "invoice_id": "7c21a729-d52b-43a3-b3d7-d7426de6b836",
  "email_id": "AQMkADAwATM3ZmYBLTk5ADBhLWEzZjktMDACLTAwCgBG...",
  "has_attachment": true,
  "attachment_path": "/mnt/data_volume/.../shared_storage/attachments/AQMk...xml",
  "file_name": "AQMkADAwATM3ZmYBLTk5ADBhLWEzZjktMDACLTAwCgBG...xml",
  "file_exists": true,
  "file_size": 9246
}
```

**Response (không có attachment):**
```json
{
  "invoice_number": "9991",
  "invoice_id": "7c21a729-d52b-43a3-b3d7-d7426de6b836",
  "email_id": null,
  "has_attachment": false,
  "attachment_path": null,
  "file_name": null,
  "file_exists": false
}
```

---

### 3. Download Attachment
```http
GET /invoices/{invoice_number}/attachment/download
```

**Example:**
```bash
curl -O http://localhost:8110/api/v1/invoices/9991/attachment/download
```

**Response:**
- Content-Type: `application/xml`
- Body: File XML content

**Error Responses:**
- `404`: Invoice not found
- `404`: Invoice has no associated email
- `404`: No attachment found
- `404`: Attachment file not found on server

---

## 💻 Frontend Integration

### JavaScript/TypeScript Example

```javascript
class InvoiceAttachmentService {
  constructor(baseUrl = 'http://localhost:8110/api/v1') {
    this.baseUrl = baseUrl;
  }

  // Get invoice details
  async getInvoice(invoiceNumber) {
    const response = await fetch(`${this.baseUrl}/invoices/${invoiceNumber}`);
    if (!response.ok) throw new Error('Invoice not found');
    return response.json();
  }

  // Get attachment info
  async getAttachmentInfo(invoiceNumber) {
    const response = await fetch(
      `${this.baseUrl}/invoices/${invoiceNumber}/attachment-info`
    );
    if (!response.ok) throw new Error('Failed to get attachment info');
    return response.json();
  }

  // Check if invoice has downloadable attachment
  async hasAttachment(invoiceNumber) {
    const info = await this.getAttachmentInfo(invoiceNumber);
    return info.has_attachment && info.file_exists;
  }

  // Download attachment
  async downloadAttachment(invoiceNumber, filename = 'invoice.xml') {
    const response = await fetch(
      `${this.baseUrl}/invoices/${invoiceNumber}/attachment/download`
    );
    
    if (!response.ok) {
      throw new Error('Failed to download attachment');
    }

    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    window.URL.revokeObjectURL(url);
  }

  // Get attachment as text (for preview)
  async getAttachmentText(invoiceNumber) {
    const response = await fetch(
      `${this.baseUrl}/invoices/${invoiceNumber}/attachment/download`
    );
    
    if (!response.ok) {
      throw new Error('Failed to get attachment');
    }

    return response.text();
  }
}

// Usage example
const service = new InvoiceAttachmentService();

// Show invoice details with download button
async function showInvoiceDetails(invoiceNumber) {
  try {
    // Get invoice
    const invoice = await service.getInvoice(invoiceNumber);
    console.log('Invoice:', invoice);

    // Check if has attachment
    const hasAttachment = await service.hasAttachment(invoiceNumber);
    
    if (hasAttachment) {
      // Show download button
      document.getElementById('downloadBtn').style.display = 'block';
      document.getElementById('downloadBtn').onclick = () => {
        service.downloadAttachment(invoiceNumber, `invoice_${invoiceNumber}.xml`);
      };
    } else {
      // Hide download button
      document.getElementById('downloadBtn').style.display = 'none';
    }
  } catch (error) {
    console.error('Error:', error);
  }
}

// Preview XML in modal
async function previewAttachment(invoiceNumber) {
  try {
    const xmlText = await service.getAttachmentText(invoiceNumber);
    document.getElementById('xmlPreview').textContent = xmlText;
    // Show modal...
  } catch (error) {
    console.error('Error:', error);
  }
}
```

### React Example

```jsx
import React, { useState, useEffect } from 'react';

function InvoiceDetails({ invoiceNumber }) {
  const [invoice, setInvoice] = useState(null);
  const [attachmentInfo, setAttachmentInfo] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadInvoiceData();
  }, [invoiceNumber]);

  const loadInvoiceData = async () => {
    try {
      setLoading(true);
      
      // Load invoice
      const invoiceRes = await fetch(
        `http://localhost:8110/api/v1/invoices/${invoiceNumber}`
      );
      const invoiceData = await invoiceRes.json();
      setInvoice(invoiceData);

      // Load attachment info
      const attachmentRes = await fetch(
        `http://localhost:8110/api/v1/invoices/${invoiceNumber}/attachment-info`
      );
      const attachmentData = await attachmentRes.json();
      setAttachmentInfo(attachmentData);
    } catch (error) {
      console.error('Error loading invoice:', error);
    } finally {
      setLoading(false);
    }
  };

  const handleDownload = () => {
    const url = `http://localhost:8110/api/v1/invoices/${invoiceNumber}/attachment/download`;
    window.open(url, '_blank');
  };

  if (loading) return <div>Loading...</div>;
  if (!invoice) return <div>Invoice not found</div>;

  return (
    <div className="invoice-details">
      <h2>Invoice #{invoice.invoice_number}</h2>
      <p>Vendor: {invoice.vendor_name}</p>
      <p>Amount: {invoice.total_amount_after_vat} {invoice.currency_code}</p>
      
      {attachmentInfo?.has_attachment && attachmentInfo?.file_exists && (
        <button onClick={handleDownload} className="btn-download">
          📥 Download XML ({(attachmentInfo.file_size / 1024).toFixed(2)} KB)
        </button>
      )}
      
      {!attachmentInfo?.has_attachment && (
        <p className="no-attachment">No attachment available</p>
      )}
    </div>
  );
}

export default InvoiceDetails;
```

---

## 🗂️ File Structure

```
DWHAI_data_persistance/
├── api/
│   ├── models.py              # Pydantic models (đã update email_id optional)
│   └── routers.py             # API endpoints (đã thêm attachment APIs)
├── core/
│   ├── database.py            # Database connection
│   ├── db_models.py           # SQLAlchemy models
│   └── repositories.py        # Repository layer (đã thêm get_by_invoice_number)
├── main.py                    # FastAPI app
├── test_attachment_api_by_number.py  # Python test script
├── test_api_curl.sh           # Bash test script
├── API_ATTACHMENT_GUIDE.md    # Chi tiết API documentation
├── CHANGES_SUMMARY.md         # Tóm tắt thay đổi
└── README.md                  # File này
```

---

## 🧪 Testing

### Run All Tests
```bash
# Python test (comprehensive)
python test_attachment_api_by_number.py

# Bash test (quick)
./test_api_curl.sh
```

### Test Individual Endpoints
```bash
# 1. List invoices
curl http://localhost:8110/api/v1/invoices?limit=5

# 2. Get specific invoice
curl http://localhost:8110/api/v1/invoices/9991

# 3. Get attachment info
curl http://localhost:8110/api/v1/invoices/9991/attachment-info

# 4. Download attachment
curl -O http://localhost:8110/api/v1/invoices/9991/attachment/download
```

---

## 📊 Database Schema

### Table: `email_metadata`
```sql
email_id            VARCHAR(500)  PRIMARY KEY
subject             VARCHAR(500)  NOT NULL
sender              VARCHAR(255)  NOT NULL
received_at         TIMESTAMP     NOT NULL
outlook_url         VARCHAR(1000)
attachments_link    VARCHAR(1000)  -- Path to XML file
```

### Table: `fact_invoice_header`
```sql
invoice_id                  UUID          PRIMARY KEY
email_id                    VARCHAR(500)  NULLABLE (FK to email_metadata)
invoice_number              VARCHAR(100)  NOT NULL
vendor_name                 VARCHAR(255)  NOT NULL
total_amount_after_vat      NUMERIC(19,4) NOT NULL
currency_code               VARCHAR(10)   NOT NULL
...
```

---

## 🔧 Troubleshooting

### Service không start được
```bash
# Check port 8110
lsof -i:8110

# Kill existing process
lsof -ti:8110 | xargs kill -9

# Restart service
cd DWHAI_data_persistance
.venv/bin/python main.py
```

### API trả về 500 Internal Server Error
```bash
# Check logs
tail -f /tmp/data_persistence.log

# Restart service với log
.venv/bin/python main.py > /tmp/data_persistence.log 2>&1 &
```

### File attachment không tồn tại
```bash
# Check shared_storage directory
ls -la ../shared_storage/attachments/

# Verify file path in database
psql -d your_database -c "SELECT email_id, attachments_link FROM email_metadata LIMIT 5;"
```

---

## 📚 Documentation

- **API Guide**: `API_ATTACHMENT_GUIDE.md` - Chi tiết về API endpoints
- **Changes**: `CHANGES_SUMMARY.md` - Tóm tắt các thay đổi
- **Swagger UI**: http://localhost:8110/docs - Interactive API documentation
- **ReDoc**: http://localhost:8110/redoc - Alternative API documentation

---

## ✅ Checklist

- [x] API endpoints implemented
- [x] Repository methods added
- [x] Error handling implemented
- [x] Test scripts created
- [x] Documentation written
- [x] All tests passing
- [ ] Frontend integration
- [ ] Production deployment

---

## 📞 Support

Nếu có vấn đề, kiểm tra:
1. Service đang chạy: `curl http://localhost:8110/`
2. Database connection: Check `.env` file
3. File permissions: `ls -la ../shared_storage/attachments/`
4. Logs: `tail -f /tmp/data_persistence.log`

---

**Last Updated**: 2025-11-24
**Version**: 1.0.0
