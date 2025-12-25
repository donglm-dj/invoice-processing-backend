#!/bin/bash

#==============================================================================
# authenticate_outlook.sh (MSAL Authentication)
# Interactive Microsoft Outlook OAuth Authentication Flow
# Same workflow as PowerShell version
#==============================================================================

# --- Configuration ---
API_PORT=8111
API_BASE_URL="http://localhost:$API_PORT"

# --- Helper Functions ---
print_info() { echo -e "\e[36m$1\e[0m"; }
print_success() { echo -e "\e[32m$1\e[0m"; }
print_warning() { echo -e "\e[33m$1\e[0m"; }
print_error() { echo -e "\e[31m$1\e[0m"; }

# Function to open URL in browser (cross-platform)
open_browser() {
    local url="$1"
    if command -v xdg-open > /dev/null 2>&1; then
        xdg-open "$url" > /dev/null 2>&1 &
    elif command -v gnome-open > /dev/null 2>&1; then
        gnome-open "$url" > /dev/null 2>&1 &
    elif command -v open > /dev/null 2>&1; then
        open "$url" > /dev/null 2>&1 &
    else
        print_warning "   Could not auto-open browser. Please open manually:"
        print_warning "   $url"
        return 1
    fi
    return 0
}

echo "============================================================"
echo "   🔐 MICROSOFT OUTLOOK AUTHENTICATION (MSAL)"
echo "============================================================"
echo ""

# Check Token Status
print_info "[7/8] Checking auth token and activating session..."

TOKEN_CHECK=$(curl -s -o /dev/null -w "%{http_code}" "$API_BASE_URL/auth/token" 2>/dev/null)

if [ "$TOKEN_CHECK" = "200" ]; then
    print_success "   [OK] Auth token found."
    exit 0
fi

if [ "$TOKEN_CHECK" != "404" ]; then
    print_error "   [ERROR] Could not check for token (status: $TOKEN_CHECK)"
    exit 1
fi

# No valid token found - start authentication flow
print_warning "   [WARN] No valid auth token found. Please login interactively."
echo ""

# Get Login URL
print_info "Getting login URL from API..."
LOGIN_RESPONSE=$(curl -s "$API_BASE_URL/auth/login" 2>/dev/null)

if [ -z "$LOGIN_RESPONSE" ]; then
    print_error "Failed to contact API. Make sure Email Ingestor is running."
    exit 1
fi

# Extract auth_url from JSON
LOGIN_URL=$(echo "$LOGIN_RESPONSE" | grep -o '"auth_url":"[^"]*' | sed 's/"auth_url":"//g' | sed 's/\\//g')

if [ -z "$LOGIN_URL" ]; then
    print_error "Could not extract login URL from API response."
    print_error "Response: $LOGIN_RESPONSE"
    exit 1
fi

echo ""
print_info "Login URL: $LOGIN_URL"
echo ""

# Auto-open browser
print_info "Opening browser for Microsoft login..."
if open_browser "$LOGIN_URL"; then
    print_success "   ✅ Browser opened"
else
    print_warning "   Please manually open the URL above in your browser"
fi

echo ""
echo "============================================================"
print_info "📋 INSTRUCTIONS:"
echo "   1. Log in with your Microsoft/Outlook account"
echo "   2. Grant the requested permissions"
echo "   3. After authorization, copy the 'code' from the redirected URL"
echo "   4. Paste it below"
echo "============================================================"
echo ""

# Prompt for authorization code
read -p "   => Paste the authorization code here: " AUTH_CODE

if [ -z "$AUTH_CODE" ]; then
    print_error "No code provided. Exiting."
    exit 1
fi

echo ""
print_info "Submitting authorization code..."

# Submit code to API
SUBMIT_URL="$API_BASE_URL/auth/submit-code"
SUBMIT_BODY="{\"code\":\"$AUTH_CODE\"}"

SUBMIT_RESPONSE=$(curl -s -X POST "$SUBMIT_URL" \
    -H "Content-Type: application/json" \
    -d "$SUBMIT_BODY" 2>/dev/null)

# Check result
if echo "$SUBMIT_RESPONSE" | grep -q '"success":true' || echo "$SUBMIT_RESPONSE" | grep -q "Tokens acquired"; then
    print_success "   [OK] Tokens acquired successfully."
    echo ""
    print_success "✅ Authentication completed!"
    echo ""
    print_info "Session will be activated automatically by the startup script."
    exit 0
else
    print_error "   [ERROR] Failed to acquire tokens."
    echo ""
    echo "Response: $SUBMIT_RESPONSE"
    echo ""
    exit 1
fi
