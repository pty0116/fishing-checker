"""
Fishing Checker - Streamlit prototype

사용법:
1) 필요한 패키지 설치:
   pip install streamlit requests beautifulsoup4

2) 실행:
   streamlit run fishing_checker_streamlit.py

설명:
- 여러 선사(선박) 예약 페이지 URL을 등록하여 리스트로 관리합니다.
- 날짜를 입력한 뒤 "예약 상태 확인" 버튼을 누르면 각 URL을 병렬로 조회하여
  HTML 텍스트에서 예약 가능/마감 키워드를 검사합니다.
- 간단한 휴리스틱으로 동작하므로, 특정 사이트에 대해 정확도를 높이려면
  사이트별 규칙(문구, CSS 셀렉터 등)을 추가해야 합니다.

참고: 배포는 Streamlit Cloud에 이 파일을 올리면 웹에서 바로 사용할 수 있습니다.
"""

import streamlit as st
import requests
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse
import pandas as pd
import datetime

# ------------------------- 구성 설정 -------------------------
CLOSED_KEYWORDS = ["예약마감", "매진", "마감", "예약 마감", "마감되었습니다", "예약불가", "마감중"]
OPEN_KEYWORDS = ["예약가능", "예약 가능", "가능", "남음", "잔여", "잔여좌석", "좌석있음", "자리있음", "예약접수"]
DEFAULT_TIMEOUT = 10  # seconds for requests
MAX_WORKERS = 8

# ------------------------- 유틸 함수 -------------------------

def domain_name(url: str) -> str:
    try:
        p = urlparse(url)
        return p.netloc or url
    except Exception:
        return url


def fetch_status(url: str, date: datetime.date) -> dict:
    """주어진 URL의 페이지를 가져와 예약 상태를 판별해서 결과 딕셔너리 반환."""
    result = {
        "url": url,
        "site": domain_name(url),
        "date": date.isoformat(),
        "status": "확인불가",
        "snippet": "",
        "error": ""
    }
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; FishingChecker/1.0)"
    }
    try:
        # 파라미터로 날짜를 전달하는 형태인 경우도 있으니 단순 GET으로 시도
        resp = requests.get(url, headers=headers, timeout=DEFAULT_TIMEOUT)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, 'html.parser')
        text = soup.get_text(separator=' ').lower()

        # 날짜가 페이지에 포함되어 있는지 확인 (일부 사이트는 날짜별 섹션에서 상태 표기)
        date_str1 = date.strftime('%Y-%m-%d')
        date_str2 = date.strftime('%m월 %d일')
        date_present = (date_str1 in text) or (date_str2 in text)

        # 키워드 검색
        for kw in OPEN_KEYWORDS:
            if kw in text:
                result['status'] = '예약가능'
                idx = text.find(kw)
                result['snippet'] = text[max(0, idx-40): idx+40]
                return result
        for kw in CLOSED_KEYWORDS:
            if kw in text:
                result['status'] = '예약마감'
                idx = text.find(kw)
                result['snippet'] = text[max(0, idx-40): idx+40]
                return result

        # 날짜가 명확히 있으면 "확인 필요"로 표시
        if date_present:
            result['status'] = '확인 필요'
        else:
            result['status'] = '확인불가'

        # 유용한 스니펫 추출: 첫 200자
        result['snippet'] = text[:200]
        return result

    except Exception as e:
        result['error'] = str(e)
        result['status'] = '오류'
        return result


# ------------------------- Streamlit UI -------------------------

st.set_page_config(page_title="Fishing Checker", layout='wide')
st.title("🎣 선상 낚시 예약 확인기 — 프로토타입")
st.markdown("간단한 휴리스틱으로 웹페이지 텍스트에서 예약 가능/마감 키워드를 찾아 상태를 표시합니다.")

# 세션 상태 초기화
if 'sites' not in st.session_state:
    st.session_state['sites'] = []  # list of urls

# 좌/우 레이아웃
col1, col2 = st.columns([1, 2])

with col1:
    st.subheader("선사 관리")
    new_url = st.text_input("선사 예약 페이지 URL 입력", placeholder='https://example.com/reserve/boat1')
    add_btn = st.button("➕ 등록")
    if add_btn and new_url:
        if new_url in st.session_state['sites']:
            st.warning("이미 등록된 URL입니다.")
        else:
            st.session_state['sites'].append(new_url)
            st.success(f"등록됨: {domain_name(new_url)}")

    st.write("등록된 선사 목록:")
    # 각 항목에 대해 삭제 버튼
    remove_indices = []
    for i, u in enumerate(st.session_state['sites']):
        cols = st.columns([8, 1])
        cols[0].write(f"{i+1}. {domain_name(u)} — {u}")
        if cols[1].button("삭제", key=f"del_{i}"):
            remove_indices.append(i)
    if remove_indices:
        # 삭제 처리 (뒤에서부터 삭제)
        for idx in sorted(remove_indices, reverse=True):
            removed = st.session_state['sites'].pop(idx)
            st.info(f"삭제됨: {removed}")

    if len(st.session_state['sites']) == 0:
        st.info("먼저 좌측 입력창에 예약 페이지 URL을 등록해 주세요.")

with col2:
    st.subheader("예약 확인")
    check_date = st.date_input("확인할 날짜 선택", value=datetime.date.today())
    st.write("선택된 날짜:", check_date.isoformat())

    check_btn = st.button("예약 상태 확인")

    if check_btn:
        if len(st.session_state['sites']) == 0:
            st.warning("등록된 선사가 없습니다. 먼저 URL을 추가하세요.")
        else:
            st.info("상태를 확인 중입니다. 잠시만 기다려주세요...")
            results = []
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futures = {ex.submit(fetch_status, url, check_date): url for url in st.session_state['sites']}
                for fut in as_completed(futures):
                    res = fut.result()
                    results.append(res)

            # DataFrame으로 정리
            df = pd.DataFrame(results)
            # 표시용 컬럼 정리
            display_df = df[['site', 'url', 'date', 'status', 'snippet', 'error']]

            # 상태 정렬: 예약가능 먼저
            status_order = {'예약가능': 0, '확인 필요': 1, '예약마감': 2, '확인불가': 3, '오류': 4}
            display_df['sort'] = display_df['status'].apply(lambda x: status_order.get(x, 99))
            display_df = display_df.sort_values(by=['sort'])
            display_df = display_df.drop(columns=['sort'])

            st.subheader("결과")
            st.dataframe(display_df, height=400)

            # CSV 다운로드
            csv = display_df.to_csv(index=False).encode('utf-8-sig')
            st.download_button("CSV로 다운로드", data=csv, file_name=f"fishing_check_{check_date}.csv", mime='text/csv')

# 하단 도움말
st.markdown("---")
st.markdown("**개선 아이디어:** 사이트별로 '예약 상태'를 표시하는 CSS 셀렉터를 저장해두면 정확도를 크게 높일 수 있습니다. 필요하면 제가 사이트별 규칙을 추가해 드릴게요.")

st.caption("프로토타입입니다 — 상업적/대량 요청에는 사이트 이용 약관(웹 크롤링 정책)을 확인하세요.")
