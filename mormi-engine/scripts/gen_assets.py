# -*- coding: utf-8 -*-
"""카페 이미지 에셋 생성 (CAFE_TODO 4절).

주의: 이 스크립트만 OpenAI 이미지 API를 쓴다 (Claude 는 이미지를 생성하지 않는다).
엔진의 나머지 전부는 Anthropic API 를 쓴다 — 섞지 말 것.

    export OPENAI_API_KEY=sk-...
    python scripts/gen_assets.py                 # 없는 것만 생성
    python scripts/gen_assets.py --only cake     # 일부만
    python scripts/gen_assets.py --print         # 프롬프트만 출력 (웹 UI 로 직접 생성할 때)

키가 없으면 자동으로 --print 모드로 떨어진다.
목록·스타일 가이드의 출처는 cafe/assets/README.md 이며, 둘은 같이 고쳐야 한다.
"""
import argparse
import base64
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mormi_engine  # noqa: F401,E402 — 임포트만으로 레포 루트 .env 를 환경변수에 주입한다

OUT = Path(__file__).resolve().parent.parent / "cafe" / "assets"

STYLE = (
    "부드러운 파스텔 색감, 두꺼운 둥근 외곽선, 아동용 그림책 삽화 스타일, "
    "납작한 2D 벡터 느낌, 그림자 최소화, 질감 없음. "
    "민트색(#5ec9b0) 로봇 캐릭터와 어울리는 따뜻한 크림색(#fdf8ef) 톤. "
    "흰 배경, 투명 PNG. 글자·숫자·문자를 절대 넣지 말 것."
)

ITEMS: dict[str, str] = {
    # 음료
    "americano": "투명한 유리컵에 담긴 검은 아이스 아메리카노, 정면",
    "lemonade": "레몬 조각과 빨대가 있는 연노란 레몬에이드 컵, 정면",
    "latte": "우유 거품이 있는 따뜻한 카페라떼 머그컵, 정면",
    "cocoa": "마시멜로가 올라간 진한 코코아 머그컵, 정면",
    "juice": "빨대가 꽂힌 주황색 오렌지주스 컵, 정면",
    "milktea": "연갈색 밀크티가 담긴 플라스틱 컵, 빨대, 정면",
    "smoothie": "분홍색 딸기 스무디, 위에 딸기 한 조각, 정면",
    # 디저트
    "cookie": "초코칩 쿠키 한 개, 위에서 살짝 비스듬히",
    "donut": "분홍 글레이즈에 스프링클을 뿌린 도넛 한 개",
    "macaron": "연보라색 마카롱 한 개, 옆면이 보이게",
    "bread": "소금빵 한 개, 버터가 살짝 녹은 모습",
    "cake": "딸기가 올라간 삼각형 조각 케이크, 접시 위",
    # 배경·소품 — 가변 정보(사람 수·가격)는 절대 굽지 않는다
    "bg-counter": ("아늑한 카페 내부, 가운데 주문 카운터 하나, 그 앞에 손님이 설 자리가 "
                   "좌우 두 줄로 비어 있는 구도. 사람은 그리지 말 것"),
    "bg-menu": "카페 벽에 걸린 빈 나무 메뉴판 틀, 내용은 비어 있음",
    "bg-register": "카페 계산대와 포스기, 정면",
    "bill-10000": "만 원짜리 지폐 한 장을 단순화한 초록빛 사각형, 실제 지폐 도안과 숫자는 넣지 말 것",
    "coins": "동전 여러 개가 흩어진 모습, 금액 표시 없음",
    "stamp-clear": "빨간 잉크로 찍은 둥근 도장 자국, 안은 비어 있음",
    # 모르미 표정 — 기존 캐릭터와 얼굴이 같아야 한다
    "mormi-excited": "민트색 둥근 로봇, 눈이 반짝이고 설레는 표정, 머리에 작은 안테나",
    "mormi-puzzled": "민트색 둥근 로봇, 고개를 갸우뚱하고 눈썹이 한쪽만 올라간 표정",
    "mormi-aha": "민트색 둥근 로봇, 눈이 크게 뜨이고 입이 벌어진 '아하!' 표정",
    # 줄 서기 통합 장면 — 사람 수는 절대 배경에 넣지 않고 코드로 합성한다.
    "bg-queue": (
        "Portrait 3:4 cohesive cafe interior for a mobile learning game. A service counter and one friendly employee "
        "occupy the upper quarter. A wide continuous empty floor extends to the bottom with clear perspective space "
        "for two code-rendered customer queues. No customers, numbers, text, arrows, queue ropes, labels, UI cards, or buttons."
    ),
    "bg-menu-wall": "Same bg-queue cafe and employee, close camera on six empty menu slots and empty dessert case. Portrait 3:4. No products, prices, numbers, text, or UI.",
    "bg-order-counter": "Same bg-queue cafe and employee, medium order-counter camera with six empty menu slots and clear tray. Portrait 3:4. No prices, numbers, text, or UI.",
    "bg-checkout-close": "Same bg-queue cafe and employee, close checkout camera with blank POS and empty counter. Portrait 3:4. No prices, money, numbers, text, or UI.",
    "bg-cafe-ending": "Same bg-queue cafe and employee, wide completion camera with clear floor for robot rewards. Portrait 3:4. No words, numbers, stamps, or UI.",
    "bg-order-counter-v2": "Same cafe and employee as bg-order-counter. One single large uninterrupted blank cream menu panel in a thick rounded light-wood frame, no internal divisions, plus an empty oval counter tray. Portrait 3:4. No products, prices, numbers, text, cards, or UI.",
    "bg-menu-board-close": "Same cafe and employee as bg-order-counter-v2, close camera. One huge uninterrupted blank cream menu panel fills the upper 55 percent, employee small below it, narrow counter strip. Portrait 3:4. No products, prices, numbers, text, cards, or UI.",
    "hand-bill-10000": "One child's forearm and hand entering from below and politely handing a simplified mint-green banknote upward. Isolated prop, no readable text or number, transparent background.",
}

