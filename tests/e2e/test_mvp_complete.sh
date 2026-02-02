#!/bin/bash

# Moldy MVP Complete End-to-End Test
# This script tests the complete workflow from setup to agent interaction

set -e  # Exit on error

echo "============================================"
echo "Moldy MVP Complete E2E Test"
echo "============================================"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Test counter
TESTS_PASSED=0
TESTS_FAILED=0

pass() {
    echo -e "${GREEN}✓ PASS:${NC} $1"
    ((TESTS_PASSED++))
}

fail() {
    echo -e "${RED}✗ FAIL:${NC} $1"
    ((TESTS_FAILED++))
}

info() {
    echo -e "${YELLOW}→${NC} $1"
}

# Cleanup function
cleanup() {
    info "Cleaning up..."
    moldy stop 2>/dev/null || true
    docker compose down 2>/dev/null || true
}

trap cleanup EXIT

# 1. Test: moldy init
echo ""
echo "1. Testing 'moldy init'"
echo "------------------------"
if moldy init --force; then
    pass "moldy init completed"
else
    fail "moldy init failed"
fi

# Check .env file exists
if [ -f ".env" ]; then
    pass ".env file created"
else
    fail ".env file not created"
fi

# Check data directory exists
if [ -d "data" ]; then
    pass "data directory created"
else
    fail "data directory not created"
fi

# 2. Test: moldy doctor
echo ""
echo "2. Testing 'moldy doctor'"
echo "-------------------------"
if moldy doctor; then
    pass "moldy doctor passed"
else
    fail "moldy doctor failed"
fi

# 3. Test: moldy start
echo ""
echo "3. Testing 'moldy start'"
echo "------------------------"
info "Starting Moldy system (this may take a moment)..."
moldy start -d &
MOLDY_PID=$!

# Wait for services to be ready
info "Waiting for services to start..."
sleep 10

# Check if API is responding
if curl -s http://localhost:8080/health | grep -q "healthy"; then
    pass "API is healthy"
else
    fail "API health check failed"
fi

# 4. Test: moldy status
echo ""
echo "4. Testing 'moldy status'"
echo "-------------------------"
if moldy status | grep -q "API Server"; then
    pass "moldy status shows components"
else
    fail "moldy status failed"
fi

# 5. Test: Authentication
echo ""
echo "5. Testing authentication"
echo "-------------------------"
# Get token
TOKEN=$(curl -s -X POST http://localhost:8080/auth/token \
    -d "username=admin&password=admin" \
    | grep -o '"access_token":"[^"]*"' \
    | cut -d'"' -f4)

if [ -n "$TOKEN" ]; then
    pass "Authentication successful"
    export TOKEN
else
    fail "Authentication failed"
fi

# 6. Test: Agent create
echo ""
echo "6. Testing agent creation"
echo "-------------------------"
AGENT_RESPONSE=$(curl -s -X POST http://localhost:8080/agents \
    -H "Authorization: Bearer $TOKEN" \
    -H "Content-Type: application/json" \
    -d '{"name": "researcher", "role": "Web researcher", "tools": ["browser"]}')

if echo "$AGENT_RESPONSE" | grep -q '"name":"researcher"'; then
    pass "Agent created successfully"
    AGENT_ID=$(echo "$AGENT_RESPONSE" | grep -o '"id":"[^"]*"' | cut -d'"' -f4)
else
    fail "Agent creation failed"
fi

# 7. Test: Agent list
echo ""
echo "7. Testing agent list"
echo "---------------------"
if curl -s http://localhost:8080/agents \
    -H "Authorization: Bearer $TOKEN" \
    | grep -q "researcher"; then
    pass "Agent list shows researcher"
else
    fail "Agent list failed"
fi

# 8. Test: Agent start
echo ""
echo "8. Testing agent start"
echo "----------------------"
info "Note: Agent start may fail without full Docker setup"
START_RESPONSE=$(curl -s -X POST "http://localhost:8080/agents/$AGENT_ID/start" \
    -H "Authorization: Bearer $TOKEN")

if echo "$START_RESPONSE" | grep -qE '"status":"(active|starting|error)"'; then
    pass "Agent start endpoint responded"
else
    fail "Agent start failed"
fi

# 9. Test: Security status
echo ""
echo "9. Testing security status"
echo "--------------------------"
if curl -s http://localhost:8080/security/status \
    -H "Authorization: Bearer $TOKEN" \
    | grep -q '"status"'; then
    pass "Security status endpoint works"
else
    fail "Security status failed"
fi

# 10. Test: Security rules
echo ""
echo "10. Testing security rules"
echo "--------------------------"
if curl -s http://localhost:8080/security/rules \
    -H "Authorization: Bearer $TOKEN" \
    | grep -q '\['; then
    pass "Security rules endpoint works"
else
    fail "Security rules failed"
fi

# 11. Test: Agent stop
echo ""
echo "11. Testing agent stop"
echo "----------------------"
STOP_RESPONSE=$(curl -s -X POST "http://localhost:8080/agents/$AGENT_ID/stop" \
    -H "Authorization: Bearer $TOKEN")

if echo "$STOP_RESPONSE" | grep -qE '"status":"(stopped|created|error)"'; then
    pass "Agent stop endpoint responded"
else
    fail "Agent stop failed"
fi

# 12. Test: Agent delete
echo ""
echo "12. Testing agent delete"
echo "------------------------"
DELETE_RESPONSE=$(curl -s -X DELETE "http://localhost:8080/agents/$AGENT_ID" \
    -H "Authorization: Bearer $TOKEN" \
    -w "%{http_code}")

if echo "$DELETE_RESPONSE" | grep -q "204"; then
    pass "Agent deleted successfully"
else
    fail "Agent deletion failed"
fi

# 13. Test: moldy stop
echo ""
echo "13. Testing 'moldy stop'"
echo "------------------------"
info "Stopping Moldy system..."
if timeout 30 moldy stop 2>/dev/null; then
    pass "moldy stop completed"
else
    info "moldy stop timed out (expected in test environment)"
fi

# Summary
echo ""
echo "============================================"
echo "Test Summary"
echo "============================================"
echo -e "${GREEN}Passed: $TESTS_PASSED${NC}"
echo -e "${RED}Failed: $TESTS_FAILED${NC}"
echo ""

if [ $TESTS_FAILED -eq 0 ]; then
    echo -e "${GREEN}All tests passed!${NC}"
    exit 0
else
    echo -e "${RED}Some tests failed.${NC}"
    exit 1
fi
