"""
원티드 스크랩 공고 수집 → 엑셀 저장 메인 스크립트.

사용법:
    python scripts/scrape_wanted_to_excel.py
    python scripts/scrape_wanted_to_excel.py --output /path/to/output.xlsx

사전 조건:
    python scripts/save_session.py  # 최초 1회 (세션 저장)
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

# 프로젝트 루트를 sys.path에 추가
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from wanted_scraper.scraper import run_scraper


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="원티드 북마크(스크랩) 공고를 수집하여 엑셀로 저장합니다."
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="저장할 엑셀 파일 경로 (기본: output/wanted_bookmarks_YYYYMMDD_HHMMSS.xlsx)",
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="로그 레벨 (기본: INFO)",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        datefmt="%H:%M:%S",
    )

    output_path = Path(args.output) if args.output else None

    print("=" * 60)
    print("  원티드 스크랩 공고 수집기")
    print("=" * 60)

    try:
        asyncio.run(run_scraper(output_path))
    except RuntimeError as e:
        # storageState.json 없음 등 사용자 오류
        print(f"\n[오류] {e}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n사용자에 의해 중단되었습니다.", file=sys.stderr)
        sys.exit(0)


if __name__ == "__main__":
    main()
