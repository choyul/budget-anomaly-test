import sys
from pathlib import Path
import pandas as pd

# ==================================================
# 1. 점검 기준 설정
# ==================================================

LIMITS = {
    "사무관리비": 500000,
    "행사운영비": 3000000,
    "업무추진비": 500000,
    "재료비": 1000000,
    "용역비": 10000000,
    "시설비": 20000000,
}

DEFAULT_LIMIT = 1000000

FORBIDDEN_WORDS = [
    "주류",
    "담배",
    "상품권",
    "유흥",
    "골프",
    "명품",
    "개인물품",
]

REQUIRED_COLUMNS = [
    "spend_id",
    "spend_date",
    "department",
    "vendor",
    "item",
    "amount",
    "budget_category",
    "approver",
]


# ==================================================
# 2. 입력 파일 읽기
# ==================================================

def read_input_file(file_path):
    file_path = Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError(f"입력 파일이 없습니다: {file_path}")

    if file_path.suffix.lower() == ".csv":
        return pd.read_csv(file_path)

    if file_path.suffix.lower() in [".xlsx", ".xls"]:
        return pd.read_excel(file_path)

    raise ValueError("CSV 또는 Excel 파일만 사용할 수 있습니다.")


# ==================================================
# 3. 기본 전처리
# ==================================================

def preprocess(df):
    df.columns = df.columns.str.strip()

    missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        raise ValueError(f"필수 컬럼이 없습니다: {missing_cols}")

    df = df[REQUIRED_COLUMNS].copy()

    df["spend_date"] = pd.to_datetime(df["spend_date"], errors="coerce")

    df["amount"] = (
        df["amount"]
        .astype(str)
        .str.replace(",", "", regex=False)
        .str.replace("원", "", regex=False)
        .str.strip()
    )
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0)

    text_cols = ["department", "vendor", "item", "budget_category", "approver"]
    for col in text_cols:
        df[col] = df[col].fillna("").astype(str).str.strip()

    df["spend_date_key"] = df["spend_date"].dt.strftime("%Y-%m-%d")

    return df


# ==================================================
# 4. 이상징후 결과 1건 생성 함수
# ==================================================

def make_result(row, issue_type, reason, rule_value):
    return {
        "issue_type": issue_type,
        "reason": reason,
        "rule_value": rule_value,
        "spend_id": row["spend_id"],
        "spend_date": row["spend_date_key"],
        "department": row["department"],
        "vendor": row["vendor"],
        "item": row["item"],
        "amount": int(row["amount"]),
        "budget_category": row["budget_category"],
        "approver": row["approver"],
    }


# ==================================================
# 5. 이상징후 탐지
# ==================================================

def detect_anomalies(df):
    results = []

    # 5-1. 중복 의심: vendor + amount + spend_date 동일
    dup_mask = df.duplicated(
        subset=["vendor", "amount", "spend_date_key"],
        keep=False
    ) & df["spend_date"].notna()

    for _, row in df[dup_mask].iterrows():
        results.append(make_result(
            row,
            "중복 의심",
            "vendor + amount + spend_date가 동일합니다.",
            f"{row['vendor']} / {int(row['amount']):,}원 / {row['spend_date_key']}"
        ))

    # 5-2. 한도 초과
    for _, row in df.iterrows():
        category = row["budget_category"]
        limit = LIMITS.get(category, DEFAULT_LIMIT)

        if row["amount"] > limit:
            results.append(make_result(
                row,
                "한도 초과",
                f"{category} 기준금액 {limit:,}원을 초과했습니다.",
                f"집행금액 {int(row['amount']):,}원"
            ))

    # 5-3. 주말 집행
    weekend_mask = df["spend_date"].dt.dayofweek.isin([5, 6])

    for _, row in df[weekend_mask].iterrows():
        weekday_name = "토요일" if row["spend_date"].dayofweek == 5 else "일요일"

        results.append(make_result(
            row,
            "주말 집행",
            f"집행일이 {weekday_name}입니다.",
            row["spend_date_key"]
        ))

    # 5-4. 부적절 품목
    for _, row in df.iterrows():
        matched_words = [word for word in FORBIDDEN_WORDS if word in row["item"]]

        if matched_words:
            results.append(make_result(
                row,
                "부적절 품목",
                f"금지어 포함: {', '.join(matched_words)}",
                row["item"]
            ))

    return pd.DataFrame(results)