QUEUE_CUSTOMER_BASE = (
    "Exactly one full-body cafe customer in a relaxed neutral standing pose, viewed from rear three-quarter angle, "
    "clearly facing away toward a cafe counter. Both feet fully visible on one baseline. Polished soft-pastel 2D "
    "storybook illustration, thick rounded dark-brown outlines, clean flat shapes, transparent background, no floor, "
    "no cast shadow, no text, no number, no watermark. "
)
QUEUE_CUSTOMER_VARIANTS = [
    "short wavy dark hair, cream hoodie, muted blue pants, white sneakers, tan crossbody bag",
    "low-tied brown hair, muted coral cardigan, cream skirt, brown flats, mint tote bag",
    "short salt-and-pepper hair, pale sage jacket, navy chinos, tan loafers, dark backpack",
    "short straight black hair, dusty yellow jacket without logos, charcoal joggers, blue backpack",
    "chin-length auburn hair, pale blue overshirt, cream wide-leg pants, canvas tote",
    "short silver hair, muted teal cardigan, beige trousers, brown shoes, folded umbrella",
    "high black ponytail, dusty lavender windbreaker, dark jeans, cream shoulder bag",
    "short curly dark hair, rust overshirt, olive trousers, dark teal messenger bag",
    "two low braids, muted mint hoodie, brown corduroy pants, coral backpack without logos",
    "close-cropped dark hair, pale sky-blue pullover, charcoal trousers, reusable cream cup",
]
for _i, _variant in enumerate(QUEUE_CUSTOMER_VARIANTS, 1):
    ITEMS[f"customer-{_i}"] = QUEUE_CUSTOMER_BASE + _variant

WIDE = {"bg-counter", "bg-menu", "bg-register", "bg-queue", "bg-menu-wall",
        "bg-order-counter", "bg-order-counter-v2", "bg-checkout-close", "bg-cafe-ending"}

