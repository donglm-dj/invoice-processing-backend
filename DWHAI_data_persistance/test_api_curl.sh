#!/bin/bash
# Quick test commands for Invoice Attachment APIs

BASE_URL="http://localhost:8110/api/v1"

echo "=========================================="
echo "Invoice Attachment API - Quick Tests"
echo "=========================================="
echo ""

# 1. List all invoices
echo "1. List all invoices:"
echo "   curl -X GET \"$BASE_URL/invoices?limit=5\""
curl -s -X GET "$BASE_URL/invoices?limit=5" | python3 -m json.tool
echo ""
echo ""

# 2. Get specific invoice by number
INVOICE_NUMBER="9991"
echo "2. Get invoice by number ($INVOICE_NUMBER):"
echo "   curl -X GET \"$BASE_URL/invoices/$INVOICE_NUMBER\""
curl -s -X GET "$BASE_URL/invoices/$INVOICE_NUMBER" | python3 -m json.tool
echo ""
echo ""

# 3. Get attachment info
echo "3. Get attachment info for invoice $INVOICE_NUMBER:"
echo "   curl -X GET \"$BASE_URL/invoices/$INVOICE_NUMBER/attachment-info\""
curl -s -X GET "$BASE_URL/invoices/$INVOICE_NUMBER/attachment-info" | python3 -m json.tool
echo ""
echo ""

# 4. Download attachment
echo "4. Download attachment for invoice $INVOICE_NUMBER:"
echo "   curl -X GET \"$BASE_URL/invoices/$INVOICE_NUMBER/attachment/download\" -o /tmp/invoice_$INVOICE_NUMBER.xml"
curl -s -X GET "$BASE_URL/invoices/$INVOICE_NUMBER/attachment/download" -o "/tmp/invoice_$INVOICE_NUMBER.xml"
if [ -f "/tmp/invoice_$INVOICE_NUMBER.xml" ]; then
    FILE_SIZE=$(wc -c < "/tmp/invoice_$INVOICE_NUMBER.xml")
    echo "   ✅ Downloaded successfully: $FILE_SIZE bytes"
    echo "   File saved to: /tmp/invoice_$INVOICE_NUMBER.xml"
    echo ""
    echo "   First 300 characters:"
    head -c 300 "/tmp/invoice_$INVOICE_NUMBER.xml"
    echo ""
else
    echo "   ❌ Download failed"
fi
echo ""
echo ""

# 5. Test with non-existent invoice
echo "5. Test with non-existent invoice:"
echo "   curl -X GET \"$BASE_URL/invoices/FAKE-999/attachment-info\""
curl -s -X GET "$BASE_URL/invoices/FAKE-999/attachment-info" | python3 -m json.tool
echo ""
echo ""

echo "=========================================="
echo "All tests completed!"
echo "=========================================="
