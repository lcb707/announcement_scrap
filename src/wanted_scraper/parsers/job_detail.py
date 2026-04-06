"""
공고 상세 페이지(https://www.wanted.co.kr/wd/<jobId>) 파싱.

추출 필드:
- 기업 이름 (company_name)
- 공고 마감일 (deadline)
- 모집 직무 (job_title)
- 자격 요건 (requirements)
- 주요 업무 (main_tasks)
- 복지 (benefits)
- 위치 (location)
- page_closed (공고 페이지에서 마감 상태 감지 여부)
- company_id (내부용, 회사 상세 파싱에 사용)
"""

import asyncio
import logging
import re
from typing import Optional, Tuple

from playwright.async_api import Page

from ..config import WANTED_JOB_URL, PAGE_TIMEOUT, PAGE_DELAY_MIN, PAGE_DELAY_MAX, MAX_RETRIES
from ..models import JobRecord

logger = logging.getLogger(__name__)

# 복지 섹션 헤딩 후보 (순서대로 시도)
_BENEFIT_HEADINGS = [
    "복지 및 혜택",
    "혜택 및 복지",
    "복리후생",
    "혜택",
    "복지",
]

# 회사 링크 패턴
_COMPANY_ID_PATTERN = re.compile(r"/company/(\d+)")

# 공고 제목에서 직무 추출 패턴:  [기업명] 직무 [팀명] → 직무 부분
_TITLE_JOB_PATTERN = re.compile(r"^\[.+?\]\s*(.+?)(?:\s*\[.+?\])?(?:\s*채용공고)?$")


async def _random_delay() -> None:
    import random
    delay = random.uniform(PAGE_DELAY_MIN, PAGE_DELAY_MAX)
    await asyncio.sleep(delay)


def _extract_section_text(html: str, *heading_candidates: str) -> str:
    """
    HTML 문자열에서 헤딩 후보를 순서대로 찾아
    해당 섹션의 텍스트를 반환한다.
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")

    for heading in heading_candidates:
        # h1~h6, strong, dt, label 등의 태그에서 헤딩 텍스트 검색
        for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "dt", "strong", "span", "p", "label"]):
            tag_text = tag.get_text(strip=True)
            if heading in tag_text:
                # 형제 또는 부모의 다음 요소에서 텍스트 수집
                content_parts = []

                # 방법 1: 다음 형제 요소들
                sibling = tag.find_next_sibling()
                while sibling:
                    sibling_text = sibling.get_text(separator="\n", strip=True)
                    if sibling_text:
                        # 다음 헤딩에 해당하는 키워드가 나오면 중단
                        if any(
                            h in sibling_text
                            for h in ["주요업무", "자격요건", "마감일", "근무지역", "복지", "우대사항", "혜택"]
                            if h != heading
                        ):
                            break
                        content_parts.append(sibling_text)
                    sibling = sibling.find_next_sibling()

                if content_parts:
                    return "\n".join(content_parts).strip()

                # 방법 2: 부모 요소 텍스트에서 헤딩 이후 텍스트
                parent = tag.parent
                if parent:
                    full = parent.get_text(separator="\n", strip=True)
                    idx = full.find(heading)
                    if idx >= 0:
                        return full[idx + len(heading):].strip()

    return ""


def _clean_text(text: str) -> str:
    """불필요한 공백/줄바꿈 정규화."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines)


def _extract_job_title_from_page_title(page_title: str) -> str:
    """
    원티드 공고 페이지 title 형태:
      "[기업명] 직무명 [팀명] 채용 공고 | 원티드"
    에서 직무명 부분 추출.
    """
    # "| 원티드" 제거
    title = re.sub(r"\s*\|\s*원티드.*$", "", page_title).strip()
    # "채용 공고", "채용공고" 제거 (말미)
    title = re.sub(r"\s*채용\s*공고\s*$", "", title).strip()
    # "[기업명] 직무 [팀]" 패턴 파싱
    m = _TITLE_JOB_PATTERN.match(title)
    if m:
        return m.group(1).strip()
    # fallback: 그냥 전체 반환
    return title


