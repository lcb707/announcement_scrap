# ─── 1) 환경 준비 (최초 1회) ───────────────────────────────────────────
# conda create --name wanted python=3.10
# conda activate wanted
# pip install -r requirements.txt
# python -m playwright install chromium

# ─── 2) 시스템 라이브러리 설치 (WSL2 / Ubuntu, 최초 1회) ────────────────
# ※ 터미널에서 직접 실행 (sudo 비밀번호 필요):
# sudo apt-get install -y libnspr4 libnss3 libatk1.0-0 libatk-bridge2.0-0 \
#   libcups2 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 \
#   libxkbcommon0 libpango-1.0-0 libcairo2 libasound2

# ─── 3-A) 세션 저장 — Playwright headful 방식 ───────────────────────────
# 시스템 라이브러리 설치 완료 후 사용
session:
	python scripts/save_session.py

# ─── 3-B) 세션 저장 — 쿠키 수동 입력 방식 (WSL2 GUI 없을 때 대안) ─────────
# 1. Windows Chrome/Edge 에서 wanted.co.kr 로그인
# 2. 확장 프로그램 Cookie-Editor → Export as JSON
# 3. 아래 명령 실행 후 JSON 붙여넣기
session-manual:
	python scripts/save_cookies_manual.py

# ─── 4) 스크래핑 실행 ────────────────────────────────────────────────────
go:
	python scripts/scrape_wanted_to_excel.py
