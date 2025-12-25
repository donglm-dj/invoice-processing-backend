#!/bin/bash

#==============================================================================
# check_services_123.sh
# Check status of Queue Orchestrator, Extractor, Data Persistence, Email Ingestor
#==============================================================================

# --- Helper Functions ---
print_info() { echo -e "\e[36m$1\e[0m"; }
print_success() { echo -e "\e[32m$1\e[0m"; }
print_warning() { echo -e "\e[33m$1\e[0m"; }
print_error() { echo -e "\e[31m$1\e[0m"; }

echo "======================================="
echo " 🔍 CHECKING SERVICES STATUS"
echo "======================================="

# -----------------------------
# 1. Check Docker Containers
# -----------------------------
print_info "[1] Docker Containers:"
echo ""

# Check RabbitMQ
RABBITMQ_CONTAINER="rabbitmq"
if [ "$(docker ps -q -f name=$RABBITMQ_CONTAINER)" ]; then
    print_success "   ✅ RabbitMQ: RUNNING"
    docker ps --filter name=$RABBITMQ_CONTAINER --format "      Container ID: {{.ID}}\n      Ports: {{.Ports}}\n      Status: {{.Status}}"
elif [ "$(docker ps -aq -f name=$RABBITMQ_CONTAINER)" ]; then
    print_warning "   ⚠️  RabbitMQ: STOPPED (container exists)"
else
    print_error "   ❌ RabbitMQ: NOT FOUND"
fi

echo ""

# Check Redis
REDIS_CONTAINER="redis"
if [ "$(docker ps -q -f name=$REDIS_CONTAINER)" ]; then
    print_success "   ✅ Redis: RUNNING"
    docker ps --filter name=$REDIS_CONTAINER --format "      Container ID: {{.ID}}\n      Ports: {{.Ports}}\n      Status: {{.Status}}"
elif [ "$(docker ps -aq -f name=$REDIS_CONTAINER)" ]; then
    print_warning "   ⚠️  Redis: STOPPED (container exists)"
else
    print_error "   ❌ Redis: NOT FOUND"
fi

echo ""
echo "---------------------------------------"

# -----------------------------
# 2. Check Python Services
# -----------------------------
print_info "[2] Python Services:"
echo ""

# Queue Orchestrator
ORCHESTRATOR_PROC=$(ps aux | grep '[p]ython.*main\.py' | grep DWHAI_queue_orchestrator | grep -v grep)
if [ -n "$ORCHESTRATOR_PROC" ]; then
    print_success "   ✅ Queue Orchestrator: RUNNING"
    echo "$ORCHESTRATOR_PROC" | awk '{printf "      PID: %-8s CPU: %-6s MEM: %-6s CMD: %s\n", $2, $3"%", $4"%", substr($0, index($0,$11))}'
else
    print_error "   ❌ Queue Orchestrator: NOT RUNNING"
fi

echo ""

# Extractor Worker
EXTRACTOR_PROC=$(ps aux | grep '[p]ython.*worker\.py' | grep DWHAI_extractor | grep -v grep)
if [ -n "$EXTRACTOR_PROC" ]; then
    print_success "   ✅ Extractor Worker: RUNNING"
    echo "$EXTRACTOR_PROC" | awk '{printf "      PID: %-8s CPU: %-6s MEM: %-6s CMD: %s\n", $2, $3"%", $4"%", substr($0, index($0,$11))}'
else
    print_error "   ❌ Extractor Worker: NOT RUNNING"
fi

echo ""

# Data Persistence Worker
PERSISTENCE_WORKER=$(ps aux | grep '[p]ython.*worker\.py' | grep DWHAI_data_persistance | grep -v grep | grep -v uvicorn)
if [ -n "$PERSISTENCE_WORKER" ]; then
    print_success "   ✅ Data Persistence Worker: RUNNING"
    echo "$PERSISTENCE_WORKER" | awk '{printf "      PID: %-8s CPU: %-6s MEM: %-6s CMD: %s\n", $2, $3"%", $4"%", substr($0, index($0,$11))}'
else
    print_error "   ❌ Data Persistence Worker: NOT RUNNING"
fi

echo ""
echo "---------------------------------------"

# -----------------------------
# 3. Check API Services (uvicorn)
# -----------------------------
print_info "[3] API Services (Uvicorn):"
echo ""

# Data Persistence API (port 8110)
PERSISTENCE_API=$(ps aux | grep '[u]vicorn.*main:app.*8110')
if [ -n "$PERSISTENCE_API" ]; then
    print_success "   ✅ Data Persistence API: RUNNING on port 8110"
    echo "$PERSISTENCE_API" | awk '{printf "      PID: %-8s CPU: %-6s MEM: %-6s CMD: %s\n", $2, $3"%", $4"%", substr($0, index($0,$11))}'
else
    print_error "   ❌ Data Persistence API: NOT RUNNING"
fi

echo ""

# Email Ingestor API (port 8111)
INGESTOR_API=$(ps aux | grep '[u]vicorn.*api.api_service:app.*8111')
if [ -n "$INGESTOR_API" ]; then
    print_success "   ✅ Email Ingestor API: RUNNING on port 8111"
    echo "$INGESTOR_API" | awk '{printf "      PID: %-8s CPU: %-6s MEM: %-6s CMD: %s\n", $2, $3"%", $4"%", substr($0, index($0,$11))}'
else
    print_error "   ❌ Email Ingestor API: NOT RUNNING"
fi

echo ""
echo "---------------------------------------"

