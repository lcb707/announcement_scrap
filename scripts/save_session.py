"""
세션(쿠키) 저장 스크립트.
최초 1회 또는 storageState.json 만료 시 실행한다.

사용법:
    python scripts/save_session.py
"""

import asyncio
import logging
import sys
from pathlib import Path

# 프로젝트 루트를 sys.path에 추가
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from wanted_scraper.auth import save_session

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

if __name__ == "__main__":
    asyncio.run(save_session())
