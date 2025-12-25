#!/usr/bin/env python3
"""
Test script for invoice attachment APIs using invoice_number
"""

import requests
import json
import sys
from typing import Optional

BASE_URL = "http://localhost:8110/api/v1"

def test_get_invoices():
    """Get list of invoices to find a valid invoice_number for testing"""
    print("=" * 60)
    print("1. Getting list of invoices...")
    print("=" * 60)
    
    response = requests.get(f"{BASE_URL}/invoices", params={"limit": 10})
    
    if response.status_code == 200:
        invoices = response.json()
        print(f"✅ Found {len(invoices)} invoices")
        
        if invoices:
            # Find an invoice with email_id
            invoice_with_email = None
            for inv in invoices:
                if inv.get("email_id"):
                    invoice_with_email = inv
                    break
            
            if invoice_with_email:
                print("\n📋 Invoice with email:")
                print(f"  Invoice Number: {invoice_with_email['invoice_number']}")
                print(f"  Invoice ID: {invoice_with_email['invoice_id']}")
                print(f"  Email ID: {invoice_with_email['email_id']}")
                print(f"  Vendor: {invoice_with_email['vendor_name']}")
                return invoice_with_email["invoice_number"]
            else:
                print("\n⚠️  No invoices with email_id found")
                if invoices:
                    print(f"\nFirst invoice (no email):")
                    print(f"  Invoice Number: {invoices[0]['invoice_number']}")
                    print(f"  Invoice ID: {invoices[0]['invoice_id']}")
                    return invoices[0]["invoice_number"]
        else:
            print("⚠️  No invoices found in database")
            return None
    else:
        print(f"❌ Error: {response.status_code}")
        print(response.text)
        return None

def test_get_invoice_by_number(invoice_number: str):
    """Test getting invoice by invoice_number"""
    print("\n" + "=" * 60)
    print(f"2. Getting invoice by number: {invoice_number}")
    print("=" * 60)
    
    response = requests.get(f"{BASE_URL}/invoices/{invoice_number}")
    
    if response.status_code == 200:
        invoice = response.json()
        print("✅ Invoice retrieved successfully:")
        print(f"  Invoice Number: {invoice['invoice_number']}")
        print(f"  Invoice ID: {invoice['invoice_id']}")
        print(f"  Email ID: {invoice.get('email_id', 'None')}")
        print(f"  Vendor: {invoice['vendor_name']}")
        print(f"  Total Amount: {invoice['total_amount_after_vat']} {invoice['currency_code']}")
        return invoice
    else:
        print(f"❌ Error: {response.status_code}")
        print(response.text)
        return None

def test_get_attachment_info(invoice_number: str):
    """Test the attachment info endpoint"""
    print("\n" + "=" * 60)
    print(f"3. Getting attachment info for invoice: {invoice_number}")
    print("=" * 60)
    
    response = requests.get(f"{BASE_URL}/invoices/{invoice_number}/attachment-info")
    
    if response.status_code == 200:
        info = response.json()
        print("✅ Attachment info retrieved successfully:")
        print(json.dumps(info, indent=2))
        return info
    else:
        print(f"❌ Error: {response.status_code}")
        print(response.text)
        return None

def test_download_attachment(invoice_number: str, save_path: Optional[str] = None):
    """Test the download attachment endpoint"""
    print("\n" + "=" * 60)
    print(f"4. Downloading attachment for invoice: {invoice_number}")
    print("=" * 60)
    
    response = requests.get(f"{BASE_URL}/invoices/{invoice_number}/attachment/download")
    
    if response.status_code == 200:
        print("✅ Attachment downloaded successfully")
        print(f"Content-Type: {response.headers.get('content-type')}")
        print(f"Content-Length: {len(response.content)} bytes")
        
        if save_path:
            with open(save_path, 'wb') as f:
                f.write(response.content)
            print(f"💾 Saved to: {save_path}")
            
            # Show first 500 characters of XML
            print("\n📄 First 500 characters of XML:")
            print("-" * 60)
            print(response.text[:500])
            print("-" * 60)
        
        return True
    elif response.status_code == 404:
        print(f"⚠️  404 Not Found: {response.json().get('detail', 'Unknown error')}")
        return False
    else:
        print(f"❌ Error: {response.status_code}")
        print(response.text)
        return False

def test_nonexistent_invoice():
    """Test with a non-existent invoice number"""
    print("\n" + "=" * 60)
    print("5. Testing with non-existent invoice number")
    print("=" * 60)
    
    fake_number = "FAKE-INVOICE-999999"
    
    response = requests.get(f"{BASE_URL}/invoices/{fake_number}/attachment-info")
    
    if response.status_code == 404:
        print("✅ Correctly returned 404 for non-existent invoice")
        print(f"Response: {response.json()}")
    else:
        print(f"⚠️  Expected 404, got {response.status_code}")
        print(response.text)

def main():
    print("\n" + "🧪" * 30)
    print("Testing Invoice Attachment APIs (by invoice_number)")
    print("🧪" * 30 + "\n")
    
    # Test 1: Get invoices
    invoice_number = test_get_invoices()
    
    if not invoice_number:
        print("\n❌ Cannot continue testing without a valid invoice_number")
        print("Please ensure there are invoices in the database")
        sys.exit(1)
    
    # Test 2: Get invoice by number
    invoice = test_get_invoice_by_number(invoice_number)
    
    # Test 3: Get attachment info
    attachment_info = test_get_attachment_info(invoice_number)
    
    # Test 4: Download attachment (if exists)
    if attachment_info and attachment_info.get("has_attachment") and attachment_info.get("file_exists"):
        test_download_attachment(invoice_number, save_path="/tmp/test_invoice_attachment.xml")
    else:
        print("\n⚠️  Skipping download test - no attachment available or file doesn't exist")
        if attachment_info:
            print(f"   has_attachment: {attachment_info.get('has_attachment')}")
            print(f"   file_exists: {attachment_info.get('file_exists')}")
    
    # Test 5: Test error handling
    test_nonexistent_invoice()
    
    print("\n" + "=" * 60)
    print("✅ All tests completed!")
    print("=" * 60)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  Tests interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
