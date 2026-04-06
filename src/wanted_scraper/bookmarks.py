"""
북마크(저장 공고) 페이지에서 JobRecord 기초 데이터 수집.

원티드 북마크 API 응답 구조 (https://www.wanted.co.kr/api/chaos/bookmarks/v1):
  {
    "total": N,
    "data": [
      {
        "id": <북마크 레코드 ID>,   ← 사용하지 않음
        "wd_id": <공고 ID>,        ← 실제 공고 ID (job.id 와 동일)
        "job": {
          "id": <공고 ID>,
          "company_id": ...,
          "company_name": "...",
          "due_time": null | "YYYY-MM-DDTHH:MM:SS",
          "position": "직무명",
          "address": {"location": "서울", "full_location": "..."},
          "status": "active" | "closed",
          ...
        }
      },
      ...
    ]
  }

수집 전략:
  A) API 인터셉션 (primary): wd_id + job 메타데이터로 JobRecord 직접 생성
  B) DOM fallback: API 실패 시 /wd/ 링크 수집 (최소 정보만)
"""

import asyncio
import json
import logging
import re
from datetime import datetime
from typing import Dict, List, Set, Tuple

from playwright.async_api import Page, Response

from .config import (
    WANTED_BOOKMARKS_URL,
    WANTED_JOB_URL,
    PAGE_TIMEOUT,
    BOOKMARK_MAX_LOOPS,
    BOOKMARK_STABLE_ROUNDS,
)
from .models import JobRecord

logger = logging.getLogger(__name__)

_JOB_ID_PATTERN = re.compile(r"/wd/(\d+)")

# 북마크 전용 API 키워드
_BOOKMARK_API_KEYWORDS = ["chaos/bookmarks", "bookmark", "saved_jobs", "like_job_position"]
_EXCLUDE_KEYWORDS = ["/recommendations", "/similar", "/related", "/feed", "/search", "trending", "popular"]


def _is_bookmark_api(url: str) -> bool:
    if any(ex in url for ex in _EXCLUDE_KEYWORDS):
        return False
    return any(kw in url for kw in _BOOKMARK_API_KEYWORDS)


def _parse_due_time(due_time) -> str:
    """API의 due_time 값을 마감일 문자열로 변환한다."""
    if not due_time:
        return "상시채용"
    try:
        dt = datetime.fromisoformat(str(due_time).rstrip("Z"))
        return dt.strftime("%Y.%m.%d")
    except Exception:
        return str(due_time)


def _build_record_from_api(item: dict) -> Tuple[str, JobRecord]:
    """
    북마크 API 응답의 단일 아이템(item)에서 JobRecord를 생성한다.

    Returns:
        (job_id, JobRecord) 튜플
    """
    # 실제 공고 ID: wd_id 또는 job.id 사용 (북마크 레코드 id 제외)
    job_id = str(item.get("wd_id") or "")
    job: dict = item.get("job") or {}

    if not job_id and job:
        job_id = str(job.get("id", ""))

    if not job_id:
        return "", JobRecord()

    # 마감일
    deadline = _parse_due_time(job.get("due_time"))

    # 위치: full_location 우선, 없으면 location
    address = job.get("address") or {}
    location = address.get("full_location") or address.get("location") or ""

    record = JobRecord(
        company_name=job.get("company_name", ""),
        deadline=deadline,
        job_title=job.get("position", ""),
        location=location,
        job_url=WANTED_JOB_URL.format(job_id=job_id),
        job_id=job_id,
        company_id=str(job.get("company_id", "")) or None,
    )

    # API status 필드: active 외에는 마감으로 간주
    api_status = job.get("status", "")
    if api_status and api_status.lower() not in ("active", "ongoing", "open"):
        record.page_closed = True

    return job_id, record


def _extract_ids_from_dom(hrefs: List[str]) -> List[str]:
    ids = []
    for href in hrefs:
        m = _JOB_ID_PATTERN.search(href)
        if m:
            ids.append(m.group(1))
    return ids


