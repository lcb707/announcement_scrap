"""결과 데이터 스키마 — 엑셀 컬럼 정의"""

from dataclasses import dataclass, field
from datetime import date
import re
from typing import Optional

# 엑셀 출력 컬럼 순서 (기능명세서 준수 + 공고 상태 추가)
EXCEL_COLUMNS = [
    "공고 상태",       # ← 첫 컬럼: 진행중 / 마감 / 알수없음
    "기업 이름",
    "공고 마감일",
    "모집 직무",
    "자격 요건",
    "주요 업무",
    "복지",
    "인원",
    "매출",
    "위치",
    "공고 URL",
]

# 공고 상태값
STATUS_ACTIVE  = "진행중"
STATUS_CLOSED  = "마감"
STATUS_UNKNOWN = "알수없음"


def calc_job_status(deadline: str, page_closed: bool = False) -> str:
    """
    마감일 텍스트와 페이지 마감 감지 결과로 공고 상태를 반환한다.

    Args:
        deadline: 파싱된 마감일 문자열 (예: "상시채용", "2026.03.31", "마감")
        page_closed: 공고 상세 페이지가 마감 메시지를 표시하고 있으면 True

    Returns:
        "진행중" | "마감" | "알수없음"
    """
    if page_closed:
        return STATUS_CLOSED

    if not deadline:
        return STATUS_UNKNOWN

    dl = deadline.strip()

    # 명시적 마감 표현
    if any(k in dl for k in ["마감", "종료", "closed", "expired"]):
        return STATUS_CLOSED

    # 상시채용 계열
    if any(k in dl for k in ["상시", "always", "무기한", "없음"]):
        return STATUS_ACTIVE

    # YYYY.MM.DD 또는 YYYY-MM-DD 날짜 패턴
    m = re.search(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})", dl)
    if m:
        try:
            deadline_date = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return STATUS_CLOSED if deadline_date < date.today() else STATUS_ACTIVE
        except ValueError:
            pass

    return STATUS_UNKNOWN


@dataclass
class JobRecord:
    """단일 채용 공고의 수집 결과"""
    company_name: str = ""
    deadline: str = ""
    job_title: str = ""
    requirements: str = ""
    main_tasks: str = ""
    benefits: str = ""
    headcount: str = ""
    revenue: str = ""
    location: str = ""
    job_url: str = ""

    # 내부 처리용 (엑셀 미출력)
    company_id: Optional[str] = field(default=None, repr=False)
    job_id: Optional[str] = field(default=None, repr=False)
    # 공고 상세 페이지가 마감 상태임을 감지한 경우 True
    page_closed: bool = field(default=False, repr=False)

    @property
    def status(self) -> str:
        """공고 상태: 진행중 / 마감 / 알수없음"""
        return calc_job_status(self.deadline, self.page_closed)

    def to_excel_row(self) -> dict:
        """엑셀 컬럼 순서에 맞는 딕셔너리 반환"""
        return {
            "공고 상태":  self.status,
            "기업 이름":  self.company_name,
            "공고 마감일": self.deadline,
            "모집 직무":  self.job_title,
            "자격 요건":  self.requirements,
            "주요 업무":  self.main_tasks,
            "복지":      self.benefits,
            "인원":      self.headcount,
            "매출":      self.revenue,
            "위치":      self.location,
            "공고 URL":  self.job_url,
        }
