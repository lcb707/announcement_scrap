"""설정 상수"""

import os
from pathlib import Path

# 프로젝트 루트
PROJECT_ROOT = Path(__file__).parent.parent.parent

# 경로
STORAGE_DIR = PROJECT_ROOT / "storage"
STORAGE_STATE_PATH = STORAGE_DIR / "storageState.json"
OUTPUT_DIR = PROJECT_ROOT / "output"

# 원티드 URL
WANTED_BASE_URL = "https://www.wanted.co.kr"
WANTED_LOGIN_URL = "https://www.wanted.co.kr/login"
WANTED_BOOKMARKS_URL = "https://www.wanted.co.kr/profile/bookmarks"
WANTED_JOB_URL = "https://www.wanted.co.kr/wd/{job_id}"
WANTED_COMPANY_URL = "https://www.wanted.co.kr/company/{company_id}"

# 레이트리밋
PAGE_DELAY_MIN = 1.0     # 초
PAGE_DELAY_MAX = 3.0     # 초
PAGE_TIMEOUT = 30_000    # ms
MAX_RETRIES = 3

# 북마크 수집 루프 제한
BOOKMARK_MAX_LOOPS = 100
BOOKMARK_STABLE_ROUNDS = 3   # 연속 N회 링크 수 변화 없으면 종료 (실제 바닥이면 × 1, 아니면 × 2)
