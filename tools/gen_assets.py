# -*- coding: utf-8 -*-
"""Gemini 이미지 생성 파이프라인 — 모르미 소품 그림.

원칙: **움직임은 코드(SVG/JS), 그림 소재만 생성.**
생성된 이미지는 app/static/img/gen/ 에 저장되고, 프론트가 있으면 쓰고
없으면 SVG 폴백으로 그린다 — 이 스크립트가 실패해도 앱은 멀쩡해야 한다.

사용:
    python tools/gen_assets.py            # 전부 생성
    python tools/gen_assets.py finale-block   # 하나만

모델은 .env 의 GEMINI_IMAGE_MODEL 로 바꿀 수 있다 (기본 gemini-3-pro-image).
기존 모르미 그림(mormi-hero.png)을 스타일 참조로 넣어 화풍을 통일한다.
"""

from __future__ import annotations

import base64
import io
import os
import sys
from collections import deque
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "static" / "img" / "gen"
REF = ROOT / "app" / "static" / "img" / "mormi-hero.png"

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass

API_KEY = os.getenv("GEMINI_API_key") or os.getenv("GEMINI_API_KEY")
MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-3-pro-image")
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"

_STYLE = (
    "Children's picture-book illustration style matching the reference character: "
    "soft rounded shapes, thick gentle outlines, warm pastel colors, "
    "very cute and friendly, for ages 6-9. No text, no letters, no numbers."
)

# keyout=True 면 단색 배경(초록)을 요청하고 뒤에서 투명하게 걷어낸다.
ASSETS: dict[str, dict] = {
    "finale-block": {
        "prompt": (
            "A single cute wooden toy crate with a happy smiling face and small "
            "pink cheeks, rounded corners, warm honey-yellow wood. Front view, "
            "centered, square composition. Plain solid pure green background "
            "(#00FF00) filling the entire frame edge to edge. Flat lighting, "
            "no shadow, no floor, no reflection. " + _STYLE
        ),
        "keyout": True,
    },
    "book-friends": {
        "prompt": (
            "A small round cake cut into four equal slices on a picnic blanket, "
            "with two cute little animal friends (a bunny and a bear cub) sitting "
            "beside it looking happy. Soft cream background exactly #FFFBF0 "
            "filling the whole frame, gentle storybook scene, wide composition. "
            + _STYLE
        ),
        "keyout": False,
    },
}


def _ref_part() -> dict | None:
    if not REF.exists():
        return None
    return {"inline_data": {
        "mime_type": "image/png",
        "data": base64.b64encode(REF.read_bytes()).decode(),
    }}


def generate(name: str, spec: dict) -> bytes:
    parts: list[dict] = [{"text": spec["prompt"]}]
    ref = _ref_part()
    if ref:
        parts.append({"text": "Style reference character (match this art style):"})
        parts.append(ref)
    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }
    r = requests.post(URL, params={"key": API_KEY}, json=body, timeout=180)
    r.raise_for_status()
    data = r.json()
    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            blob = part.get("inlineData") or part.get("inline_data")
            if blob and blob.get("data"):
                return base64.b64decode(blob["data"])
    raise RuntimeError(f"{name}: 응답에 이미지가 없습니다 — {str(data)[:400]}")


def key_out_background(png: bytes, tol: int = 90) -> bytes:
    """가장자리에서 이어진 배경색만 투명하게 걷어낸다 (그림 속 같은 색은 남긴다)."""
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    w, h = im.size
    px = im.load()
    # 네 모서리 평균 = 배경색
    corners = [px[0, 0], px[w - 1, 0], px[0, h - 1], px[w - 1, h - 1]]
    bg = tuple(sum(c[i] for c in corners) // 4 for i in range(3))

    def is_bg(p):
        return sum((p[i] - bg[i]) ** 2 for i in range(3)) <= tol * tol

    seen = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        q.append((x, 0)); q.append((x, h - 1))
    for y in range(h):
        q.append((0, y)); q.append((w - 1, y))
    while q:
        x, y = q.popleft()
        if x < 0 or y < 0 or x >= w or y >= h or seen[y * w + x]:
            continue
        seen[y * w + x] = 1
        p = px[x, y]
        if not is_bg(p):
            continue
        px[x, y] = (p[0], p[1], p[2], 0)
        q.extend(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))

    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def main() -> None:
    if not API_KEY:
        sys.exit("GEMINI_API_key 가 .env 에 없습니다.")
    OUT.mkdir(parents=True, exist_ok=True)
    targets = sys.argv[1:] or list(ASSETS)
    for name in targets:
        spec = ASSETS.get(name)
        if not spec:
            print(f"skip: {name} (모르는 이름 — {', '.join(ASSETS)})")
            continue
        print(f"[{MODEL}] {name} 생성 중…")
        png = generate(name, spec)
        if spec.get("keyout"):
            png = key_out_background(png)
        path = OUT / f"{name}.png"
        path.write_bytes(png)
        print(f"  → {path.relative_to(ROOT)} ({len(png) // 1024} KB)")


if __name__ == "__main__":
    main()