# 생성 원본은 장당 1.5MB 다. 아이콘은 화면에서 40~52px 로 그려지므로 그대로 두면
# 20장에 31MB — 모바일에서 첫 로딩이 무거워진다. 화면 크기의 여유 배수까지만 줄인다.
MAX_SIDE = {"icon": 256, "wide": 1024}


def destination_for(name: str) -> Path:
    if name.startswith("customer-"):
        return OUT / "queue-customers" / f"{name}.png"
    return OUT / f"{name}.png"


def max_side_for(name: str) -> int:
    if name.startswith("customer-"):
        return 512
    if name in {"bg-queue", "bg-menu-wall", "bg-order-counter", "bg-order-counter-v2", "bg-checkout-close", "bg-cafe-ending"}:
        return 768
    return MAX_SIDE["wide" if name in WIDE else "icon"]


def prompt_for(name: str) -> str:
    return f"{STYLE}\n\n{ITEMS[name]}"


def shrink(path: Path, name: str) -> tuple[int, int]:
    """생성 원본을 화면에 필요한 크기로 줄인다. 투명도(RGBA)는 보존한다."""
    from PIL import Image
    before = path.stat().st_size
    cap = max_side_for(name)
    im = Image.open(path)
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    if max(im.size) > cap:
        ratio = cap / max(im.size)
        im = im.resize((round(im.width * ratio), round(im.height * ratio)), Image.LANCZOS)
    im.save(path, "PNG", optimize=True)
    return before, path.stat().st_size


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="생성할 에셋 이름")
    ap.add_argument("--print", dest="show", action="store_true", help="프롬프트만 출력")
    ap.add_argument("--force", action="store_true", help="이미 있는 파일도 다시 생성")
    ap.add_argument("--optimize-only", action="store_true",
                    help="생성하지 않고 이미 있는 PNG 만 화면 크기로 줄인다")
    args = ap.parse_args()

    names = args.only or list(ITEMS)
    unknown = [n for n in names if n not in ITEMS]
    if unknown:
        print(f"모르는 에셋: {unknown}\n가능한 이름: {', '.join(ITEMS)}")
        return 1

    if args.optimize_only:
        total_b = total_a = 0
        for n in names:
            p = destination_for(n)
            if not p.exists():
                continue
            b, a = shrink(p, n)
            total_b, total_a = total_b + b, total_a + a
            print(f"  {n}: {b // 1024}KB -> {a // 1024}KB")
        print(f"\ntotal: {total_b // 1024}KB -> {total_a // 1024}KB")
        return 0

    key = os.environ.get("OPENAI_API_KEY")
    if args.show or not key:
        if not key and not args.show:
            print("OPENAI_API_KEY 가 없어 프롬프트만 출력합니다.\n"
                  "웹 UI 에 붙여넣어 생성한 뒤, 아래 파일명으로 cafe/assets/ 에 저장하세요.\n")
        for n in names:
            sys.stdout.buffer.write(
                f"\n=== {n}.png ({'1536x1024' if n in WIDE else '1024x1024'}) ===\n"
                f"{prompt_for(n)}\n".encode("utf-8"))
        return 0

    try:
        from openai import OpenAI
    except ImportError:
        print("need: pip install openai (this script only)")
        return 1

    client = OpenAI()
    OUT.mkdir(parents=True, exist_ok=True)
    made = skipped = 0
    for n in names:
        dest = destination_for(n)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and not args.force:
            skipped += 1
            continue
        print(f"generating: {n} ...")
        r = client.images.generate(
            model="gpt-image-1", prompt=prompt_for(n),
            size="1536x1024" if n in WIDE else "1024x1024",
            background="transparent", n=1,
        )
        dest.write_bytes(base64.b64decode(r.data[0].b64_json))
        shrink(dest, n)          # 원본 1.5MB 를 화면에 필요한 크기로 바로 줄인다
        made += 1
    print(f"\ndone: {made} generated / {skipped} skipped -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
