#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
echo ""
echo "설치 완료. .env 에 API 키를 넣고 ./run.sh 를 실행하세요."
