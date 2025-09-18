# app.py
# ---------------------------------------------
# 학교 인바디 데이터 기반 건강 체형 분석 및 맞춤 운동 가이드
# ---------------------------------------------
import io
import re
import numpy as np
import pandas as pd
import streamlit as st
import altair as alt
from datetime import datetime

st.set_page_config(
    page_title="인바디 건강 대시보드",
    page_icon="💪",
    layout="wide"
)

# -----------------------------
# 유틸
# -----------------------------
@st.cache_data
def read_any_table(file) -> pd.DataFrame:
    """CSV/Excel 자동 판별 후 읽기"""
    if file is None:
        return pd.DataFrame()
    name = getattr(file, "name", "")
    if name.lower().endswith((".xlsx", ".xls")):
        xls = pd.ExcelFile(file)
        # 가장 첫 시트 사용
        df = pd.read_excel(xls, sheet_name=xls.sheet_names[0])
    else:
        # csv로 가정
        df = pd.read_csv(file)
    return df

def extract_number(s):
    """문자열에서 첫 실수 추출(%, 괄호 등 포함해도 인식)"""
    if pd.isna(s):
        return np.nan
    s = str(s)
    m = re.search(r"[-+]?\d*\.?\d+", s.replace(",", ""))
    return float(m.group()) if m else np.nan

def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    dfc = df.copy()
    dfc.columns = [str(c).strip() for c in dfc.columns]
    # 열 이름 추론
    col_id = next((c for c in dfc.columns if "학번" in c), None)
    col_result = next((c for c in dfc.columns if "인바디 측정결과" in c or "측정결과" in c), None)
    col_score = next((c for c in dfc.columns if "점수" in c), None)
    col_bfp = next((c for c in dfc.columns if "체지방" in c), None)

    # 체형(문자) 열 후보: "C자/D자/I자/J자"가 들어간 칸이 있는 열
    col_type = None
    for c in dfc.columns:
        if c not in [col_id, col_result, col_score, col_bfp]:
            if dfc[c].astype(str).str.contains("자").any():
                col_type = c
                break

    # 정제 테이블 생성
    out = pd.DataFrame()
    out["학번"] = dfc[col_id] if col_id else np.arange(1, len(dfc) + 1)
    out["인바디점수"] = pd.to_numeric(dfc[col_score], errors="coerce") if col_score else np.nan
    # 체지방률
    if col_bfp:
        out["체지방률(%)"] = dfc[col_bfp].apply(extract_number)
    else:
        out["체지방률(%)"] = np.nan
    # 체형 문자
    out["체형"] = dfc[col_type] if col_type else np.nan
    # 원문 보관
    out["원본결과"] = dfc[col_result].astype(str) if col_result else ""
    # 타입 정돈
    out["체형"] = out["체형"].astype(str).replace({"nan": np.nan})
    return out

def fat_bucket(p):
    if pd.isna(p): return np.nan
    bins = [(-np.inf,10), (10,15), (15,20), (20,25), (25,30), (30,35), (35,np.inf)]
    labels = ["<10","10-15","15-20","20-25","25-30","30-35",">=35"]
    for (lo,hi),lab in zip(bins, labels):
        # 좌측 포함, 우측 미포함
        if (p >= lo) and (p < hi):
            return lab
    return np.nan

def risk_tag(score, bfp):
    """간단 위험 분류"""
    if pd.isna(score) or pd.isna(bfp):
        return "정보부족"
    if bfp >= 30 or score <= 65:
        return "고위험"
    if bfp < 10 or (25 <= bfp < 30):
        return "주의"
    return "보통"

RECO_EXERCISE = {
    "D자": {
        "운동": ["전신 근력 유지(3일/주)", "인터벌 유산소(2일/주)", "코어·가동성"],
        "식단": ["체중당 단백질 1.6g", "가공·당음료 절제", "수분 30ml/kg"]
    },
    "I자": {
        "운동": ["스쿼트/데드리프트/푸시풀(3일/주)", "유산소 150분/주"],
        "식단": ["균형 배식(탄:단:지=50:25:25)", "야식·액상당 줄이기"]
    },
    "C자": {
        "운동": ["중등도 유산소 200~300분/주", "전신 근력(2~3일/주)", "NEAT↑(걷기·계단)"],
        "식단": ["당류·튀김 제한", "단백질 우선/식이섬유↑", "야식·음료 습관 교정"]
    },
    "J자": {
        "운동": ["근비대 프로그램(3~4일/주)", "유산소는 짧고 가볍게"],
        "식단": ["열량 +300~500kcal", "체중당 단백질 1.6~2.0g", "규칙적 수면"]
    }
}

