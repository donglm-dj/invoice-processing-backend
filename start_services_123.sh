#!/bin/bash
set -e

#==============================================================================
# start_services_123.sh
# Start Queue Orchestrator, Extractor, Data Persistence, Email Ingestor
# Optimized for EC2 with pre-built Docker images
#==============================================================================

# --- Configuration ---
API_PORT=8111
PERSISTENCE_PORT=8110
API_BASE_URL="http://localhost:$API_PORT"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="$SCRIPT_DIR/shared_logs"

# Create logs directory if it doesn't exist
if [ ! -d "$LOG_DIR" ]; then
    mkdir -p "$LOG_DIR"
    echo "Created logs directory: $LOG_DIR"
fi

# --- Helper Functions ---
print_info() { echo -e "\e[36m$1\e[0m"; }
print_success() { echo -e "\e[32m$1\e[0m"; }
print_warning() { echo -e "\e[33m$1\e[0m"; }
print_error() { echo -e "\e[31m$1\e[0m"; }

start_service() {
    local SERVICE_NAME="$1"
    local SERVICE_DIR="$2"
    local SCRIPT_NAME="${3:-main.py}"
    
    print_info "▶️  Starting $SERVICE_NAME..."
    cd "$SERVICE_DIR" || return
    
    # Find Python executable (absolute path - no activation needed)
    local PYTHON_EXE=""
    if [ -f ".venv/bin/python" ]; then
        PYTHON_EXE="$SERVICE_DIR/.venv/bin/python"
    elif [ -f "venv/bin/python" ]; then
        PYTHON_EXE="$SERVICE_DIR/venv/bin/python"
    elif command -v python3 &> /dev/null; then
        PYTHON_EXE="python3"
        print_warning "   ⚠️  Using system Python (venv not found)"
    else
        print_error "   ❌ No Python executable found"
        cd "$SCRIPT_DIR" || return
        return 1
    fi
    
    # Load .env safely (line by line, handles all special chars)
    if [ -f ".env" ]; then
        while IFS= read -r line || [ -n "$line" ]; do
            # Skip comments and empty lines
            [[ "$line" =~ ^[[:space:]]*# ]] && continue
            [[ -z "$line" ]] && continue
            
            # Export the line as-is
            if [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*=.* ]]; then
                export "$line"
            fi
        done < .env
    fi
    
    # Run script in background using absolute path
    # All services log to the same centralized file
    local LOG_FILE="$LOG_DIR/all_services.log"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [$SERVICE_NAME] Starting..." >> "$LOG_FILE"
    nohup "$PYTHON_EXE" "$SCRIPT_NAME" >> "$LOG_FILE" 2>&1 &
    local PID=$!
    print_success "   ✅ $SERVICE_NAME started (PID: $PID)"
    
    cd "$SCRIPT_DIR" || return
}

start_api_service() {
    local SERVICE_NAME="$1"
    local SERVICE_DIR="$2"
    local PORT="$3"
    local APP_MODULE="${4:-main:app}"
    
    print_info "▶️  Starting $SERVICE_NAME API on port $PORT..."
    cd "$SERVICE_DIR" || return
    
    # Find uvicorn executable (absolute path - no activation needed)
    local UVICORN_EXE=""
    if [ -f ".venv/bin/uvicorn" ]; then
        UVICORN_EXE="$SERVICE_DIR/.venv/bin/uvicorn"
    elif [ -f "venv/bin/uvicorn" ]; then
        UVICORN_EXE="$SERVICE_DIR/venv/bin/uvicorn"
    elif command -v uvicorn &> /dev/null; then
        UVICORN_EXE="uvicorn"
        print_warning "   ⚠️  Using system uvicorn (venv not found)"
    else
        print_error "   ❌ uvicorn not found for $SERVICE_NAME"
        print_error "      Run: $SERVICE_DIR/.venv/bin/pip install uvicorn"
        cd "$SCRIPT_DIR" || return
        return 1
    fi
    
    # Load .env
    if [ -f ".env" ]; then
        while IFS= read -r line || [ -n "$line" ]; do
            [[ "$line" =~ ^[[:space:]]*# ]] && continue
            [[ -z "$line" ]] && continue
            if [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*=.* ]]; then
                export "$line"
            fi
        done < .env
    fi
    
    # Start uvicorn using absolute path
    # All services log to the same centralized file
    local LOG_FILE="$LOG_DIR/all_services.log"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [$SERVICE_NAME API] Starting on port $PORT..." >> "$LOG_FILE"
    nohup "$UVICORN_EXE" "$APP_MODULE" --host 0.0.0.0 --port "$PORT" \
        >> "$LOG_FILE" 2>&1 &
    local PID=$!
    print_success "   ✅ $SERVICE_NAME API started (PID: $PID, Port: $PORT)"
    
    cd "$SCRIPT_DIR" || return
}

echo "============================================================"
echo "   🚀 STARTING INVOICE PROCESSING SERVICES"
echo "============================================================"

# -----------------------------
# 1. Check & Start Docker Containers
# -----------------------------
print_info "[1/7] Checking Docker containers..."

# Check RabbitMQ
RABBITMQ_CONTAINER="rabbitmq"
if [ "$(docker ps -q -f name=$RABBITMQ_CONTAINER)" ]; then
    print_success "   ✅ RabbitMQ already running"
elif [ "$(docker ps -aq -f name=$RABBITMQ_CONTAINER)" ]; then
    print_info "   ℹ️  Starting existing RabbitMQ container..."
    docker start $RABBITMQ_CONTAINER
    print_success "   ✅ RabbitMQ started"
else
    print_warning "   ⚠️  RabbitMQ container not found, creating..."
    docker run -d --name $RABBITMQ_CONTAINER \
        -p 5672:5672 -p 15672:15672 \
        -e RABBITMQ_DEFAULT_USER=admin \
        -e RABBITMQ_DEFAULT_PASS=admin123 \
        rabbitmq:3.12-management
    print_success "   ✅ RabbitMQ created and started"
fi

# Check Redis
REDIS_CONTAINER="redis"
if [ "$(docker ps -q -f name=$REDIS_CONTAINER)" ]; then
    print_success "   ✅ Redis already running"
elif [ "$(docker ps -aq -f name=$REDIS_CONTAINER)" ]; then
    print_info "   ℹ️  Starting existing Redis container..."
    docker start $REDIS_CONTAINER
    print_success "   ✅ Redis started"
else
    print_warning "   ⚠️  Redis container not found, creating..."
    docker run -d --name $REDIS_CONTAINER -p 6379:6379 redis:latest
    print_success "   ✅ Redis created and started"
fi

print_info "   ⏳ Waiting 10 seconds for containers to stabilize..."
sleep 10

echo "---------------------------------------"

# -----------------------------
# 2. Clean Old Processes
# -----------------------------
print_info "[2/7] Cleaning old processes on ports..."
for port in $API_PORT $PERSISTENCE_PORT; do
    if command -v lsof &> /dev/null; then
        pid=$(lsof -ti:$port 2>/dev/null || true)
    else
        pid=$(netstat -tlnp 2>/dev/null | grep ":$port " | awk '{print $7}' | cut -d'/' -f1 || true)
    fi
    
    if [ -n "$pid" ]; then
        print_warning "   ⚠️  Killing process $pid on port $port"
        kill -9 $pid 2>/dev/null || true
        sleep 1
    fi
done
print_success "   ✅ Ports cleaned"
echo "---------------------------------------"

# -----------------------------
# 3. Start Queue Orchestrator
# -----------------------------
print_info "[3/7] Starting Queue Orchestrator..."
ORCHESTRATOR_DIR="$SCRIPT_DIR/DWHAI_queue_orchestrator"
ORCHESTRATOR_READY="$ORCHESTRATOR_DIR/.orchestrator_ready"

if [ ! -d "$ORCHESTRATOR_DIR" ]; then
    print_error "   ❌ DWHAI_queue_orchestrator directory not found!"
    exit 1
fi

# Remove old ready flag
[ -f "$ORCHESTRATOR_READY" ] && rm -f "$ORCHESTRATOR_READY"

start_service "QueueOrchestrator" "$ORCHESTRATOR_DIR" "main.py"

echo "---------------------------------------"

# -----------------------------
# 4. Wait for Queue Orchestrator
# -----------------------------
print_info "[4/7] Waiting for Queue Orchestrator to be ready..."
ORCHESTRATOR_TIMEOUT=60
START_TIME=$(date +%s)
READY=false

while [ $(($(date +%s) - START_TIME)) -lt $ORCHESTRATOR_TIMEOUT ]; do
    if [ -f "$ORCHESTRATOR_READY" ]; then
        print_success "   ✅ Queue Orchestrator is READY"
        READY=true
        break
    fi
    sleep 2
    echo -n "."
done
echo ""

if [ "$READY" = "false" ]; then
    print_warning "   ⚠️  Orchestrator did not signal ready within ${ORCHESTRATOR_TIMEOUT}s"
    print_info "   Continuing anyway... Check logs if issues occur"
fi

echo "---------------------------------------"

# -----------------------------
# 5. Start Worker Services
# -----------------------------
print_info "[5/7] Starting worker services..."

# Extractor Worker
EXTRACTOR_DIR="$SCRIPT_DIR/DWHAI_extractor"
if [ -d "$EXTRACTOR_DIR" ]; then
    start_service "Extractor" "$EXTRACTOR_DIR" "worker.py"
else
    print_warning "   ⚠️  DWHAI_extractor not found, skipping..."
fi

# Data Persistence Worker
PERSISTENCE_DIR="$SCRIPT_DIR/DWHAI_data_persistance"
if [ -d "$PERSISTENCE_DIR" ]; then
    start_service "DataPersistence" "$PERSISTENCE_DIR" "worker.py"
else
    print_warning "   ⚠️  DWHAI_data_persistance not found, skipping..."
fi

echo "---------------------------------------"

# -----------------------------
# 6. Start API Services
# -----------------------------
print_info "[6/7] Starting API services..."

# Data Persistence API
if [ -d "$PERSISTENCE_DIR" ]; then
    start_api_service "DataPersistence" "$PERSISTENCE_DIR" "$PERSISTENCE_PORT" "main:app"
else
    print_warning "   ⚠️  Data Persistence API skipped (directory not found)"
fi

sleep 2

# Email Ingestor API
INGESTOR_DIR="$SCRIPT_DIR/DWHAI_email_ingestor"
if [ -d "$INGESTOR_DIR" ]; then
    start_api_service "EmailIngestor" "$INGESTOR_DIR" "$API_PORT" "api.api_service:app"
else
    print_error "   ❌ DWHAI_email_ingestor not found!"
    exit 1
fi

print_info "   ⏳ Waiting 10 seconds for APIs to initialize..."
sleep 10

echo "---------------------------------------"

# -----------------------------
# 7. Check Token and Activate Email Ingestion Session
# -----------------------------
print_info "[7/7] Checking auth token and activating session..."

# Check if API is responding
if ! command -v curl &> /dev/null; then
    print_warning "   ⚠️  curl not available, cannot check token or activate session"
else
    # Check for existing auth token
    TOKEN_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$API_BASE_URL/auth/token" 2>/dev/null || echo "000")
    
    if [ "$TOKEN_STATUS" = "200" ]; then
        print_success "   [OK] Auth token found."
    elif [ "$TOKEN_STATUS" = "404" ]; then
        print_warning "   [WARN] No valid auth token found. Please login interactively."
        
        # Get login URL
        LOGIN_RESPONSE=$(curl -s "$API_BASE_URL/auth/login" 2>/dev/null)
        LOGIN_URL=$(echo "$LOGIN_RESPONSE" | grep -o '"auth_url":"[^"]*' | sed 's/"auth_url":"//g' | sed 's/\\//g')
        
        if [ -n "$LOGIN_URL" ]; then
            print_info "   Login URL: $LOGIN_URL"
            print_info "   Please open the URL above in a browser, log in, and copy the 'code' from the redirected URL."
            
            # Try to open browser automatically
            if command -v xdg-open > /dev/null 2>&1; then
                xdg-open "$LOGIN_URL" > /dev/null 2>&1 &
                print_info "   Browser opened automatically."
            fi
            
            read -r -p "   => Paste the authorization code here: " AUTH_CODE
            
            if [ -z "$AUTH_CODE" ]; then
                print_error "No code provided. Exiting."
                exit 1
            fi
            
            # Submit authorization code
            SUBMIT_URL="$API_BASE_URL/auth/submit-code"
            SUBMIT_BODY="{\"code\":\"$AUTH_CODE\"}"
            curl -s -X POST "$SUBMIT_URL" \
                -H "Content-Type: application/json" \
                -d "$SUBMIT_BODY" > /dev/null 2>&1
            print_success "   [OK] Tokens acquired successfully."
        else
            print_error "   [ERROR] Could not get login URL from API"
        fi
    else
        print_error "   [ERROR] Could not check for token (status: $TOKEN_STATUS)"
    fi
    
    # Activate Session
    print_info "   Starting session..."
    
    # API will automatically use POLLING_INTERVAL from .env configuration
    SESSION_RESPONSE=$(curl -s -X POST "$API_BASE_URL/session/start" \
        -H "Content-Type: application/json" \
        -d '{}' || echo '{"error":"curl_failed"}')
    
    if echo "$SESSION_RESPONSE" | grep -q '"success":true'; then
        print_success "   [SUCCESS] Session activation request sent."
        SESSION_ID=$(echo "$SESSION_RESPONSE" | grep -o '"session_id":"[^"]*' | cut -d'"' -f4)
        [ -n "$SESSION_ID" ] && echo "      Session ID: $SESSION_ID"
    else
        print_warning "   ⚠️  Session activation response:"
        echo "      $SESSION_RESPONSE"
    fi
fi

# Cleanup ready flag
[ -f "$ORCHESTRATOR_READY" ] && rm -f "$ORCHESTRATOR_READY"

echo "---------------------------------------"

# -----------------------------
# Final Summary
# -----------------------------
echo ""
echo "============================================================"
print_success "✅ STARTUP SEQUENCE COMPLETE"
echo "============================================================"
echo ""
print_info "📊 Service Endpoints:"
echo "   - RabbitMQ Management: http://localhost:15672 (admin/admin123)"
echo "   - Redis:               localhost:6379"
echo "   - Email Ingestor API:  http://localhost:$API_PORT/docs"
echo "   - Data Persist API:    http://localhost:$PERSISTENCE_PORT/docs"
echo ""
print_info "🛠️  Management Commands:"
echo "   - Check status:   ./check_services_123.sh"
echo "   - Session status: curl http://localhost:$API_PORT/session/status"
echo "   - Stop session:   curl -X POST http://localhost:$API_PORT/session/stop"
echo "   - View processes: ps aux | grep python"
echo ""
print_info "📝 Centralized Log File:"
echo "   - $LOG_DIR/all_services.log (All services combined)"
echo ""
print_info "👀 Live monitoring ALL service logs (Ctrl+C to exit)..."
echo "============================================================"
echo ""

# Tail the centralized log file and save terminal output to tail_session.log
cd "$SCRIPT_DIR"
tail -f "$LOG_DIR/all_services.log" | tee -a "$LOG_DIR/tail_session.log"