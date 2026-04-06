"""
회사 상세 페이지(https://www.wanted.co.kr/company/<companyId>) 파싱.

추출 필드:
- 인원 (headcount): 고용보험 가입 사원수 / 국민연금 가입 사원수
- 매출 (revenue): 매출액
- 위치 fallback (location_fallback): 회사 지역 정보
- 복지 태그 fallback (benefit_tags): 회사 태그 목록 (공고 복지 섹션 없을 때 사용)
"""

import asyncio
import logging
import re
from typing import Dict, Optional

from playwright.async_api import Page

from ..config import WANTED_COMPANY_URL, PAGE_TIMEOUT, PAGE_DELAY_MIN, PAGE_DELAY_MAX, MAX_RETRIES

logger = logging.getLogger(__name__)


async def _random_delay() -> None:
    import random
    delay = random.uniform(PAGE_DELAY_MIN, PAGE_DELAY_MAX)
    await asyncio.sleep(delay)


def _extract_company_info_from_html(html: str) -> Dict[str, str]:
    """HTML에서 기업 정보 필드를 추출한다."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    result: Dict[str, str] = {
        "headcount": "",
        "revenue": "",
        "location_fallback": "",
        "benefit_tags": "",
    }

    full_text = soup.get_text(separator="\n")

    # ── 인원 추출 ─────────────────────────────────────────────────
    # 우선순위: 고용보험 가입 사원수 > 국민연금 가입 사원수
    headcount_patterns = [
        r"고용보험\s*가입\s*사원수\s*\n?(\d[\d,]*)\s*\n?명",
        r"국민연금\s*가입\s*사원수\s*\n?(\d[\d,]*)\s*\n?명",
        r"(\d[\d,]*)\s*\n?명",   # 마지막 fallback: "N명" 패턴
    ]
    for pattern in headcount_patterns:
        m = re.search(pattern, full_text)
        if m:
            result["headcount"] = m.group(1).replace(",", "") + "명"
            break

    # ── 매출 추출 ─────────────────────────────────────────────────
    # 패턴: "매출액\n123억 4,567만\n원" 또는 "매출액1조 1,005억 926만원"
    # \s*를 넓게 허용해 줄바꿈 포함 패턴도 매칭
    revenue_pattern = re.compile(
        r"매출액\s*([\d,.\s조억만]+원)"
    )
    m = revenue_pattern.search(full_text)
    if m:
        raw = m.group(1).strip()
        raw = re.sub(r"\s+", " ", raw).strip()
        result["revenue"] = raw
    else:
        # 대안: "조 / 억 / 만 원" 포함 텍스트 주변
        m2 = re.search(r"(\d[\d,.]*\s*(?:조|억|만)?\s*[\d,.]*\s*(?:조|억|만)?\s*원)", full_text)
        if m2:
            raw2 = m2.group(1).strip()
            raw2 = re.sub(r"\s+", " ", raw2).strip()
            result["revenue"] = raw2

    # ── 위치 fallback ─────────────────────────────────────────────
    # 회사 페이지 서브타이틀에 "서울 강남구" 등 표시됨
    # <title>예시: "기업명 기업정보 - 채용 N건, 평균연봉 ..., 서울 강남구 | 원티드"
    title_tag = soup.find("title")
    if title_tag:
        title_text = title_tag.get_text(strip=True)
        # "인원 N명, ..., 지역명 | 원티드" 패턴에서 지역 추출
        loc_m = re.search(r",\s*([가-힣]+\s+[가-힣]+(?:시|구|동|군)?)", title_text)
        if loc_m:
            result["location_fallback"] = loc_m.group(1).strip()

    # ── 복지 태그 fallback ────────────────────────────────────────
    # 회사 페이지 태그: "건강검진지원", "식대지원" 등
    # 일반적으로 특정 클래스의 span/div에 나열됨
    tag_patterns = [
        # 태그 리스트 형태 텍스트 추출
        r"(?:건강검진|식대|자기계발|장비지원|커피|스낵|편의시설|재택|자유로운\s*휴가|리프레시|어린이|복지포인트|의료비)[^\n]*",
    ]
    tags_found = []
    for pattern in tag_patterns:
        tags_found.extend(re.findall(pattern, full_text))
    if tags_found:
        result["benefit_tags"] = ", ".join(dict.fromkeys(tags_found[:10]))  # 중복 제거, 최대 10개

    return result


async def parse_company(page: Page, company_id: str) -> Dict[str, str]:
    """
    단일 회사 상세 페이지를 파싱하여 인원/매출/위치/복지태그를 반환한다.
    실패 시 빈값 딕셔너리를 반환한다.

    Args:
        page: 인증된 Playwright Page
        company_id: 회사 ID 문자열

    Returns:
        {headcount, revenue, location_fallback, benefit_tags}
    """
    url = WANTED_COMPANY_URL.format(company_id=company_id)
    logger.info("회사 상세 파싱: %s", url)

    empty: Dict[str, str] = {
        "headcount": "",
        "revenue": "",
        "location_fallback": "",
        "benefit_tags": "",
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            await page.goto(url, timeout=PAGE_TIMEOUT, wait_until="domcontentloaded")
            await asyncio.sleep(1.5)

            html = await page.content()
            info = _extract_company_info_from_html(html)

            logger.debug(
                "회사 %s 파싱 완료: 인원=%s, 매출=%s",
                company_id, info.get("headcount"), info.get("revenue"),
            )
            return info

        except Exception as exc:
            logger.warning(
                "회사 %s 파싱 실패 (시도 %d/%d): %s",
                company_id, attempt, MAX_RETRIES, exc,
            )
            if attempt < MAX_RETRIES:
                await _random_delay()

    logger.error("회사 %s: 최대 재시도 초과 → 빈값 처리", company_id)
    return empty
