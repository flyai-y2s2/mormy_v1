"""mormi_engine — 패키지 로드 시 레포 루트 .env 를 먼저 환경변수로 주입한다.

(content.py 의 MORMI_CONTENT, llm.py 의 ANTHROPIC_API_KEY·MORMI_MOCK 이
어떤 임포트 순서에서도 .env 값을 보도록 여기서 가장 먼저 로드한다.)
"""
import os
from pathlib import Path


def _load_dotenv():
    p = Path(__file__).parent.parent / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()
