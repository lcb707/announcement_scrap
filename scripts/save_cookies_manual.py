"""
브라우저 쿠키 직접 내보내기로 세션 저장 (Playwright headful 브라우저 불필요).

WSL2처럼 GUI 브라우저를 실행하기 어려운 환경에서 사용한다.

사용 방법:
    1. Windows의 Chrome/Edge에서 https://www.wanted.co.kr 에 로그인한다.
    2. 브라우저 확장 프로그램 "EditThisCookie" 또는 "Cookie-Editor"를 설치한다.
       - Chrome: https://chromewebstore.google.com/detail/cookie-editor/hlkenndednhfkekhgcdicdfddnkalmdm
       - Edge: 동일한 확장 사용 가능
    3. 원티드 사이트에서 확장 프로그램 아이콘 클릭 → "Export" → JSON 복사
    4. 아래 명령 실행:
           python scripts/save_cookies_manual.py
       프롬프트가 나타나면 복사한 JSON을 붙여넣기하고 Enter 두 번 입력.

    결과: storage/storageState.json 생성
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from wanted_scraper.config import STORAGE_DIR, STORAGE_STATE_PATH


def _cookie_editor_to_playwright(cookies_json: list) -> dict:
    """
    Cookie-Editor 확장 프로그램의 JSON 배열을
    Playwright storageState 형식으로 변환한다.
    """
    playwright_cookies = []
    for c in cookies_json:
        pc = {
            "name": c.get("name", ""),
            "value": c.get("value", ""),
            "domain": c.get("domain", ""),
            "path": c.get("path", "/"),
            "expires": c.get("expirationDate", -1),
            "httpOnly": c.get("httpOnly", False),
            "secure": c.get("secure", False),
            "sameSite": _normalize_samesite(c.get("sameSite", "Lax")),
        }
        playwright_cookies.append(pc)
    return {
        "cookies": playwright_cookies,
        "origins": [],
    }


def _normalize_samesite(value: str) -> str:
    mapping = {
        "strict": "Strict",
        "lax": "Lax",
        "none": "None",
        "no_restriction": "None",
        "unspecified": "Lax",
    }
    return mapping.get(str(value).lower(), "Lax")


def main():
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("  원티드 쿠키 수동 입력 도구")
    print("=" * 60)
    print()
    print("【준비】")
    print("  1. Windows Chrome/Edge 에서 https://www.wanted.co.kr 로그인")
    print("  2. 확장 프로그램 'Cookie-Editor' 설치 및 열기")
    print("  3. 'Export' → 'Export as JSON' → 전체 복사")
    print()
    print("쿠키 JSON을 붙여넣고 빈 줄(Enter 두 번)로 종료하세요:")
    print("-" * 60)

    lines = []
    try:
        while True:
            line = input()
            if line == "" and lines and lines[-1] == "":
                break
            lines.append(line)
    except EOFError:
        pass

    raw = "\n".join(lines).strip()
    if not raw:
        print("[오류] 입력이 없습니다.", file=sys.stderr)
        sys.exit(1)

    try:
        cookies_data = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"[오류] JSON 파싱 실패: {e}", file=sys.stderr)
        print("Cookie-Editor에서 'Export as JSON' 으로 내보낸 JSON인지 확인하세요.", file=sys.stderr)
        sys.exit(1)

    if not isinstance(cookies_data, list):
        print("[오류] JSON이 배열 형식이 아닙니다.", file=sys.stderr)
        sys.exit(1)

    # wanted.co.kr 쿠키만 필터링
    wanted_cookies = [
        c for c in cookies_data
        if "wanted" in c.get("domain", "").lower()
    ]
    if not wanted_cookies:
        print("[경고] wanted.co.kr 관련 쿠키를 찾지 못했습니다.")
        print("  전체 쿠키를 storageState.json 에 저장합니다.")
        wanted_cookies = cookies_data

    state = _cookie_editor_to_playwright(wanted_cookies)

    with open(STORAGE_STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

    print()
    print(f"✓ 쿠키 {len(wanted_cookies)}개 저장 완료: {STORAGE_STATE_PATH}")
    print()
    print("이제 스크래핑을 실행하세요:")
    print("  python scripts/scrape_wanted_to_excel.py")


if __name__ == "__main__":
    main()