def personalized_advice(row):
    t = str(row.get("체형", ""))
    bfp = row.get("체지방률(%)", np.nan)
    score = row.get("인바디점수", np.nan)
    risk = risk_tag(score, bfp)
    key = None
    for k in ["D자","I자","C자","J자"]:
        if isinstance(t, str) and k in t:
            key = k; break
    plan = RECO_EXERCISE.get(key, {"운동": ["기본 체력운동 150분/주"], "식단": ["가공식품↓·물 많이"]})
    return risk, key or "미기재", " · ".join(plan["운동"]), " · ".join(plan["식단"])

# -----------------------------
# 사이드바
# -----------------------------
st.sidebar.title("데이터 입력")
uploaded = st.sidebar.file_uploader("인바디 파일 업로드 (CSV/Excel)", type=["csv","xlsx","xls"])
df_raw = read_any_table(uploaded)
df = normalize_columns(df_raw)

st.sidebar.markdown("—")
st.sidebar.caption("※ 열 이름이 조금 달라도 자동으로 학번/점수/체지방/체형을 찾아 정리합니다.")

# -----------------------------
# 데이터 체크
# -----------------------------
st.title("💪 학교 인바디 건강 대시보드")
if df.empty:
    st.info("좌측에서 CSV/엑셀 파일을 업로드하세요. (예: 열에 '학번', '점수', '체지방', 'C자/D자/I자/J자' 등이 포함)")
    st.stop()

# 파생 컬럼
df["체지방구간"] = df["체지방률(%)"].apply(fat_bucket)
df[["위험도","체형정규","운동가이드","식단가이드"]] = df.apply(
    lambda r: pd.Series(personalized_advice(r)), axis=1
)

# 필터
st.sidebar.header("필터")
types = ["전체"] + sorted([x for x in df["체형정규"].dropna().unique()])
sel_type = st.sidebar.selectbox("체형", types)
bf_min, bf_max = st.sidebar.slider("체지방률(%) 범위", 0.0, 60.0, (0.0, 60.0), step=0.5)
sc_min, sc_max = st.sidebar.slider("인바디 점수 범위", 0, 100, (0, 100), step=1)
risk_opts = ["전체","고위험","주의","보통","정보부족"]
sel_risk = st.sidebar.selectbox("위험도", risk_opts)

flt = df.copy()
if sel_type != "전체":
    flt = flt[flt["체형정규"] == sel_type]
flt = flt[flt["체지방률(%)"].between(bf_min, bf_max, inclusive="both")]
flt = flt[flt["인바디점수"].between(sc_min, sc_max, inclusive="both")]
if sel_risk != "전체":
    flt = flt[flt["위험도"] == sel_risk]

# -----------------------------
# KPI
# -----------------------------
c1, c2, c3, c4 = st.columns(4)
with c1:
    st.metric("표본(명)", len(flt))
with c2:
    st.metric("평균 인바디 점수", f"{flt['인바디점수'].mean():.1f}")
with c3:
    st.metric("평균 체지방률(%)", f"{flt['체지방률(%)'].mean():.1f}")
with c4:
    # 간단 상관
    corr = flt[["인바디점수","체지방률(%)"]].dropna().corr().iloc[0,1] if flt[["인바디점수","체지방률(%)"]].dropna().shape[0] >= 2 else np.nan
    st.metric("점수-체지방률 상관", f"{corr:.2f}" if pd.notna(corr) else "N/A")

st.markdown("---")

# -----------------------------
# 탭: 개요 / 개인 / 집단 / 가이드
# -----------------------------
tab1, tab2, tab3, tab4 = st.tabs(["📊 개요", "🔎 개인 조회", "🏫 집단 분석", "📝 맞춤 가이드"])