# 페이지 마감 감지 키워드
_PAGE_CLOSED_KEYWORDS = [
    "마감된 공고",
    "이미 마감",
    "공고가 마감",
    "마감되었습니다",
    "마감 되었습니다",
    "지원이 종료",
    "채용이 완료",
    "더 이상 지원",
    "closed position",
    "position closed",
    "no longer accepting",
]


def _detect_page_closed(soup) -> bool:
    """공고 페이지가 마감 상태임을 나타내는 텍스트가 있으면 True를 반환한다."""
    # 페이지 전체 텍스트에서 마감 키워드 탐색
    page_text = soup.get_text(separator=" ").lower()
    for kw in _PAGE_CLOSED_KEYWORDS:
        if kw.lower() in page_text:
            return True

    # 지원하기 버튼이 "마감"으로 표시되는 경우
    for btn in soup.find_all(["button", "a", "span", "div"]):
        btn_text = btn.get_text(strip=True)
        if btn_text in ("마감", "채용완료", "지원마감"):
            return True

    return False


async def _parse_with_soup(html: str, job_url: str) -> JobRecord:
    """BeautifulSoup으로 HTML 파싱하여 JobRecord 반환."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")

    record = JobRecord(job_url=job_url)

    # ── 페이지 마감 감지 ──────────────────────────────────────────
    record.page_closed = _detect_page_closed(soup)

    # ── company_id 추출 ──────────────────────────────────────────
    company_link = soup.find("a", href=_COMPANY_ID_PATTERN)
    if company_link:
        m = _COMPANY_ID_PATTERN.search(company_link.get("href", ""))
        if m:
            record.company_id = m.group(1)

    # ── 기업 이름 ─────────────────────────────────────────────────
    # company 링크의 텍스트, 또는 data-attribute 등에서 추출
    if company_link:
        raw_name = company_link.get_text(strip=True)
        # "[기업명IT, 컨텐츠]" 형태에서 기업명만 추출
        # 실제 텍스트는 "기업명IT, 컨텐츠팔로우" 형태이므로 첫 단어 계열 추출
        # 회사 이름 후보: company 링크 앞의 텍스트 또는 h2 등
        record.company_name = raw_name

    # 더 정확한 기업명: 페이지 title에서 추출
    page_title_tag = soup.find("title")
    if page_title_tag:
        full_title = page_title_tag.get_text(strip=True)
        # "[기업명] ..." 형태에서 기업명 추출
        m = re.match(r"^\[(.+?)\]", full_title)
        if m:
            record.company_name = m.group(1).strip()

    # ── 모집 직무 ─────────────────────────────────────────────────
    if page_title_tag:
        record.job_title = _extract_job_title_from_page_title(
            page_title_tag.get_text(strip=True)
        )

    # ── 마감일 ───────────────────────────────────────────────────
    # 패턴 1: 섹션 헤딩 "마감일" 다음 텍스트
    for tag in soup.find_all(text=re.compile(r"마감일")):
        parent = tag.parent
        if parent:
            next_sib = parent.find_next_sibling()
            if next_sib:
                record.deadline = next_sib.get_text(strip=True)
                break
            # 같은 부모 안의 다음 텍스트
            full = parent.get_text(separator="\n", strip=True)
            idx = full.find("마감일")
            if idx >= 0:
                after = full[idx + 3:].strip()
                if after:
                    record.deadline = after.splitlines()[0].strip()
                    break

    # ── 위치 (근무지역) ──────────────────────────────────────────
    for tag in soup.find_all(text=re.compile(r"근무지역")):
        parent = tag.parent
        if parent:
            next_sib = parent.find_next_sibling()
            if next_sib:
                record.location = next_sib.get_text(strip=True)
                break
            full = parent.get_text(separator="\n", strip=True)
            idx = full.find("근무지역")
            if idx >= 0:
                after = full[idx + 4:].strip()
                if after:
                    record.location = after.splitlines()[0].strip()
                    break

    # ── 주요업무 ─────────────────────────────────────────────────
    raw_tasks = _extract_section_text(html, "주요업무", "주요 업무")
    record.main_tasks = _clean_text(raw_tasks)

    # ── 자격요건 ─────────────────────────────────────────────────
    raw_req = _extract_section_text(html, "자격요건", "자격 요건")
    record.requirements = _clean_text(raw_req)

    # ── 복지 ─────────────────────────────────────────────────────
    raw_benefits = _extract_section_text(html, *_BENEFIT_HEADINGS)
    record.benefits = _clean_text(raw_benefits)

    return record


async def enrich_job_record(page: Page, record: JobRecord) -> None:
    """
    이미 생성된 JobRecord를 공고 상세 페이지 HTML로 보강한다.
    북마크 API에서 미리 채워진 company_name/deadline/job_title/location은
    HTML 파싱 결과가 비어 있으면 기존 값을 유지한다.

    Args:
        page: 인증된 Playwright Page
        record: 북마크 API로 기초 필드가 설정된 JobRecord (in-place 수정)
    """
    job_id = record.job_id or ""
    url = record.job_url or WANTED_JOB_URL.format(job_id=job_id)
    logger.info("공고 상세 보강: %s", url)

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            await page.goto(url, timeout=PAGE_TIMEOUT, wait_until="domcontentloaded")
            await asyncio.sleep(1.5)

            html = await page.content()

            # 현재 URL이 홈/에러 페이지로 리다이렉트됐는지 확인
            current_url = page.url
            if current_url in ("https://www.wanted.co.kr/", "https://www.wanted.co.kr"):
                logger.warning("공고 %s: 홈으로 리다이렉트 → 만료/삭제된 공고로 간주", job_id)
                record.page_closed = True
                return

            parsed = await _parse_with_soup(html, url)

            # ── HTML 파싱 결과로 기존 필드 보강 (빈 값만 덮어씀) ──────────
            if parsed.page_closed:
                record.page_closed = True

            # API에서 채워진 핵심 필드는 HTML 결과가 있을 때만 덮어씀
            if parsed.company_name and parsed.company_name != "N/A":
                record.company_name = parsed.company_name
            if parsed.deadline:
                record.deadline = parsed.deadline
            if parsed.job_title:
                record.job_title = parsed.job_title
            if parsed.location:
                record.location = parsed.location
            if parsed.company_id:
                record.company_id = parsed.company_id

            # 상세 페이지에서만 얻을 수 있는 필드
            record.requirements = parsed.requirements
            record.main_tasks   = parsed.main_tasks
            record.benefits     = parsed.benefits

            logger.debug(
                "공고 %s 보강 완료: %s / %s [closed=%s]",
                job_id, record.company_name, record.job_title, record.page_closed,
            )
            return

        except Exception as exc:
            logger.warning("공고 %s 보강 실패 (시도 %d/%d): %s", job_id, attempt, MAX_RETRIES, exc)
            if attempt < MAX_RETRIES:
                await _random_delay()

    logger.warning(
        "공고 %s: 상세 보강 최대 재시도 초과. API 데이터만 사용 (%s / %s)",
        job_id, record.company_name, record.job_title,
    )


async def parse_job(page: Page, job_id: str) -> JobRecord:
    """하위 호환용 — 새 코드는 enrich_job_record 를 사용한다."""
    record = JobRecord(
        job_id=job_id,
        job_url=WANTED_JOB_URL.format(job_id=job_id),
    )
    await enrich_job_record(page, record)
    if not record.company_name:
        record.company_name = "N/A"
    return record
