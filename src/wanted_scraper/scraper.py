"""
전체 수집 파이프라인 오케스트레이터.

1. 인증된 BrowserContext 로드
2. 북마크 API에서 JobRecord 기초 데이터 수집 (company_name/deadline/position 기 설정)
3. 각 공고 상세 페이지에서 요건/업무/복지 보강 → 마감 공고 즉시 제외
4. 진행중 공고만 회사 상세 파싱으로 인원/매출 보강
5. 엑셀 내보내기
"""

import asyncio
import logging
from typing import Dict, List

from playwright.async_api import async_playwright

from .auth import load_context
from .bookmarks import collect_bookmark_job_ids
from .parsers.job_detail import enrich_job_record
from .parsers.company_detail import parse_company
from .exporter.excel import export_to_excel
from .models import JobRecord, STATUS_CLOSED
from .config import PAGE_DELAY_MIN, PAGE_DELAY_MAX

logger = logging.getLogger(__name__)


async def _random_delay() -> None:
    import random
    delay = random.uniform(PAGE_DELAY_MIN, PAGE_DELAY_MAX)
    await asyncio.sleep(delay)


async def run_scraper(output_path=None) -> None:
    """
    전체 스크래핑 파이프라인을 실행한다.
    마감된 공고는 상세 파싱 후 즉시 제외하며 엑셀에 포함하지 않는다.
    """
    async with async_playwright() as playwright:
        context = await load_context(playwright)
        page = await context.new_page()

        try:
            # ── 1단계: 북마크 목록 수집 (API 기초 데이터 포함) ──────────
            logger.info("=== 1단계: 북마크 공고 목록 수집 ===")
            base_records: List[JobRecord] = await collect_bookmark_job_ids(page)

            if not base_records:
                logger.warning("스크랩한 공고가 없습니다. 종료합니다.")
                return

            logger.info("북마크 공고 수: %d개", len(base_records))

            # ── 2단계: 공고 상세 보강 + 마감 공고 제외 ───────────────────
            logger.info("=== 2단계: 공고 상세 보강 (마감 공고 제외) ===")
            active_records: List[JobRecord] = []
            skipped_closed = 0

            for idx, record in enumerate(base_records, start=1):
                logger.info(
                    "[%d/%d] 공고 보강 중: wd/%s (%s)",
                    idx, len(base_records), record.job_id, record.company_name or "?",
                )
                await enrich_job_record(page, record)

                if record.status == STATUS_CLOSED:
                    logger.info(
                        "  → 마감 제외: %s / %s (마감일: %s)",
                        record.company_name, record.job_title, record.deadline,
                    )
                    skipped_closed += 1
                else:
                    active_records.append(record)
                    logger.info(
                        "  → 수집: %s / %s [%s]",
                        record.company_name, record.job_title, record.status,
                    )

                if idx < len(base_records):
                    await _random_delay()

            logger.info(
                "공고 보강 완료: 진행중 %d개, 마감 제외 %d개",
                len(active_records), skipped_closed,
            )

            if not active_records:
                logger.warning("진행중인 공고가 없습니다. 종료합니다.")
                print("\n진행중인 공고가 없어 엑셀을 생성하지 않았습니다.")
                return

            # ── 3단계: 회사 상세 파싱 (인원/매출 보강) ──────────────────
            logger.info("=== 3단계: 회사 상세 파싱 (%d개) ===", len(active_records))
            company_cache: Dict[str, dict] = {}

            for idx, record in enumerate(active_records, start=1):
                if not record.company_id:
                    logger.debug("공고 %s: company_id 없음, 건너뜀", record.job_id)
                    continue

                company_id = record.company_id

                if company_id in company_cache:
                    company_info = company_cache[company_id]
                else:
                    logger.info(
                        "[%d/%d] 회사 파싱: company/%s (%s)",
                        idx, len(active_records), company_id, record.company_name,
                    )
                    company_info = await parse_company(page, company_id)
                    company_cache[company_id] = company_info
                    await _random_delay()

                record.headcount = company_info.get("headcount", "")
                record.revenue = company_info.get("revenue", "")

                if not record.location:
                    record.location = company_info.get("location_fallback", "")
                if not record.benefits:
                    record.benefits = company_info.get("benefit_tags", "")

            # ── 4단계: 엑셀 저장 ─────────────────────────────────────────
            logger.info("=== 4단계: 엑셀 저장 ===")
            saved_path = export_to_excel(active_records, output_path)

            print("\n" + "=" * 50)
            print(f"✓ 완료! 엑셀 파일이 저장되었습니다:")
            print(f"  {saved_path}")
            print(f"\n  북마크 전체: {len(base_records)}개")
            print(f"  마감 제외:   {skipped_closed}개")
            print(f"  저장된 공고: {len(active_records)}개 (진행중)")
            print("=" * 50)

        finally:
            await page.close()
            await context.close()
