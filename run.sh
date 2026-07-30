#!/usr/bin/env bash
cd "$(dirname "$0")"
echo "모르미: http://127.0.0.1:8000"
python3 -m uvicorn app.main:app --port 8000