with tab1:
    st.subheader("체형 분포")
    chart1 = alt.Chart(flt).mark_bar().encode(
        x=alt.X("체형정규:N", title="체형(D/I/C/J)"),
        y=alt.Y("count():Q", title="학생 수"),
        tooltip=[alt.Tooltip("count()", title="학생 수")]
    ).properties(height=280)
    st.altair_chart(chart1, use_container_width=True)

    cA, cB = st.columns(2)
    with cA:
        st.subheader("인바디 점수 분포")
        ch = alt.Chart(flt.dropna(subset=["인바디점수"])).mark_bar().encode(
            x=alt.X("bin( step=2, maxbins=40, field=인바디점수 )", title="점수"),
            y=alt.Y("count()", title="명수")
        ).properties(height=280)
        st.altair_chart(ch, use_container_width=True)
    with cB:
        st.subheader("체지방률(%) 분포")
        ch2 = alt.Chart(flt.dropna(subset=["체지방률(%)"])).mark_bar().encode(
            x=alt.X("bin(step=1, field=체지방률(%) )", title="체지방률(%)"),
            y=alt.Y("count()", title="명수")
        ).properties(height=280)
        st.altair_chart(ch2, use_container_width=True)

    st.subheader("체지방률 vs 인바디 점수")
    sctr = alt.Chart(flt.dropna(subset=["체지방률(%)","인바디점수"])).mark_circle(size=60).encode(
        x=alt.X("체지방률(%):Q", title="체지방률(%)"),
        y=alt.Y("인바디점수:Q", title="인바디 점수"),
        color=alt.Color("체형정규:N", title="체형"),
        tooltip=["학번","체형정규","체지방률(%)","인바디점수","위험도"]
    ).properties(height=400)
    st.altair_chart(sctr, use_container_width=True)

with tab2:
    st.subheader("개인 조회")
    sid = st.number_input("학번 입력", min_value=int(df["학번"].min()), max_value=int(df["학번"].max()), step=1)
    person = df[df["학번"] == sid]
    if person.empty:
        st.warning("해당 학번 데이터가 없습니다.")
    else:
        st.write(person[["학번","체형","체형정규","인바디점수","체지방률(%)","체지방구간","위험도"]])
        r, t, ex, diet = personalized_advice(person.iloc[0])
        st.markdown(f"**위험도:** {r}  |  **체형:** {t}")
        st.markdown(f"**운동 가이드:** {ex}")
        st.markdown(f"**식단 가이드:** {diet}")

with tab3:
    st.subheader("체지방률 구간 분포")
    grp = flt.groupby("체지방구간", dropna=False)["학번"].count().rename("학생수").reset_index()
    grp["체지방구간"] = grp["체지방구간"].astype("string").fillna("미기재")
    bar = alt.Chart(grp).mark_bar().encode(
        x=alt.X("체지방구간:N", sort=["<10","10-15","15-20","20-25","25-30","30-35",">=35","미기재"]),
        y=alt.Y("학생수:Q"),
        tooltip=list(grp.columns)
    ).properties(height=280)
    st.altair_chart(bar, use_container_width=True)

    st.subheader("체형별 점수/체지방률 요약")
    summary = (flt
               .groupby("체형정규")
               .agg(학생수=("학번","count"),
                    평균점수=("인바디점수","mean"),
                    평균체지방=("체지방률(%)","mean"))
               .sort_values("학생수", ascending=False)
               .round(2))
    st.dataframe(summary)

    st.subheader("위험/주의 집단 목록")
    risk_view = flt[flt["위험도"].isin(["고위험","주의"])][["학번","체형정규","인바디점수","체지방률(%)","위험도"]].sort_values(["위험도","체지방률(%)"], ascending=[True, False])
    st.dataframe(risk_view, use_container_width=True)

with tab4:
    st.subheader("맞춤 가이드 일괄 보기")
    show = flt[["학번","체형정규","위험도","인바디점수","체지방률(%)","운동가이드","식단가이드"]].sort_values("학번")
    st.dataframe(show, use_container_width=True)
    # 다운로드
    buff = io.BytesIO()
    show.to_csv(buff, index=False, encoding="utf-8-sig")
    st.download_button("개인별 가이드 CSV 다운로드", data=buff.getvalue(), file_name=f"inbody_guides_{datetime.now().strftime('%Y%m%d')}.csv", mime="text/csv")

st.caption("※ 본 도구의 분류·가이드는 교육·생활지도 목적의 보조자료이며 의료적 진단이 아닙니다.")
