#!/bin/bash

#==============================================================================
# setup_dependencies.sh
# Automatically install Python dependencies for all microservices
#==============================================================================

# --- Helper Functions ---
print_info() { echo -e "\e[36m$1\e[0m"; }
print_success() { echo -e "\e[32m$1\e[0m"; }
print_warning() { echo -e "\e[33m$1\e[0m"; }
print_error() { echo -e "\e[31m$1\e[0m"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "============================================================"
echo "   📦 INSTALLING DEPENDENCIES FOR ALL SERVICES"
echo "============================================================"
echo ""

# List of services to setup
SERVICES=(
    "DWHAI_queue_orchestrator"
    "DWHAI_extractor"
    "DWHAI_data_persistance"
    "DWHAI_email_ingestor"
)

TOTAL=${#SERVICES[@]}
SUCCESS_COUNT=0
FAILED_COUNT=0

for SERVICE in "${SERVICES[@]}"; do
    SERVICE_DIR="$SCRIPT_DIR/$SERVICE"
    
    print_info "[Processing] $SERVICE..."
    
    # Check if service directory exists
    if [ ! -d "$SERVICE_DIR" ]; then
        print_warning "   ⚠️  Directory not found: $SERVICE_DIR"
        echo ""
        ((FAILED_COUNT++))
        continue
    fi
    
    cd "$SERVICE_DIR" || continue
    
    # Check if virtual environment exists
    if [ ! -d ".venv" ] && [ ! -d "venv" ]; then
        print_warning "   ⚠️  No virtual environment found"
        print_info "   Creating virtual environment..."
        python3 -m venv .venv
        if [ $? -eq 0 ]; then
            print_success "   ✅ Virtual environment created"
        else
            print_error "   ❌ Failed to create virtual environment"
            cd "$SCRIPT_DIR"
            ((FAILED_COUNT++))
            continue
        fi
    fi
    
    # Find pip executable
    if [ -f ".venv/bin/pip" ]; then
        PIP_EXE=".venv/bin/pip"
    elif [ -f "venv/bin/pip" ]; then
        PIP_EXE="venv/bin/pip"
    else
        print_error "   ❌ pip executable not found"
        cd "$SCRIPT_DIR"
        ((FAILED_COUNT++))
        continue
    fi
    
    # Upgrade pip first
    print_info "   📦 Upgrading pip..."
    "$PIP_EXE" install --upgrade pip --quiet
    
    # Check if requirements.txt exists
    if [ ! -f "requirements.txt" ]; then
        print_warning "   ⚠️  No requirements.txt found"
        cd "$SCRIPT_DIR"
        ((FAILED_COUNT++))
        continue
    fi
    
    # Install dependencies
    print_info "   📦 Installing dependencies from requirements.txt..."
    "$PIP_EXE" install -r requirements.txt --quiet
    
    if [ $? -eq 0 ]; then
        print_success "   ✅ Dependencies installed successfully"
        
        # Special handling for API services - ensure uvicorn is installed
        if [[ "$SERVICE" == *"email_ingestor"* ]] || [[ "$SERVICE" == *"data_persistance"* ]]; then
            print_info "   📦 Ensuring uvicorn is installed..."
            "$PIP_EXE" install uvicorn --quiet
            if [ $? -eq 0 ]; then
                print_success "   ✅ uvicorn installed"
            else
                print_warning "   ⚠️  uvicorn installation had issues"
            fi
        fi
        
        ((SUCCESS_COUNT++))
    else
        print_error "   ❌ Failed to install dependencies"
        ((FAILED_COUNT++))
    fi
    
    echo ""
    cd "$SCRIPT_DIR"
done

echo "============================================================"
if [ $SUCCESS_COUNT -eq $TOTAL ]; then
    print_success "✅ ALL SERVICES SETUP SUCCESSFULLY ($SUCCESS_COUNT/$TOTAL)"
elif [ $SUCCESS_COUNT -gt 0 ]; then
    print_warning "⚠️  PARTIAL SUCCESS: $SUCCESS_COUNT/$TOTAL services configured"
    print_error "   Failed: $FAILED_COUNT services"
else
    print_error "❌ ALL SERVICES FAILED TO SETUP"
fi
echo "============================================================"
echo ""

# Verify installations
print_info "🔍 Verifying key dependencies..."
echo ""

verify_import() {
    local SERVICE_DIR=$1
    local MODULE=$2
    local PYTHON_EXE=""
    
    if [ -f "$SERVICE_DIR/.venv/bin/python" ]; then
        PYTHON_EXE="$SERVICE_DIR/.venv/bin/python"
    elif [ -f "$SERVICE_DIR/venv/bin/python" ]; then
        PYTHON_EXE="$SERVICE_DIR/venv/bin/python"
    else
        return 1
    fi
    
    "$PYTHON_EXE" -c "import $MODULE" 2>/dev/null
    return $?
}

# Verify Queue Orchestrator (pika)
if verify_import "$SCRIPT_DIR/DWHAI_queue_orchestrator" "pika"; then
    print_success "   ✅ Queue Orchestrator: pika available"
else
    print_error "   ❌ Queue Orchestrator: pika NOT available"
fi

# Verify Extractor (pika)
if verify_import "$SCRIPT_DIR/DWHAI_extractor" "pika"; then
    print_success "   ✅ Extractor: pika available"
else
    print_error "   ❌ Extractor: pika NOT available"
fi

# Verify Data Persistence (psycopg2)
if verify_import "$SCRIPT_DIR/DWHAI_data_persistance" "psycopg2"; then
    print_success "   ✅ Data Persistence: psycopg2 available"
else
    print_error "   ❌ Data Persistence: psycopg2 NOT available"
fi

# Verify Email Ingestor uvicorn
if [ -f "$SCRIPT_DIR/DWHAI_email_ingestor/.venv/bin/uvicorn" ]; then
    print_success "   ✅ Email Ingestor: uvicorn available"
else
    print_error "   ❌ Email Ingestor: uvicorn NOT available"
fi

echo ""
print_info "Next steps:"
echo "   1. Run: ./start_services_123.sh"
echo "   2. Check status: ./check_service_123.sh"
echo "============================================================"
