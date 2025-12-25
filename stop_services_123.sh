#!/bin/bash

#==============================================================================
# stop_services_123.sh
# Stop Queue Orchestrator, Extractor, Data Persistence, Email Ingestor
#==============================================================================

# --- Helper Functions ---
print_info() { echo -e "\e[36m$1\e[0m"; }
print_success() { echo -e "\e[32m$1\e[0m"; }
print_warning() { echo -e "\e[33m$1\e[0m"; }
print_error() { echo -e "\e[31m$1\e[0m"; }

echo "============================================================"
echo "   🛑 STOPPING INVOICE PROCESSING SERVICES"
echo "============================================================"

# -----------------------------
# 1. Stop API Services (by Port)
# -----------------------------
print_info "[1/4] Stopping API Services..."

PORTS="8110 8111"
for port in $PORTS; do
    if command -v lsof &> /dev/null; then
        pid=$(lsof -ti:$port 2>/dev/null || true)
    else
        pid=$(netstat -tlnp 2>/dev/null | grep ":$port " | awk '{print $7}' | cut -d'/' -f1 || true)
    fi
    
    if [ -n "$pid" ]; then
        print_warning "   ⚠️  Killing process $pid on port $port"
        kill -9 $pid 2>/dev/null || true
        print_success "   ✅ Port $port freed"
    else
        print_info "   ℹ️  Port $port is already free"
    fi
done

echo "---------------------------------------"

# -----------------------------
# 2. Stop Worker Services (by Pattern)
# -----------------------------
print_info "[2/4] Stopping Worker Services..."

# Function to kill by pattern
kill_by_pattern() {
    local NAME="$1"
    local DIR_NAME="$2"
    local SCRIPT_NAME="$3"
    
    print_info "   🔎 Checking for $NAME..."
    
    # Find PIDs that match both the directory name and the script name
    # We use ps aux and grep to be more robust than pgrep -f with complex patterns
    PIDS=$(ps aux | grep "$DIR_NAME" | grep "$SCRIPT_NAME" | grep -v grep | awk '{print $2}')
    
    if [ -n "$PIDS" ]; then
        for pid in $PIDS; do
            print_warning "   ⚠️  Stopping $NAME (PID: $pid)..."
            kill -15 $pid 2>/dev/null || true
        done
        
        # Wait for graceful shutdown
        sleep 2
        
        # Check if any are still running and force kill
        PIDS_REMAINING=$(ps aux | grep "$DIR_NAME" | grep "$SCRIPT_NAME" | grep -v grep | awk '{print $2}')
        if [ -n "$PIDS_REMAINING" ]; then
            for pid in $PIDS_REMAINING; do
                print_warning "      Force killing $pid..."
                kill -9 $pid 2>/dev/null || true
            done
        fi
        print_success "   ✅ $NAME stopped"
    else
        print_info "   ℹ️  $NAME not running"
    fi
}

# Stop Queue Orchestrator
kill_by_pattern "Queue Orchestrator" "DWHAI_queue_orchestrator" "main.py"

# Stop Extractor Worker
kill_by_pattern "Extractor Worker" "DWHAI_extractor" "worker.py"

# Stop Data Persistence Worker
kill_by_pattern "Data Persistence Worker" "DWHAI_data_persistance" "worker.py"

echo "---------------------------------------"

# -----------------------------
# 3. Docker Containers (Optional)
# -----------------------------
print_info "[3/4] Docker Containers..."

RABBITMQ_CONTAINER="rabbitmq"
REDIS_CONTAINER="redis"

if [ -n "$1" ] && [ "$1" == "--all" ]; then
    STOP_DOCKER=true
else
    STOP_DOCKER=false
fi

if [ "$STOP_DOCKER" = true ]; then
    print_warning "   Stopping Docker containers (requested via --all)..."
    docker stop $RABBITMQ_CONTAINER 2>/dev/null && print_success "   ✅ RabbitMQ stopped"
    docker stop $REDIS_CONTAINER 2>/dev/null && print_success "   ✅ Redis stopped"
else
    print_info "   ℹ️  Skipping Docker containers (use --all to stop them)"
    if [ "$(docker ps -q -f name=$RABBITMQ_CONTAINER)" ]; then
        print_info "      - RabbitMQ is RUNNING"
    fi
    if [ "$(docker ps -q -f name=$REDIS_CONTAINER)" ]; then
        print_info "      - Redis is RUNNING"
    fi
fi

echo "---------------------------------------"

# -----------------------------
# 4. Cleanup
# -----------------------------
print_info "[4/4] Cleaning up temporary files..."

# Remove orchestrator ready flag if it exists
ORCHESTRATOR_READY="DWHAI_queue_orchestrator/.orchestrator_ready"
if [ -f "$ORCHESTRATOR_READY" ]; then
    rm -f "$ORCHESTRATOR_READY"
    print_success "   ✅ Removed .orchestrator_ready flag"
fi

echo ""
echo "============================================================"
print_success "✅ STOP SEQUENCE COMPLETE"
echo "============================================================"
