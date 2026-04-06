"""Playwright storageState 기반 인증 헬퍼"""

import asyncio
import logging
from pathlib import Path

from playwright.async_api import async_playwright, BrowserContext

from .config import (
    STORAGE_DIR,
    STORAGE_STATE_PATH,
    WANTED_LOGIN_URL,
    PAGE_TIMEOUT,
)

logger = logging.getLogger(__name__)


async def save_session() -> None:
    """
    headful 브라우저를 열고 사용자가 직접 로그인하도록 한 뒤
    storageState.json을 저장한다.
    """
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()

        logger.info("원티드 로그인 페이지로 이동합니다.")
        await page.goto(WANTED_LOGIN_URL, timeout=PAGE_TIMEOUT)

        print("\n" + "=" * 60)
        print("브라우저에서 원티드에 로그인하세요.")
        print("로그인 완료 후 이 터미널로 돌아와 [Enter]를 누르세요.")
        print("=" * 60 + "\n")

        input()  # 사용자 로그인 대기

        await context.storage_state(path=str(STORAGE_STATE_PATH))
        logger.info("storageState.json 저장 완료: %s", STORAGE_STATE_PATH)
        print(f"\n✓ 세션이 저장되었습니다: {STORAGE_STATE_PATH}")

        await browser.close()


async def load_context(playwright) -> BrowserContext:
    """
    저장된 storageState.json을 불러와 인증된 BrowserContext를 반환한다.
    storageState.json이 없으면 RuntimeError를 발생시킨다.
    """
    if not STORAGE_STATE_PATH.exists():
        raise RuntimeError(
            f"storageState.json을 찾을 수 없습니다: {STORAGE_STATE_PATH}\n"
            "먼저 'python scripts/save_session.py' 를 실행해 세션을 저장하세요."
        )

    logger.info("storageState 로드: %s", STORAGE_STATE_PATH)
    browser = await playwright.chromium.launch(headless=True)
    context = await browser.new_context(
        storage_state=str(STORAGE_STATE_PATH),
        viewport={"width": 1280, "height": 900},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
    )
    return context


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(save_session())