# ==================================================
# 6. HTML 보고서 생성
# ==================================================

def create_html_report(result_df, total_count, output_path):
    if result_df.empty:
        summary_html = "<p>탐지된 이상징후가 없습니다.</p>"
        detail_html = "<p>상세 내역이 없습니다.</p>"
    else:
        summary_df = (
            result_df.groupby("issue_type")
            .size()
            .reset_index(name="count")
            .sort_values("count", ascending=False)
        )

        summary_html = summary_df.to_html(index=False, border=0)
        detail_html = result_df.to_html(index=False, border=0)

    limit_rows = ""
    for category, limit in LIMITS.items():
        limit_rows += f"<tr><td>{category}</td><td>{limit:,}원</td></tr>"

    forbidden_text = ", ".join(FORBIDDEN_WORDS)

    html = f"""
<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<title>예산 집행 이상징후 점검 보고서</title>
<style>
    body {{
        font-family: Arial, sans-serif;
        margin: 30px;
        color: #222;
        line-height: 1.6;
    }}
    h1 {{
        background: #f2f4f7;
        padding: 16px;
        border-left: 6px solid #333;
    }}
    h2 {{
        margin-top: 30px;
        border-bottom: 2px solid #ddd;
        padding-bottom: 6px;
    }}
    table {{
        border-collapse: collapse;
        width: 100%;
        margin-top: 10px;
        font-size: 14px;
    }}
    th, td {{
        border: 1px solid #ddd;
        padding: 8px;
        text-align: left;
    }}
    th {{
        background: #f7f7f7;
    }}
    .box {{
        background: #fafafa;
        border: 1px solid #ddd;
        padding: 12px;
        margin-top: 10px;
    }}
</style>
</head>
<body>

<h1>예산 집행 이상징후 점검 보고서</h1>

<div class="box">
    <p><strong>전체 지출 건수:</strong> {total_count}건</p>
    <p><strong>탐지된 이상징후 건수:</strong> {len(result_df)}건</p>
</div>

<h2>1. 탐지 규칙</h2>
<ul>
    <li>중복 의심: vendor + amount + spend_date 동일</li>
    <li>한도 초과: budget_category별 기준금액 초과</li>
    <li>주말 집행: spend_date가 토요일 또는 일요일</li>
    <li>부적절 품목: 금지어 목록 포함</li>
</ul>

<h2>2. 예산 항목별 기준금액</h2>
<table>
    <tr>
        <th>예산 항목</th>
        <th>기준금액</th>
    </tr>
    {limit_rows}
</table>
<p>기타 항목 기본 기준금액: {DEFAULT_LIMIT:,}원</p>

<h2>3. 금지어 목록</h2>
<p>{forbidden_text}</p>

<h2>4. 이상징후 요약</h2>
{summary_html}

<h2>5. 이상징후 상세 내역</h2>
{detail_html}

</body>
</html>
"""

    Path(output_path).write_text(html, encoding="utf-8")


# ==================================================
# 7. 메인 실행
# ==================================================

def main():
    if len(sys.argv) >= 2:
        input_file = sys.argv[1]
    else:
        if Path("budget_spending.xlsx").exists():
            input_file = "budget_spending.xlsx"
        elif Path("budget_spending.csv").exists():
            input_file = "budget_spending.csv"
        else:
            print("입력 파일을 찾을 수 없습니다.")
            print("같은 폴더에 budget_spending.xlsx 또는 budget_spending.csv를 넣으세요.")
            print("또는 python main.py 파일명 형식으로 실행하세요.")
            return

    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)

    df = read_input_file(input_file)
    df = preprocess(df)

    result_df = detect_anomalies(df)

    result_csv = output_dir / "anomaly_result.csv"
    result_html = output_dir / "anomaly_report.html"

    result_df.to_csv(result_csv, index=False, encoding="utf-8-sig")
    create_html_report(result_df, len(df), result_html)

    print("점검 완료")
    print(f"입력 파일: {input_file}")
    print(f"전체 지출 건수: {len(df)}건")
    print(f"이상징후 건수: {len(result_df)}건")
    print(f"CSV 결과: {result_csv}")
    print(f"HTML 보고서: {result_html}")


if __name__ == "__main__":
    main()