# Tóm tắt thay đổi - Invoice Attachment APIs

## Ngày: 2025-11-24

## Những thay đổi đã thực hiện

### 1. **Database Models** (`api/models.py`)
- ✅ Thay đổi `email_id` từ `str` sang `Optional[str]` trong `InvoiceBase`
- **Lý do**: Một số invoices trong database có `email_id = NULL`

### 2. **Repository** (`core/repositories.py`)
- ✅ Thêm method mới: `get_by_invoice_number(invoice_number: str)`
- **Mục đích**: Tìm invoice theo `invoice_number` 
### 3. **API Endpoints** (`api/routers.py`)

#### a. Endpoint hiện có được cập nhật:
- **GET `/api/v1/invoices/{invoice_number}`**
  - Đổi từ tìm theo `invoice_id` (UUID) sang `invoice_number` (string)
  - Đổi tên function: `get_invoice_by_id` → `get_invoice_by_number`
  - Sử dụng `repo.get_by_invoice_number()` thay vì `repo.get_by_id()`

#### b. Endpoints mới được thêm:

**1. GET `/api/v1/invoices/{invoice_number}/attachment-info`**
- Trả về thông tin metadata về file attachment
- Response bao gồm:
  - `invoice_number`: Số hóa đơn
  - `invoice_id`: UUID của invoice
  - `email_id`: ID của email (có thể null)
  - `has_attachment`: Boolean - có file attachment không
  - `attachment_path`: Đường dẫn tuyệt đối đến file
  - `file_name`: Tên file
  - `file_exists`: Boolean - file có tồn tại trên server không
  - `file_size`: Kích thước file (bytes)

**2. GET `/api/v1/invoices/{invoice_number}/attachment/download`**
- Download file XML attachment
- Response: File XML với `Content-Type: application/xml`
- Error handling:
  - 404 nếu invoice không tồn tại
  - 404 nếu invoice không có email_id
  - 404 nếu không có attachment
  - 404 nếu file không tồn tại trên server

### 4. **Xử lý Edge Cases**

Cả 2 endpoints mới đều xử lý các trường hợp:
- ✅ Invoice không tồn tại
- ✅ Invoice có `email_id = NULL`
- ✅ Email metadata không tồn tại
- ✅ Email không có `attachments_link`
- ✅ File attachment không tồn tại trên server

## Cách sử dụng từ Frontend

### Ví dụ 1: Lấy thông tin attachment
```javascript
const invoiceNumber = "9991";
const response = await fetch(`/api/v1/invoices/${invoiceNumber}/attachment-info`);
const info = await response.json();

if (info.has_attachment && info.file_exists) {
  console.log(`File: ${info.file_name}`);
  console.log(`Size: ${info.file_size} bytes`);
  // Show download button
} else {
  // Hide download button
}
```

### Ví dụ 2: Download file
```javascript
const invoiceNumber = "9991";
const downloadUrl = `/api/v1/invoices/${invoiceNumber}/attachment/download`;

// Option 1: Direct download
window.open(downloadUrl, '_blank');

// Option 2: Fetch and save
const response = await fetch(downloadUrl);
if (response.ok) {
  const blob = await response.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'invoice.xml';
  a.click();
}
```

## Testing

Đã tạo test script: `test_attachment_api_by_number.py`

Kết quả test:
- ✅ Get list invoices
- ✅ Get invoice by invoice_number
- ✅ Get attachment info
- ✅ Download attachment file
- ✅ Error handling (404 for non-existent invoice)

## Cấu trúc File

Files được lưu tại:
```
/mnt/data_volume/ai-products/staging/invoice-processing-backend/shared_storage/attachments/
```

Format tên file: `{email_id}.xml`

Ví dụ:
```
AQMkADAwATM3ZmYBLTk5ADBhLWEzZjktMDACLTAwCgBGAAADXrnszYyws0WbLWfpE6KAmQcA7VRojtiSv06G3QzT2qFm5gAAAgEMAAAA7VRojtiSv06G3QzT2qFm5gAAAHhDB-gAAAA=.xml
```

## Service Information

- **Port**: 8110
- **Base URL**: `http://localhost:8110/api/v1`
- **Swagger UI**: `http://localhost:8110/docs`
- **ReDoc**: `http://localhost:8110/redoc`

## Deployment Checklist

- [x] Code changes completed
- [x] Repository method added
- [x] API endpoints implemented
- [x] Error handling added
- [x] Test script created
- [x] All tests passing
- [ ] Update frontend code
- [ ] Deploy to production
- [ ] Update API documentation

## Notes

1. **Invoice Number vs Invoice ID**:
   - Endpoints sử dụng `invoice_number` (string) thay vì `invoice_id` (UUID)
   - `invoice_number` là số hóa đơn thực tế (ví dụ: "9991")
   - Dễ sử dụng hơn cho frontend

2. **Null Safety**:
   - Tất cả endpoints đều xử lý trường hợp `email_id = NULL`
   - Không throw error, trả về response với `has_attachment = false`

3. **File Path Handling**:
   - API tự động xử lý cả đường dẫn tương đối và tuyệt đối
   - Nếu `attachments_link` là relative path, sẽ được resolve với `SHARED_STORAGE_DIR`

## Tài liệu tham khảo

- Chi tiết API: `API_ATTACHMENT_GUIDE.md`
- Test script: `test_attachment_api_by_number.py`