# -----------------------------
# 4. Check Ports
# -----------------------------
print_info "[4] Ports Status:"
echo ""

check_port() {
    local PORT=$1
    local SERVICE=$2
    
    if command -v lsof &> /dev/null; then
        PID=$(lsof -ti:$PORT 2>/dev/null)
    else
        PID=$(netstat -tlnp 2>/dev/null | grep ":$PORT " | awk '{print $7}' | cut -d'/' -f1)
    fi
    
    if [ -n "$PID" ]; then
        PROCESS=$(ps -p $PID -o cmd --no-headers 2>/dev/null | cut -c1-80)
        print_success "   ✅ Port $PORT ($SERVICE): IN USE by PID $PID"
        echo "      → $PROCESS"
    else
        print_error "   ❌ Port $PORT ($SERVICE): NOT IN USE"
    fi
}

check_port 5672 "RabbitMQ AMQP"
check_port 15672 "RabbitMQ Mgmt"
check_port 6379 "Redis"
check_port 8110 "Data Persistence API"
check_port 8111 "Email Ingestor API"

echo ""
echo "---------------------------------------"

# -----------------------------
# 5. API Health Checks
# -----------------------------
print_info "[5] API Health Checks:"
echo ""

# Check Data Persistence API
if command -v curl &> /dev/null; then
    STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8110/health 2>/dev/null || echo "000")
    if [ "$STATUS" = "200" ]; then
        print_success "   ✅ Data Persistence API: HEALTHY (HTTP $STATUS)"
    elif [ "$STATUS" = "000" ]; then
        print_error "   ❌ Data Persistence API: UNREACHABLE"
    else
        print_warning "   ⚠️  Data Persistence API: UNHEALTHY (HTTP $STATUS)"
    fi
else
    print_warning "   ⚠️  curl not available, skipping health check"
fi

# Check Email Ingestor API
if command -v curl &> /dev/null; then
    STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8111/health 2>/dev/null || echo "000")
    if [ "$STATUS" = "200" ]; then
        print_success "   ✅ Email Ingestor API: HEALTHY (HTTP $STATUS)"
        
        # Get session status
        SESSION=$(curl -s http://localhost:8111/session/status 2>/dev/null)
        if [ -n "$SESSION" ]; then
            STATE=$(echo "$SESSION" | grep -o '"state":"[^"]*' | cut -d'"' -f4)
            [ -n "$STATE" ] && echo "      Session State: $STATE"
        fi
    elif [ "$STATUS" = "000" ]; then
        print_error "   ❌ Email Ingestor API: UNREACHABLE"
    else
        print_warning "   ⚠️  Email Ingestor API: UNHEALTHY (HTTP $STATUS)"
    fi
else
    print_warning "   ⚠️  curl not available, skipping health check"
fi

echo ""
echo "---------------------------------------"

# -----------------------------
# 6. Summary
# -----------------------------
RABBITMQ_STATUS="❌"
REDIS_STATUS="❌"
ORCHESTRATOR_STATUS="❌"
EXTRACTOR_STATUS="❌"
PERSISTENCE_WORKER_STATUS="❌"
PERSISTENCE_API_STATUS="❌"
INGESTOR_API_STATUS="❌"

[ "$(docker ps -q -f name=$RABBITMQ_CONTAINER)" ] && RABBITMQ_STATUS="✅"
[ "$(docker ps -q -f name=$REDIS_CONTAINER)" ] && REDIS_STATUS="✅"
[ -n "$(ps aux | grep '[p]ython.*main\.py' | grep DWHAI_queue_orchestrator | grep -v grep)" ] && ORCHESTRATOR_STATUS="✅"
[ -n "$(ps aux | grep '[p]ython.*worker\.py' | grep DWHAI_extractor | grep -v grep)" ] && EXTRACTOR_STATUS="✅"
[ -n "$(ps aux | grep '[p]ython.*worker\.py' | grep DWHAI_data_persistance | grep -v grep | grep -v uvicorn)" ] && PERSISTENCE_WORKER_STATUS="✅"
[ -n "$(ps aux | grep '[u]vicorn.*main:app.*8110')" ] && PERSISTENCE_API_STATUS="✅"
[ -n "$(ps aux | grep '[u]vicorn.*api.api_service:app.*8111')" ] && INGESTOR_API_STATUS="✅"

print_info "[6] Summary:"
echo ""
echo "   $RABBITMQ_STATUS RabbitMQ Container"
echo "   $REDIS_STATUS Redis Container"
echo "   $ORCHESTRATOR_STATUS Queue Orchestrator"
echo "   $EXTRACTOR_STATUS Extractor Worker"
echo "   $PERSISTENCE_WORKER_STATUS Data Persistence Worker"
echo "   $PERSISTENCE_API_STATUS Data Persistence API"
echo "   $INGESTOR_API_STATUS Email Ingestor API"
echo ""

# Count running services
TOTAL=7
RUNNING=$(echo "$RABBITMQ_STATUS $REDIS_STATUS $ORCHESTRATOR_STATUS $EXTRACTOR_STATUS $PERSISTENCE_WORKER_STATUS $PERSISTENCE_API_STATUS $INGESTOR_API_STATUS" | grep -o "✅" | wc -l)

if [ "$RUNNING" -eq "$TOTAL" ]; then
    print_success "   ✅ All services running ($RUNNING/$TOTAL)"
elif [ "$RUNNING" -eq 0 ]; then
    print_error "   ❌ No services running (0/$TOTAL)"
else
    print_warning "   ⚠️  Partial system running ($RUNNING/$TOTAL)"
fi

echo "======================================="