async def collect_bookmark_job_ids(page: Page) -> List[JobRecord]:
    """
    북마크 페이지에서 스크랩한 공고 목록을 JobRecord 형태로 반환한다.
    API 응답의 메타데이터(company_name, deadline, position, location, company_id)가
    미리 채워진 상태로 반환되어 공고 상세 페이지 파싱 실패 시 fallback으로 활용된다.

    Returns:
        JobRecord 목록 (job_id / company_name / deadline / job_title / location 기 설정)
    """
    # API로 수집한 레코드: {job_id -> JobRecord}
    api_records: Dict[str, JobRecord] = {}
    api_order: List[str] = []

    # DOM fallback용 ID 목록
    dom_seen: Set[str] = set()
    dom_order: List[str] = []

    matched_api_urls: List[str] = []

    async def on_response(response: Response) -> None:
        try:
            url = response.url
            if not _is_bookmark_api(url):
                return
            if response.status != 200:
                return
            if "json" not in response.headers.get("content-type", ""):
                return

            body = await response.body()
            data = json.loads(body)

            added = 0
            items = []
            if isinstance(data, dict):
                for key in ("data", "bookmarks", "results", "items", "jobs"):
                    if key in data and isinstance(data[key], list):
                        items = data[key]
                        break
            elif isinstance(data, list):
                items = data

            for item in items:
                if not isinstance(item, dict):
                    continue
                job_id, record = _build_record_from_api(item)
                if job_id and job_id not in api_records:
                    api_records[job_id] = record
                    api_order.append(job_id)
                    added += 1

            if added > 0:
                short_url = url.split("?")[0]
                matched_api_urls.append(short_url)
                logger.info(
                    "[API 인터셉션] %s → +%d개 (API 누적 %d개)",
                    short_url, added, len(api_records),
                )
        except Exception as exc:
            logger.debug("API 인터셉션 오류 (무시): %s", exc)

    page.on("response", lambda r: asyncio.ensure_future(on_response(r)))

    # ── 북마크 페이지 접근 ────────────────────────────────────────────────────
    logger.info("북마크 페이지 접근: %s", WANTED_BOOKMARKS_URL)
    await page.goto(WANTED_BOOKMARKS_URL, timeout=PAGE_TIMEOUT, wait_until="domcontentloaded")

    try:
        await page.wait_for_load_state("networkidle", timeout=10_000)
    except Exception:
        await asyncio.sleep(3)

    current_url = page.url
    if "login" in current_url or "sign" in current_url.lower():
        raise RuntimeError(
            "북마크 페이지 접근 실패: 로그인 페이지로 리다이렉트됨.\n"
            "storageState.json을 재생성하세요."
        )

    # ── 점진적 스크롤 ─────────────────────────────────────────────────────────
    viewport_height: int = await page.evaluate("window.innerHeight") or 800
    stable_count = 0
    prev_api_count = -1

    logger.info("스크롤 수집 시작 (뷰포트: %dpx)", viewport_height)

    for loop_idx in range(BOOKMARK_MAX_LOOPS):
        scroll_y: int = await page.evaluate("window.pageYOffset")
        doc_height: int = await page.evaluate("document.body.scrollHeight")
        next_scroll = scroll_y + int(viewport_height * 0.8)

        await page.evaluate(f"window.scrollTo(0, {next_scroll})")

        try:
            await page.wait_for_load_state("networkidle", timeout=5_000)
        except Exception:
            await asyncio.sleep(2)

        # DOM fallback 수집 (API 실패 대비)
        hrefs: List[str] = await page.evaluate(
            """() => {
                const selectors = [
                    'main a[href^="/wd/"]', 'article a[href^="/wd/"]',
                    'li a[href^="/wd/"]', '[class*="JobCard"] a[href^="/wd/"]',
                    '[class*="bookmark"] a[href^="/wd/"]',
                ];
                const seen = new Set(), result = [];
                for (const sel of selectors) {
                    document.querySelectorAll(sel).forEach(a => {
                        const h = a.getAttribute('href');
                        if (h && !seen.has(h)) { seen.add(h); result.push(h); }
                    });
                }
                return result;
            }"""
        )
        for jid in _extract_ids_from_dom(hrefs):
            if jid not in dom_seen:
                dom_seen.add(jid)
                dom_order.append(jid)

        new_scroll_y: int = await page.evaluate("window.pageYOffset")
        new_doc_height: int = await page.evaluate("document.body.scrollHeight")
        at_bottom = (new_scroll_y + viewport_height) >= (new_doc_height - 50)

        logger.info(
            "루프 %02d | API %d개 | DOM %d개 | 스크롤 %d/%dpx%s",
            loop_idx + 1, len(api_records), len(dom_order),
            new_scroll_y, new_doc_height,
            " [바닥]" if at_bottom else "",
        )

        current_api_count = len(api_records)
        if current_api_count == prev_api_count:
            stable_count += 1
            if stable_count >= BOOKMARK_STABLE_ROUNDS and at_bottom:
                logger.info("페이지 바닥 + API 안정 → 수집 완료")
                break
            if stable_count >= BOOKMARK_STABLE_ROUNDS * 2:
                logger.info("API 변화 없음 %d회 연속 → 수집 완료", stable_count)
                break
        else:
            stable_count = 0
        prev_api_count = current_api_count

        if at_bottom and stable_count >= 1:
            logger.info("페이지 바닥 도달 → 수집 완료")
            break
    else:
        logger.warning("루프 최대 횟수(%d) 도달", BOOKMARK_MAX_LOOPS)

    # ── 최종 결과 결정 ────────────────────────────────────────────────────────
    if matched_api_urls:
        logger.info("인터셉트된 북마크 API: %s", ", ".join(sorted(set(matched_api_urls))))

    if api_records:
        logger.info("최종 수집: API %d개 (DOM %d개 무시)", len(api_records), len(dom_order))
        result = [api_records[jid] for jid in api_order]
    else:
        logger.warning(
            "API 인터셉션 실패 → DOM fallback (%d개). "
            "기업명·마감일 등 API 제공 필드가 비어 있을 수 있습니다.",
            len(dom_order),
        )
        result = [
            JobRecord(
                job_id=jid,
                job_url=WANTED_JOB_URL.format(job_id=jid),
            )
            for jid in dom_order
        ]

    if len(result) < 3:
        logger.warning(
            "수집된 공고가 %d개로 적습니다. 세션을 재생성하세요 (make session).",
            len(result),
        )

    return result
