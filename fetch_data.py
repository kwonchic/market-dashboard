#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
시장 신호 대시보드 — 데이터 수집기
- 실행: python3 fetch_data.py  ->  data.json의 자동 지표를 최신값으로 갱신
- API 키 불필요: FRED는 공개 CSV(fredgraph.csv), 환율은 open.er-api.com, CAPE는 multpl 파싱
- 자동 갱신 대상: us.hy, us.vix, us.cape, us.real_yield, us.trend(SP500 200일선), kr.fx
- 관심 종목(watchlist): Yahoo chart, 종목별 독립 갱신 (watchlist.py)
- 수동 유지: kr.valuation/flows/bok/vol, us.breadth (무료 소스 없음 → 기존값 유지, src_date로 구분)
- 실패한 지표는 기존값을 그대로 두고 stderr에 기록 (파이프라인 전체는 계속 진행)
"""
import json, os, re, subprocess, sys, time
from datetime import datetime, timezone, timedelta

import watchlist as wl
import qqq_sma

HERE = os.path.dirname(os.path.abspath(__file__))
KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"

def fetch(url, timeout=30, browser_ua=False, https_only=False, follow_redirects=True):
    # urllib은 FRED에서 간헐 타임아웃 → curl 사용 (로컬·GitHub 러너 모두 내장)
    # FRED는 브라우저 UA를 보내면 빈 응답/차단 → 기본 curl UA 사용. multpl은 반대로 브라우저 UA 필요.
    # follow_redirects=True(기본)는 기존 동작(curl -L) 그대로다. False면 리다이렉트를 따라가지 않는다:
    # -L을 빼는 것만으론 부족하다(CURL_HOME/.curlrc의 `location`이 켜 버릴 수 있음) → -q를 '첫 옵션'으로 두어
    # 주변 curl 설정 파일을 무시하고, --no-location을 명시한다. 최종 HTTP 상태가 2xx가 아니면(3xx 포함)
    # ConnectionError — 리다이렉트 응답을 데이터로 받아들이지 않는다.
    cmd = ["curl", "-sL", "--max-time", str(timeout)] if follow_redirects else \
          ["curl", "-q", "-s", "--no-location", "--max-time", str(timeout)]
    if browser_ua:
        cmd += ["-A", UA]
    if https_only:  # --proto-redir은 리다이렉트 '스킴'만 제한한다(목적지 호스트는 검증하지 않음)
        cmd += ["--proto", "=https", "--proto-redir", "=https"]
    if not follow_redirects:
        cmd += ["-w", "\n%{http_code}"]
    r = subprocess.run(cmd + [url], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout:
        raise ConnectionError(f"curl failed ({r.returncode}): {url}")
    if follow_redirects:
        return r.stdout
    body, _, status = r.stdout.rpartition("\n")
    if not (status.isdigit() and 200 <= int(status) < 300):
        raise ConnectionError(f"unexpected HTTP status {status!r}: {url}")
    return body

def fred_series(series_id, days=400):
    """FRED 공개 CSV에서 (date, value) 리스트 반환. 결측치('.')는 제외."""
    start = (datetime.now(KST) - timedelta(days=days)).strftime("%Y-%m-%d")
    csv = fetch(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start}")
    rows = []
    for line in csv.strip().splitlines()[1:]:
        date, _, val = line.partition(",")
        val = val.strip()
        if val and val != ".":
            rows.append((date, float(val)))
    if not rows:
        raise ValueError(f"{series_id}: no data")
    return rows


def cnbc_quote(symbol):
    """CNBC quote API. FRED가 하루 늦을 때 지수 최신값 보정용."""
    url = (
        "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
        f"?symbols={symbol}&requestMethod=quick&output=json"
    )
    body = json.loads(fetch(url, browser_ua=True))
    q = body["FormattedQuoteResult"]["FormattedQuote"][0]
    raw_date = q.get("last_time") or q.get("last_timedate")
    if raw_date and re.match(r"\d{4}-\d{2}-\d{2}", raw_date):
        date = raw_date[:10]
    else:
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2})", raw_date or "")
        if not m:
            raise ValueError(f"CNBC {symbol}: date not found ({raw_date})")
        mm, dd, yy = m.groups()
        date = f"20{yy}-{int(mm):02d}-{int(dd):02d}"
    val = float(str(q["last"]).replace(",", ""))
    return date, val


def append_if_newer(rows, date, val):
    if date > rows[-1][0]:
        return rows + [(date, val)]
    if date == rows[-1][0]:
        rows = rows[:]
        rows[-1] = (date, val)
    return rows


def mmdd(date_str):
    return date_str[5:7] + "-" + date_str[8:10]

def upd_hy(d):
    date, v = fred_series("BAMLH0A0HYM2", days=30)[-1]
    bp = round(v * 100)
    label = "저점권" if bp < 300 else ("주의 구간" if bp <= 400 else "경고 구간")
    d["us"]["hy"].update({"num": bp, "val": f"{bp}bp · {label}", "src_date": mmdd(date)})

def upd_vix(d):
    rows = fred_series("VIXCLS", days=60)
    try:
        rows = append_if_newer(rows, *cnbc_quote(".VIX"))
    except Exception as e:
        print(f"[fetch warn] vix CNBC fallback skipped: {e}", file=sys.stderr)
    date, v = rows[-1]
    v_prev20 = rows[-21][1] if len(rows) >= 21 else v
    label = "잠잠" if v < 20 else ("경계" if v <= 28 else "공포")
    d["us"]["vix"].update({
        "num": round(v, 1),
        "val": f"{v:.0f} · {label}",
        "src_date": mmdd(date),
        "vix_falling": v < v_prev20,
    })

def upd_trend_us(d):
    rows = fred_series("SP500", days=420)
    try:
        rows = append_if_newer(rows, *cnbc_quote(".SPX"))
    except Exception as e:
        print(f"[fetch warn] trend CNBC fallback skipped: {e}", file=sys.stderr)
    closes = [v for _, v in rows]
    if len(closes) < 252:
        raise ValueError("SP500: not enough history for 50/200d MA and drawdown")
    ma20 = sum(closes[-20:]) / 20
    ma50 = sum(closes[-50:]) / 50
    ma_now = sum(closes[-200:]) / 200
    ma_prev = sum(closes[-220:-20]) / 200  # 약 한 달 전 200일선 (기울기 판정)
    last = closes[-1]
    date = rows[-1][0]
    high63 = max(closes[-63:])
    low63 = min(closes[-63:])
    high252 = max(closes[-252:])
    r20 = (last / closes[-21]) - 1
    dd63 = (last / high63) - 1
    reb63 = (last / low63) - 1
    dd252 = (last / high252) - 1
    above20 = last > ma20
    above50 = last > ma50
    above200 = last > ma_now
    ma200_up = ma_now > ma_prev
    golden = ma50 > ma_now
    if above200 and ma200_up:
        tone, val = "green", "상승 · 200일선 위"
    elif above200:
        tone, val = "amber", "200일선 위 · 기울기 둔화"
    else:
        tone, val = "red", "200일선 이탈"
    note = (
        f"S&P {last:,.0f} / 50일선 {ma50:,.0f} / 200일선 {ma_now:,.0f} · "
        f"63일 고점대비 {dd63*100:.1f}% · 20일 {r20*100:.1f}%"
    )
    d["us"]["trend"].update({
        "num": 1 if tone == "green" else 0,
        "val": val,
        "tone": tone,
        "note": note,
        "src_date": mmdd(date),
        "above20": above20,
        "above50": above50,
        "above200": above200,
        "ma200_up": ma200_up,
        "golden": golden,
        "dd63": round(dd63, 4),
        "reb63": round(reb63, 4),
        "dd252": round(dd252, 4),
        "r20": round(r20, 4),
    })

def upd_fx(d):
    body = json.loads(fetch("https://open.er-api.com/v6/latest/USD"))
    v = round(body["rates"]["KRW"])
    label = "안정" if v < 1350 else ("약세" if v <= 1520 else "급락 경고")
    d["kr"]["fx"].update({"num": v, "val": f"~{v:,}원 · {label}",
                          "src_date": datetime.now(KST).strftime("%m-%d")})
    d["kr"]["fx"].pop("note", None)

def upd_real_yield(d):
    date, v = fred_series("DFII10", days=30)[-1]
    label = "우호" if v < 1.5 else ("부담" if v <= 2.5 else "강한 부담")
    d["us"]["real_yield"].update({
        "num": round(v, 2),
        "val": f"{v:.2f}% · {label}",
        "src_date": mmdd(date),
    })

def upd_cape(d):
    html = fetch("https://www.multpl.com/shiller-pe/table/by-month", browser_ua=True)
    m = re.search(r'Current Shiller PE Ratio is ([\d.]+)', html)
    if not m:
        raise ValueError("multpl: CAPE value not found")
    v = float(m.group(1))
    label = "매우 비쌈" if v > 40 else ("비쌈" if v >= 38 else "보통")
    d["us"]["cape"].update({"num": v, "val": f"{label} · CAPE {v:.1f}",
                            "src_date": datetime.now(KST).strftime("%m-%d")})

def upd_watchlist(d, fetcher=None, now_ts=None):
    """관심 종목 3개를 종목별로 독립 갱신(Yahoo chart, 키 불필요). 실패 종목은 이전 값을 stale로 보존."""
    # 리다이렉트는 따라가지 않는다: build_chart_url은 '최초' URL(정확히 query1.finance.yahoo.com)만 검증하므로
    # 다른 호스트로 보내는 3xx를 따라가면 그 검증이 무의미해진다. 3xx는 fetch가 실패로 처리 → 이전값 stale/unavailable.
    fetcher = fetcher or (lambda url: fetch(url, browser_ua=True, https_only=True, follow_redirects=False))
    log = lambda msg: print(msg, file=sys.stderr)
    now_ts = int(time.time()) if now_ts is None else now_ts
    d["watchlist"] = wl.refresh_watchlist(fetcher, d.get("watchlist"), now_ts, log)

def upd_qqq(d):
    try:
        body = fetch(qqq_sma.URL, timeout=15, browser_ua=True, https_only=True, follow_redirects=False)
        fresh = qqq_sma.levels(json.loads(body), datetime.now(timezone.utc))
        if fresh["quote_at"] < (d.get("qqq") or {}).get("quote_at", ""):
            raise ValueError("older QQQ quote")
        d["qqq"] = fresh
    except Exception:
        d["qqq"] = {**(d.get("qqq") or {}), "status": "stale"}
        raise


STEPS = [("hy", upd_hy), ("vix", upd_vix), ("trend_us", upd_trend_us),
         ("real_yield", upd_real_yield), ("fx", upd_fx), ("cape", upd_cape),
         ("watchlist", upd_watchlist), ("qqq", upd_qqq)]

def main():
    path = os.path.join(HERE, "data.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    ok, failed = [], []
    for name, fn in STEPS:
        try:
            fn(data)
            ok.append(name)
        except Exception as e:
            failed.append(name)
            print(f"[fetch fail] {name}: {e}", file=sys.stderr)
    now = datetime.now(KST)
    data["asOf"] = now.strftime("%Y-%m-%d")
    # 페이지 생성 시각. 국내 수급(kr.flows)은 여기서 갱신하지 않으므로 화면은 수급 기준일을 따로 판정한다.
    data["generatedAt"] = now.isoformat(timespec="seconds")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"updated: {', '.join(ok) or '없음'} / kept previous: {', '.join(failed) or '없음'}")
    print("manual (기존값 유지): us.breadth, kr.valuation, kr.flows, kr.bok, kr.vol")

if __name__ == "__main__":
    main()
