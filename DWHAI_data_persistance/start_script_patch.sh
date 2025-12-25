#!/bin/bash
# Patch for start_services_123.sh - Add info about new attachment APIs

# Add this section after line 374 (after "Data Persist API" line)

echo ""
print_info "📎 Invoice Attachment APIs (Data Persistence):"
echo "   - Get attachment info:  GET  /api/v1/invoices/{invoice_number}/attachment-info"
echo "   - Download attachment:  GET  /api/v1/invoices/{invoice_number}/attachment/download"
echo "   - Example:              curl http://localhost:$PERSISTENCE_PORT/api/v1/invoices/9991/attachment-info"
