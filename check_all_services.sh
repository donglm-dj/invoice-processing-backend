#!/bin/bash

echo "======================================="
echo " CHECKING ALL RUNNING SERVICES"
echo "======================================="

# -----------------------------
# 1. Check Redis Docker
# -----------------------------
echo "[1] Redis Container:"
if [ "$(docker ps -q -f name=redis-container)" ]; then
    echo "✔ Status: RUNNING"
    docker ps --filter name=redis-container --format "   Container ID: {{.ID}}\n   Ports: {{.Ports}}\n   Status: {{.Status}}"
else
    echo "✘ Status: NOT RUNNING"
fi
echo "---------------------------------------"

# -----------------------------
# 2. Check Python FastAPI Services
# -----------------------------
echo "[2] FastAPI Services (Python main.py):"
echo ""

PYTHON_PROCESSES=$(ps aux | grep '[p]ython.*main.py')

if [ -z "$PYTHON_PROCESSES" ]; then
    echo "✘ No FastAPI services running"
else
    echo "$PYTHON_PROCESSES" | awk '{
        printf "   PID: %-8s CPU: %-6s MEM: %-6s START: %-8s CMD: %s\n", 
        $2, $3"%", $4"%", $9, substr($0, index($0,$11))
    }'
fi
echo ""
echo "---------------------------------------"

# -----------------------------
# 3. Detailed Process Tree
# -----------------------------
echo "[3] Process Tree (Python services):"
echo ""

PIDS=$(ps aux | grep '[p]ython.*main.py' | awk '{print $2}')

if [ -z "$PIDS" ]; then
    echo "✘ No processes found"
else
    for PID in $PIDS; do
        echo "   ┌─ PID: $PID"
        ps -p $PID -o pid,ppid,cmd,etime,stat --no-headers | awk '{
            printf "   │  Parent PID: %s\n", $2
            printf "   │  Running time: %s\n", $4
            printf "   │  Status: %s\n", $5
            printf "   │  Command: "
            for(i=3;i<=NF;i++) printf "%s ", $i
            printf "\n"
        }'
        
        # Show working directory
        if [ -d "/proc/$PID" ]; then
            CWD=$(readlink /proc/$PID/cwd 2>/dev/null)
            [ -n "$CWD" ] && echo "   │  Working dir: $CWD"
        fi
        
        # Show listening ports
        PORTS=$(netstat -tlnp 2>/dev/null | grep "$PID/" | awk '{print $4}' | cut -d: -f2 | sort -u | tr '\n' ',' | sed 's/,$//')
        [ -n "$PORTS" ] && echo "   │  Listening ports: $PORTS"
        
        echo "   └─"
    done
fi
echo ""
echo "---------------------------------------"

# -----------------------------
# 4. Check Ports in Use
# -----------------------------
echo "[4] Ports Used by Services:"
echo ""

# Common FastAPI ports
COMMON_PORTS="8000 8001 8002 8080 8081 6379"

for PORT in $COMMON_PORTS; do
    PID=$(lsof -ti:$PORT 2>/dev/null)
    if [ -n "$PID" ]; then
        PROCESS=$(ps -p $PID -o cmd --no-headers 2>/dev/null)
        echo "   Port $PORT: ✔ IN USE by PID $PID"
        echo "      → $PROCESS"
    fi
done
echo ""
echo "---------------------------------------"

# -----------------------------
# 5. Summary Count
# -----------------------------
REDIS_COUNT=$(docker ps -q -f name=redis-container | wc -l)
PYTHON_COUNT=$(ps aux | grep '[p]ython.*main.py' | wc -l)

echo "[Summary]"
echo "   Redis containers: $REDIS_COUNT"
echo "   Python services: $PYTHON_COUNT"
echo "======================================="
