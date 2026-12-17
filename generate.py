#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
시장 신호 대시보드 — Phase 2 제너레이터 (규칙 엔진 · 정적 렌더링판)
- 네트워크 접속 없음(순수 계산). 데이터는 data.json에서 읽는다.
- 실행: python3 generate.py  ->  dashboard.html 생성
- 중요: 데이터를 HTML에 직접 박아 렌더링하고, 탭 전환·설명 펼치기는 순수 CSS로 처리한다.
        관심 종목 상세 팝업만 외부 통신 없는 최소 인라인 JS를 사용한다.
"""
import json, os, re, html as _html

import watchlist as wl
import kr_flows as kf

HERE = os.path.dirname(os.path.abspath(__file__))

# ── 1) 규칙(기준값) : 숫자 지표는 임계값으로 tone 자동 판정 ───────────────
def tone_cape(v):    return "red" if v > 40 else ("amber" if v >= 38 else "green")
def tone_hy(v):      return "green" if v < 300 else ("amber" if v <= 400 else "red")
def tone_vix(v):     return "green" if v < 20 else ("amber" if v <= 28 else "red")
def tone_breadth(v): return "green" if v >= 55 else ("amber" if v >= 40 else "red")
def tone_fx(v):      return "green" if v < 1350 else ("amber" if v <= 1520 else "red")
def tone_real_yield(v): return "green" if v < 1.5 else ("amber" if v <= 2.5 else "red")
AUTO_RULES = {"cape":tone_cape,"hy":tone_hy,"vix":tone_vix,"breadth":tone_breadth,"fx":tone_fx,"real_yield":tone_real_yield}

# ── 2) 지표 정적 메타 ────────────────────────────────────────────────────
META = {
 "us": {
  "trend":{"name":"추세 (200일 평균선)","orig":"200-day moving average",
    "help":"주가가 200일 평균선 위이고 선이 우상향이면 '건강한 상승'이라 눌릴 때 사 모음. 200일선·50일선 모두 위면 상승 추세 확인.",
    "thr":"주가 &gt; 우상향 200일선 → 사 모으기 / 이탈+꺾임 → 전부 팔기 1차조건","sec":"core"},
  "cape":{"name":"주가 비쌈 정도","orig":"CAPE (경기조정 주가수익비율)",
    "help":"최근 10년 평균 이익 대비 주가가 몇 배인지. 40배대는 역사적 상단권(최고 44배, 닷컴버블급). 단기 방향은 못 맞히지만, 비쌀수록 앞으로 10년 수익이 낮고 폭락 시 낙폭이 큼. '사지 마'가 아니라 '조금씩 사라'.",
    "thr":"38 초과 → 조금씩 팔기 켜짐 / 40 초과 → 신규는 1/3씩만","sec":"core"},
  "hy":{"name":"신용 불안 (회사채 위험 프리미엄)","orig":"HY OAS (하이일드 스프레드)",
    "help":"위험한 회사채에 투자자가 얼마나 더 높은 이자를 요구하는지. 낮으면 시장이 안심(=매수 방해 없음), 저점에서 벌어지기 시작하면 하락의 조기경고. 주가보다 2~4주 앞서 움직이는 편.",
    "thr":"300 미만 우호 · 300~400 주의 · 400 초과 경고","sec":"core"},
  "breadth":{"name":"상승 종목 폭","orig":"breadth (시장 폭)",
    "help":"지수는 신고가인데 오르는 종목 수가 줄면 위험(소수 대형주만 견인). 200일선 위 종목 비율이 높고 넓어지는 중이면 꼭대기 징후 아님.",
    "thr":"지수 신고가인데 오르는 종목↓ 또는 평균선 위&lt;50% → 경고","sec":"core"},
  "vix":{"name":"공포지수","orig":"VIX",
    "help":"시장이 얼마나 겁먹었는지. 낮게 잠잠하다가 갑자기 튀는 '분위기 전환'이 추세 종료와 자주 겹침. 추세·신용과 같이 볼 때 전부 팔기 신호.",
    "thr":"28 초과 + 평균선 이탈 + 신용 400 초과 중 2개 → 전부 팔기","sec":"more"},
  "real_yield":{"name":"실질금리","orig":"10Y TIPS yield (DFII10)",
    "help":"물가를 뺀 미국 10년 금리. 높을수록 미래 이익을 현재가치로 할인하는 부담이 커져 성장주·AI·반도체 같은 고밸류 주식에 압박이 됩니다. CAPE가 높은 구간에서는 특히 같이 봐야 합니다.",
    "thr":"1.5% 미만 우호 · 1.5~2.5% 부담 · 2.5% 초과 강한 부담","sec":"more"},
 },
 "kr": {
  "trend":{"name":"추세 (200일 평균선)","orig":"200-day moving average",
    "help":"코스피가 200일 평균선 위·우상향이면 사 모음. 다만 하루 ±6% 급등락이라 선 위여도 변동성 자체가 리스크 → 변동성은 별도 지표로 관리.",
    "thr":"주가 &gt; 우상향 200일선 → 사 모으기 / 이탈+꺾임 → 전부 팔기 1차조건","sec":"core"},
  "valuation":{"name":"주가 비쌈 정도","orig":"12개월 선행 PER · PBR",
    "help":"내년 예상 이익 대비 주가. 반도체 이익이 빨리 늘어 선행 PER은 낮게(저평가처럼) 보이지만, '싸다'는 건 실적 정점에 기댄 것 → 사이클 꺾이면 순식간에 비싸짐(그래서 초록 아닌 노랑). PBR은 사상 첫 2배 돌파.",
    "thr":"선행 PER 낮음=우호이나, 이익 정점 의존 → 중립+경고","sec":"core"},
  "flows":{"name":"외국인 수급","orig":"Foreign net buying",
    "help":"한국 증시는 외국인 자금 비중이 커서 이들의 매매가 유동성의 핵심. 순매수면 우호, 대규모 순매도 전환이면 경고. 하루 단위로 크게 출렁임.",
    "thr":"순매수 지속=우호 / 순매도 전환=경고","sec":"core"},
  "fx":{"name":"원달러 환율","orig":"USD/KRW",
    "help":"원화가 약하면 외국인 자금이 빠질 유인이 커짐(환손실). 한국 유동성의 핵심 변수라 외국인 수급과 짝으로 봐야 함.",
    "thr":"1,350 미만 우호 · ~1,520 주의 · 초과 경고(원화 급락)","sec":"core"},
  "bok":{"name":"통화정책 (한은 기준금리)","orig":"BOK base rate",
    "help":"중앙은행이 금리를 올리면 시중 돈을 죄는 것(주식엔 역풍). 인하 전환은 우호. 반도체 호황·물가·환율이 인상 명분.",
    "thr":"인상 = 유동성 역풍 / 인하 전환 = 우호","sec":"more"},
  "vol":{"name":"변동성 (코스피 급등락)","orig":"realized volatility",
    "help":"코스피가 하루걸러 급등락하고 사이드카가 발동하면, 방향과 별개로 변동성 자체가 큰 리스크. 당국이 개입할 정도면 켜짐.",
    "thr":"일간 변동 급확대·사이드카 잦음 → 소액·분할 대응","sec":"more"},
 },
}

SUPPORT = {"trend","hy","breadth","flows"}
PRESSURE_PTS = {
 "cape":{"amber":6,"red":12},"valuation":{"amber":6,"red":12},
 "vix":{"amber":5,"red":10},"real_yield":{"amber":4,"red":8},"fx":{"amber":4,"red":8},
 "bok":{"amber":3,"red":6},"vol":{"amber":4,"red":8},
 "breadth":{"amber":4,"red":8},"hy":{"amber":5,"red":10},
 "flows":{"amber":5,"red":8},"trend":{"amber":6,"red":12},
}
BANDS = [(20,"적극 매수","green"),(40,"매수","green"),(62,"보유","amber"),
         (82,"조금씩 매도","amber"),(101,"전량 매도","red")]
def band(pos):
    for hi,label,tone in BANDS:
        if pos < hi: return label,tone
    return "전량 매도","red"

def resolve_tone(mkt,key,d):
    if d.get("auto") and key in AUTO_RULES: return AUTO_RULES[key](d["num"])
    return d.get("tone","gray")

def compute_us_position(inds):
    """미국장 전환점 룰 v2.

    기존 룰은 200일선 확인형이라 상승 초입 매수가 늦고, 고점에서 50일선이
    꺾이는 구간도 '보유'로 남는 문제가 있었다. v2는 두 전환 조건을 별도 반영한다.
    - 저점 회복: 63일 저점 대비 +8% 이상, 20일 수익률 양수, VIX 하락, 50일선 회복
    - 고점 꺾임: 50일선 이탈, 20일 수익률 음수, 63일 고점 대비 -3% 이상, 고밸류/변동성 부담
    """
    pos = 50.0
    tr = inds.get("trend", {})
    hy = inds.get("hy", {})
    vix = inds.get("vix", {})
    real = inds.get("real_yield", {})
    cape = inds.get("cape", {})
    breadth = inds.get("breadth", {})

    t = tr.get("tone")
    if t == "green": pos -= 8
    elif t == "amber": pos += 4
    elif t == "red": pos += 12

    if tr.get("above50") is True: pos -= 7
    elif tr.get("above50") is False: pos += 8
    if tr.get("golden") is True: pos -= 4

    for key, v in (("hy", hy), ("breadth", breadth)):
        vt = v.get("tone")
        if vt == "green": pos -= 4
        pos += PRESSURE_PTS.get(key, {}).get(vt, 0)

    vt = vix.get("tone")
    if vt == "green": pos -= 2
    elif vt == "amber": pos += 4
    elif vt == "red": pos += 10
    if vix.get("vix_falling") is True:
        pos -= 4

    rt = real.get("tone")
    if rt == "green": pos -= 2
    elif rt == "amber": pos += 4
    elif rt == "red": pos += 8

    ct = cape.get("tone")
    if ct == "amber": pos += 5
    elif ct == "red": pos += 8

    # 저점 신호: 추세 확인을 기다리면 2020/2022 같은 바닥을 놓친다.
    # 252일 고점 대비 -20% 이상 + VIX 30 이상이면 공포 저점으로 보고 적극매수권으로 강제 이동.
    capitulation = (
        (tr.get("dd252") or 0) <= -0.20
        and (vix.get("num") or 0) >= 30
        and ct != "red"
    )
    exit_hits = sum(1 for k in ("trend", "vix", "hy") if inds.get(k, {}).get("tone") == "red")
    if capitulation:
        return 14, exit_hits

    recovery = (
        tr.get("above50") is True
        and (tr.get("reb63") or 0) >= 0.08
        and (tr.get("r20") or 0) > 0
        and vix.get("vix_falling") is True
    )
    if recovery:
        pos -= 14

    rollover = (
        tr.get("above50") is False
        and (tr.get("r20") or 0) < 0
        and (tr.get("dd63") or 0) <= -0.03
        and (vt in ("amber", "red") or vix.get("vix_falling") is False)
        and ct in ("amber", "red")
    )
    if rollover:
        pos = max(pos, 84)

    exit_hits = sum(1 for k in ("trend", "vix", "hy") if inds.get(k, {}).get("tone") == "red")
    # 공포 저점은 추세/VIX가 동시에 red라 기존 exit override에 덮이기 쉽다.
    # 목적: 과거 저점 신호에서는 '매수', 시스템 리스크 중첩에서는 '전량 매도'.
    if exit_hits >= 2 and not capitulation:
        pos = max(pos, 88)
    return max(8, min(92, round(pos))), exit_hits


def compute(mkt,data):
    inds={}
    for key,meta in META[mkt].items():
        d=data[mkt][key]; inds[key]={**meta,**d,"tone":resolve_tone(mkt,key,d)}
    if mkt == "kr" and "flows" in inds:
        _gate_flows(inds["flows"], data)
    if mkt == "us":
        pos, exit_hits = compute_us_position(inds)
        return inds, pos, exit_hits
    pos=50.0
    for key,v in inds.items():
        t=v["tone"]
        if key in SUPPORT and t=="green": pos-=4
        pos+=PRESSURE_PTS.get(key,{}).get(t,0)
    exit_hits=sum([1 if inds.get(k,{}).get("tone")=="red" else 0 for k in ("trend","vix","hy")])
    pos = 88 if exit_hits>=2 else min(pos,78)
    pos=max(8,min(92,round(pos)))
    return inds,pos,exit_hits

FLOWS_STATE_TEXT = {"fresh": "최신", "delayed": "지연", "stale": "갱신 실패·오래됨", "unknown": "기준일 확인 필요", "invalid": "잘못된 기준일"}

def _gate_flows(v, data):
    """수급 기준일(연도 포함)과 페이지 생성 시각을 분리해 신선도 판정.

    asOf(오늘)만으로 수급을 최신으로 보지 않는다. stale/unknown이면 판단(미터)에서 제외(tone=gray)하고
    값 앞에 경고를 붙인다. 이전 값 자체는 수정하지 않는다.
    """
    now = kf.parse_generated(data)
    st = kf.flows_freshness(v, now) if now else {"state": "unknown", "expected": None, "src": v.get("src_date_iso")}
    v["fresh"] = st
    basis = v.get("src_date_iso") or (f'{v.get("src_date","?")} (연도 미상)')
    w = v.get("window") or {}
    rng = f' · {w["start"]}~{w["end"]} · {w["trading_days"]}거래일' if w.get("start") and w.get("end") else ""
    label = FLOWS_STATE_TEXT.get(st["state"], "기준일 확인 필요")
    extra = ""
    if v.get("collect_status") == "failed":
        extra = f' · 마지막 수집 실패 {_html.escape(str(v.get("last_attempt_at") or ""))}'
    v["basis_text"] = f'수급 기준일 <b>{_html.escape(str(basis))}</b>{_html.escape(rng)}'
    if st["state"] in ("stale", "unknown", "invalid") or (st["state"] == "delayed"):
        exp = f' · 기대 기준일 {st["expected"]}' if st.get("expected") else ""
        v["warn_html"] = (f'<span class="flows-warn {st["state"]}">⚠ 외국인 수급 {label} · '
                          f'{v["basis_text"]}{exp}{extra} · 최신 판단 근거로 쓰지 마세요</span>')
    if st["state"] in ("stale", "unknown", "invalid"):
        v["judge_tone"] = v["tone"]
        v["tone"] = "gray"
        v["val"] = f'⚠ {label} · (이전 값) {v.get("val","")}'

# ── 3) HTML 조각 렌더 ────────────────────────────────────────────────────
def esc(s): return s  # 메타는 신뢰된 소스라 그대로 사용(의도된 인라인 태그 포함)

def row_html(v):
    note = f"  <i style='color:#5C6C82'>({v['note']})</i>" if v.get("note") else ""
    if v.get("basis_text"):
        note += f"<br><span class='basis'>{v['basis_text']}</span>"
    if v.get("warn_html"):
        note += f"<br>{v['warn_html']}"
    return (f'<details class="drow">'
            f'<summary><span class="dot {v["tone"]}"></span>'
            f'<span class="dname">{v["name"]}</span>'
            f'<span class="dval {v["tone"]}">{v["val"]}</span>'
            f'<span class="caret">설명</span></summary>'
            f'<div class="help"><span class="orig">원어 · {v["orig"]}</span><br>'
            f'{v["help"]}{note}<span class="thr">▸ 기준값: {v["thr"]}</span></div>'
            f'</details>')

def sline_html(v):
    cls={"green":"now-green","amber":"now-amber","red":"now-red"}.get(v["tone"],"")
    nm=v["name"].split(" (")[0]
    return (f'<div class="sline"><b>{nm}</b> — <span class="{cls}">{v["val"]}</span>. '
            f'<span class="th">{v["thr"]}</span></div>')

def stance_of(mkt,pos,data=None):
    if mkt=="us":
        label, tone = band(pos)
        if label in ("조금씩 매도", "전량 매도"):
            text1 = ' · <span class="tone-amber">고점 꺾임 경계</span>' if label == "조금씩 매도" else ' · <span class="tone-red">위험 신호 중첩</span>'
            directive = (
                "추세는 아직 <b>200일선 위</b>지만, <b>50일선 이탈</b>·<b>20일 수익률 음수</b>·"
                "<b>고점 대비 하락</b>이 겹쳤다. CAPE와 실질금리 부담도 높아 신규 매수보다 "
                "<b>비중 축소·현금 확보</b> 쪽이 우선."
            )
        elif label in ("매수", "적극 매수"):
            text1 = ' · <span class="tone-green">저점 회복 신호</span>'
            directive = (
                "저점 대비 반등, 50일선 회복, VIX 하락이 함께 나타난 <b>상승 전환 후보</b>. "
                "바닥을 맞히는 신호가 아니라 확인 후 <b>분할 진입</b> 신호로 본다."
            )
        else:
            text1 = ' · 신규는 <span class="tone-amber">조금씩</span> (주가 비쌈)'
            directive = (
                "추세·신용은 아직 무너지지 않았지만 <b>주가가 역사적으로 비싸고</b> "
                "실질금리 부담이 남아 있다. 큰 방향은 보유, 신규는 천천히."
            )
        return {"text0":label.replace(" ",""),"text1":text1,
          "directive":directive,
          "caveat":"핵심 지표 라이브 반영. 미터·색은 전환점 룰 v2로 자동 산출(베타)."}
    kr=data.get("kr", {}) if isinstance(data,dict) else {}
    flows=kr.get("flows",{}).get("val","외국인 수급 경고")
    _fl=dict(kr.get("flows",{}))
    _gate_flows(_fl, data)
    if _fl["fresh"]["state"] in ("stale","unknown","invalid"):
        flows_part = f'외국인 수급은 <b>기준일 {_html.escape(str(_fl.get("src_date_iso") or _fl.get("src_date","?")))} 이후 미갱신</b>이라 판단에서 제외했고'
    else:
        flows_part = f'토스증권 실측상 <b>{flows}</b>'
    fx=kr.get("fx",{}).get("val","원화 약세")
    vol=kr.get("vol",{}).get("val","변동성 확대")
    pbr=kr.get("samsung_pbr",{})
    bok=kr.get("bok",{})
    pbr_txt=f" · 삼성전자 PBR {pbr.get('num'):.2f}배" if isinstance(pbr.get("num"), (int,float)) else ""
    bok_txt = f"한은 기준금리 {bok.get('num'):.2f}%" if isinstance(bok.get("num"), (int,float)) else "한은 기준금리"
    if "인상" in str(bok.get("val", "")):
        bok_txt += " 인상"
    return {"text0":band(pos)[0].replace(" ",""),"text1":' · <span class="tone-amber">소액·분할 방어</span>',
      "directive":f"주가는 여전히 <b>싼 편</b>(선행 PER 6.4배)이나, {flows_part}·"
                  f"<b>{bok_txt}</b>·<b>{fx}</b>·<b>{vol}</b>이 겹쳐 방어적{pbr_txt}. "
                  "추세는 아직 안 깨졌으니 전량 청산이 아니라 <b>비중 축소·소액 분할</b>.",
      "caveat":"미터·색은 기준값 규칙으로 자동 산출(베타). 가중치는 튜닝 대상."}

def tiles_html(mkt,inds,exit_hits):
    trim=sum(1 for k,v in inds.items() if k in ("cape","valuation") and v["tone"] in ("amber","red"))
    if mkt=="us":
        T=[("buy","사 모으기","BUY · 누적","우호","g","방해요인 0 · 비싸서 조금씩만"),
           ("trim","조금씩 팔기","TRIM · 트림",f"깃발 {trim}","a","주가 비쌈 켜짐"),
           ("exit","전부 팔기","EXIT · 전량","안전" if exit_hits<2 else "경고","g" if exit_hits<2 else "r",f"위험 신호 {exit_hits} / 3")]
    else:
        fl=inds.get("flows",{})
        fl_state=(fl.get("fresh") or {}).get("state")
        if fl_state in ("stale","unknown","invalid"):
            buy_meta="싸지만 외국인 수급 최신 기준일 미확인"
        elif fl.get("tone")=="green":
            buy_meta="싸고 외국인 순매수 지속"
        elif fl.get("tone")=="red":
            buy_meta="싸지만 외국인 순매도 지속"
        else:
            buy_meta="싸지만 외국인 순매수/도 전환 구간"
        T=[("buy","사 모으기","BUY · 누적","조건부","a",buy_meta),
           ("trim","조금씩 팔기","TRIM · 트림","주의","a","긴축·환율·변동성 부담"),
           ("exit","전부 팔기","EXIT · 전량","추세 유지","g","200일선 이탈은 아직 아님")]
    cells="".join(f'<div class="tile {c}"><div class="tname">{n}</div><div class="torig">{o}</div>'
                  f'<div class="big {tn}">{b}</div><div class="tmeta">{m}</div></div>' for c,n,o,b,tn,m in T)
    return f'<div class="tiles">{cells}</div>'

def meter_html(pos):
    zone=round(pos/25)
    labels=["적극<br>매수","매수","보유","조금씩<br>매도","전량<br>매도"]
    spans="".join(f'<span class="{"act" if i==zone else ""}">{t}</span>' for i,t in enumerate(labels))
    return (f'<div class="meter-track"><div class="meter-marker" style="left:{pos}%"></div></div>'
            f'<div class="meter-scale">{spans}</div>')

def pm_guardian_html(mkt, inds, pos, exit_hits, data, st):
    """기본 판단을 덮지 않는 판단 보정 메모.

    목적:
    - 새 매수/매도 판단을 추가하지 않는다.
    - 기본 신호를 어떻게 덜 과신할지 한 문장으로 보정한다.
    - 지표 충돌과 오래된 지표만 보조로 보여준다.
    """
    tones = {k: v.get("tone", "gray") for k, v in inds.items()}
    red = [inds[k]["name"].split(" (")[0] for k, t in tones.items() if t == "red"]
    amber = [inds[k]["name"].split(" (")[0] for k, t in tones.items() if t == "amber"]
    green = [inds[k]["name"].split(" (")[0] for k, t in tones.items() if t == "green"]
    stale = []
    asof = str(data.get("asOf", ""))
    mmdd = ""
    if len(asof) >= 10:
        mmdd = asof[5:7] + "-" + asof[8:10]
    for k, v in inds.items():
        sd = str(v.get("src_date", ""))
        if sd and mmdd and not sd.endswith(mmdd) and not sd.endswith(mmdd.replace("-", "/")):
            if sd.startswith("07-") or sd.startswith("07/"):
                stale.append(inds[k]["name"].split(" (")[0])
    fl_state = (inds.get("flows", {}).get("fresh") or {}).get("state")
    if fl_state in ("stale", "unknown", "invalid", "delayed"):
        nm = inds["flows"]["name"].split(" (")[0]
        if nm not in stale:
            stale.insert(0, nm)

    conflict = []
    if mkt == "us":
        if tones.get("trend") == "green" and tones.get("cape") in ("amber", "red"):
            conflict.append("추세는 우호적이나 밸류에이션 부담이 큼")
        if tones.get("hy") == "green" and tones.get("real_yield") in ("amber", "red"):
            conflict.append("신용시장은 안정적이나 실질금리 부담이 남음")
    else:
        if tones.get("trend") == "green" and tones.get("vol") == "red":
            conflict.append("200일 추세는 유지되지만 변동성은 위험권")
        if tones.get("valuation") == "amber" and tones.get("bok") == "red":
            conflict.append("싸 보이는 밸류에이션과 긴축 부담이 충돌")
        if tones.get("flows") in ("amber", "red") and tones.get("fx") in ("amber", "red"):
            conflict.append("외국인 수급과 환율이 동시에 부담")

    score = len(red) * 2 + len(amber) + len(conflict) * 2 + len(stale) + (2 if exit_hits >= 2 else 0)
    if score >= 8:
        caution, cls = "과신 금지", "red"
    elif score >= 4:
        caution, cls = "보정 필요", "amber"
    else:
        caution, cls = "해석 유지", "green"

    base_signal = st["text0"]
    if mkt == "us":
        if base_signal in ("매수", "적극매수"):
            final_read = "적립은 유지하되, 신규 매수는 작게 나눠서 본다."
        elif base_signal == "보유":
            final_read = "방향을 새로 정하기보다 기존 비중을 유지하고 다음 갱신을 본다."
        elif base_signal == "조금씩매도":
            final_read = "전량 청산 신호는 아니며, 과열 부담만 일부 줄인다."
        else:
            final_read = "위험 신호가 겹친 구간이라 방어를 우선한다."
    else:
        if base_signal in ("매수", "적극매수"):
            final_read = "싸 보이더라도 환율·수급을 확인하며 소액 분할만 본다."
        elif base_signal == "보유":
            final_read = "싼 가격과 불안 요인이 섞여 있어 관찰을 우선한다."
        elif base_signal == "조금씩매도":
            final_read = "전량 청산이 아니라 변동성 때문에 비중을 낮춰 방어한다."
        else:
            final_read = "추세 훼손과 외부 변수가 겹치면 방어를 우선한다."

    def pill(label, items, tone):
        if not items:
            return ""
        txt = ", ".join(items[:3]) + (" 외" if len(items) > 3 else "")
        return f'<div class="pm-pill {tone}"><b>{label}</b><span>{txt}</span></div>'

    conflict_html = "".join(f'<li>{_html.escape(x)}</li>' for x in conflict[:3]) or "<li>큰 충돌 없음</li>"
    stale_html = "".join(f'<li>{_html.escape(x)}</li>' for x in stale[:3]) or "<li>월 단위로 오래된 핵심 지표 없음</li>"
    return f'''<div class="pm-card">
    <div class="pm-head"><span class="eyebrow">판단 보정 메모</span><span class="pm-conf {cls}">{caution}</span></div>
    <div class="pm-verdict"><b>최종 해석:</b> {final_read}</div>
    <div class="pm-grid">
      {pill("위험", red, "red")}{pill("주의", amber, "amber")}{pill("우호", green, "green")}
    </div>
    <div class="pm-cols"><div><b>왜 조심해야 하나</b><ul>{conflict_html}</ul></div><div><b>오래된 지표</b><ul>{stale_html}</ul></div></div>
    <div class="pm-note">보정 메모는 위의 기본 신호를 덮지 않습니다. 매수·매도 지시가 아니라, 현재 신호를 얼마나 조심스럽게 읽을지 알려주는 안전장치입니다.</div>
  </div>'''

def pane_html(mkt,data):
    inds,pos,exit_hits=compute(mkt,data)
    order=list(META[mkt].keys())
    core="".join(row_html(inds[k]) for k in order if inds[k]["sec"]=="core")
    more="".join(row_html(inds[k]) for k in order if inds[k]["sec"]=="more")
    summary="".join(sline_html(inds[k]) for k in order)
    st=stance_of(mkt,pos,data)
    badge = ""
    if mkt=="kr":
        pbr=data.get("kr",{}).get("samsung_pbr",{})
        pbr_badge=""
        if isinstance(pbr.get("num"), (int,float)):
            pbr_badge=(f'<span class="badge pbr-badge">◆ 삼성전자 PBR {pbr["num"]:.2f}배 · '
                       f'PBR≤1.0 강매수 기준 · {pbr.get("source","Valueline")} {pbr.get("src_date","")}</span>')
        bok=data.get("kr",{}).get("bok",{})
        bok_rate = f"{bok.get('num'):.2f}%" if isinstance(bok.get("num"), (int,float)) else str(bok.get("val", "확인 필요"))
        bok_date = str(bok.get("src_date", ""))
        bok_val = str(bok.get("val", ""))
        bok_badge = f'<span class="badge">◆ 한은 기준금리 {bok_rate} · {bok_date} {bok_val}</span>'
        badge = '<div id="badgeWrap">'+bok_badge+pbr_badge+'</div>'
    gen_dt = kf.parse_generated(data)
    asof=f'데이터 기준 · <b>{data.get("asOf","")}</b> (페이지 생성일)'
    if data.get("generatedAt") and gen_dt:
        asof+=f'<br>페이지 생성 · <b>{gen_dt.astimezone(kf.KST).strftime("%Y-%m-%d %H:%M KST")}</b>'
    if mkt=="kr":
        fl=inds.get("flows",{})
        asof+=f'<br>{fl.get("basis_text","수급 기준일 확인 필요")}'
        if fl.get("warn_html"):
            asof+=f' · <span class="flows-warn {fl["fresh"]["state"]}">{FLOWS_STATE_TEXT.get(fl["fresh"]["state"])}</span>'
    asof+='<br>지표별 기준일은 각 항목 참고 · 갱신 · 평일 08:30 · 16:00 · 21:30 KST · 23:50 백업'
    mkt_name=f'{"미국" if mkt=="us" else "국내"} 증시 · 현재 판단'
    srcs={"us":"SRC · CAPE=multpl/Shiller · 신용(HY OAS)=FRED:BAMLH0A0HYM2 · VIX=FRED:VIXCLS · 실질금리=FRED:DFII10 · 추세/상승폭=시장데이터",
          "kr":"SRC · 국내 가격/수급/환율/변동성=토스증권 Open API · 삼성전자 PBR=Valueline · 기준금리=한국은행 · 선행PER=근사(수동)"}[mkt]
    disc={"us":"이 대시보드는 객관적 지표를 규칙에 대조해 보여주는 참고 도구이며, 재무·투자 조언이 아닙니다. 최종 판단과 책임은 이용자 본인에게 있습니다. 미터·색은 기준값 규칙 기반 자동 산출(베타)이며 가중치는 검증·튜닝 대상입니다.",
          "kr":"이 대시보드는 객관적 지표를 규칙에 대조해 보여주는 참고 도구이며, 재무·투자 조언이 아닙니다. 최종 판단과 책임은 이용자 본인에게 있습니다. 한국은 미국과 지표 구성이 다릅니다(환율·외국인 수급 비중 큼). 선행 PER 등 일부는 수동/근사값입니다."}[mkt]
    return f'''<section class="pane pane-{mkt}">
  <div class="hero">
    <div class="top"><div class="eyebrow">{mkt_name}</div><div class="asof">{asof}</div></div>
    {badge}
    <div class="stance-label"><span class="tone-{band(pos)[1]}">{st["text0"]}</span>{st["text1"]}</div>
    <div class="stance-directive">{st["directive"]}</div>
    {meter_html(pos)}
    <div class="caveat"><i>◈</i><span>{st["caveat"]}</span></div>
    {pm_guardian_html(mkt,inds,pos,exit_hits,data,st)}
  </div>
{qqq_card(data) if mkt=="us" else ""}
  {tiles_html(mkt,inds,exit_hits)}
  <div class="section-h"><span class="eyebrow">핵심 지표 · 눌러서 설명</span><span class="rule"></span></div>
  <div class="detail">{core}</div>
  <details class="more-wrap"><summary class="more-btn">＋ 보조 지표 더보기</summary>
    <div class="detail" style="margin-top:10px">{more}</div></details>
  <div class="section-h"><span class="eyebrow">요약 · 기준값</span><span class="rule"></span></div>
  <div class="summary">{summary}</div>
  <div class="disclaimer">{disc}</div>
  <div class="srcs">{srcs}</div>
</section>'''


# ── 3-1) 관심 종목 일일 리포트 (규칙 기반 · AI 아님) ────────────────────────
_e = _html.escape
W_LABEL_CLASS = {"우호": "w-fav", "관망": "w-wait", "주의": "w-warn"}
W_FRESH_TEXT = {"fresh": "최신", "delayed": "지연", "stale": "갱신 실패", "unavailable": "데이터 없음", "unknown": "날짜 확인 필요"}
W_LIMITS = [
    "출처: Yahoo Finance chart(키 불필요). 지연·누락될 수 있으며, 거래소 휴장·정정으로 값이 바뀔 수 있습니다.",
    "기준일은 마지막 일봉의 거래소 현지 거래일입니다. 데이터 기준일에서 4일 이내면 '최신', 그보다 오래되면 '지연'으로 표시합니다.",
    "거래량 비율 = 최신 거래량 ÷ 직전 20거래일 평균. 진행 중인 장의 미완성 일봉은 계산에서 제외합니다.",
    "조회나 검증에 실패하면 이전 값을 '갱신 실패'로 표시해 보존하며 기준일은 바꾸지 않습니다. 이전 값도 없으면 '데이터 없음'입니다.",
    "뉴스·실적·목표가·매매 시점은 다루지 않습니다. 점수는 과거 가격 흐름의 요약일 뿐 예측이 아닙니다.",
]


def _wnum(v):
    return float(v) if wl.is_num(v) else None


def _wprice(v, cur):
    v = _wnum(v)
    if v is None:
        return "—"
    return f"{v:,.0f}" if cur == "KRW" else f"{v:,.2f}"


def _wpct(v):
    v = _wnum(v)
    return "—" if v is None else f"{v * 100:+.1f}%"


def _wtone(v):
    v = _wnum(v)
    return "" if v is None or v == 0 else ("pos" if v > 0 else "neg")


def _wview(item, symbol, name):
    """데이터 항목 -> 렌더용 뷰. 신뢰할 수 없으면 None(= 데이터 없음 카드)."""
    if not isinstance(item, dict) or item.get("symbol") != symbol:
        return None
    score = item.get("score")
    if (item.get("status") not in ("ok", "stale") or item.get("label") not in wl.LABELS
            or not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 100
            or not wl._valid_date(item.get("src_date")) or _wnum(item.get("close")) in (None, 0.0)):
        return None
    nm = item.get("name")
    return dict(item, name=nm if isinstance(nm, str) and 0 < len(nm) <= 40 else name)


def _wchip_list(reasons):
    out = []
    for c in (reasons if isinstance(reasons, list) else [])[:wl.MAX_CHIPS]:
        if isinstance(c, dict) and isinstance(c.get("text"), str):
            tone = c.get("tone") if c.get("tone") in ("pos", "neg", "neu") else "neu"
            out.append({"text": c["text"][:80], "tone": tone})
    return out


def _wsma(close, avg):
    c, a = _wnum(close), _wnum(avg)
    if c is None or a is None or a == 0:
        return "—", ""
    rel = c / a - 1
    if c > a:
        return f"▲ 위 {rel * 100:+.1f}%", "pos"
    if c < a:
        return f"▼ 아래 {rel * 100:+.1f}%", "neg"
    return "■ 같음 +0.0%", ""


W_FOOT = "출처 Yahoo Finance chart · 일봉 {n}개 · 지연·누락 가능"


def _wdetail(v, symbol, name, as_of):
    """카드 1개의 화면용 값(압축 카드 + 팝업 공용). 모든 값은 화이트리스트/서식 문자열이며 팝업에는 textContent로만 들어간다."""
    if v is None:
        return {"symbol": symbol, "name": name, "status": "unavailable", "state": "unavailable",
                "cls": "w-na", "label": "데이터 없음", "score": None, "score_text": "—",
                "price": "—", "currency": "", "ret": "—", "ret_tone": "", "fresh": "데이터 없음", "src_date": None,
                "warn": "표시할 데이터가 없습니다. 값을 만들어 채우지 않으며, 다음 갱신 때 다시 조회합니다.", "warn_soft": False,
                "quality": None, "close": None, "ret_1d": None, "ret_20d": None, "sma20": None, "sma50": None,
                "sma200": None, "rsi14": None, "volume_ratio": None, "metrics": [], "chips": [],
                "foot": "출처 Yahoo Finance chart · 기준일 — · 지연·누락 가능"}
    state, age = wl.freshness(v, as_of)
    fresh_txt = W_FRESH_TEXT[state] + (f" {age}일" if state == "delayed" and age is not None else "")
    cur = v.get("currency") if isinstance(v.get("currency"), str) and wl.CURRENCY_RE.fullmatch(v["currency"]) else ""
    warn, soft = "", False
    if v["status"] == "stale":
        why = wl.SAFE_ERRORS.get(v.get("error"), wl.SAFE_ERRORS["fetch_failed"])
        warn = f'⚠ 갱신 실패 · {why} · 이전 값 표시 중 (기준일 {v["src_date"]} 그대로)'
    elif v.get("quality") == "partial":
        warn, soft = "일부 지표 누락 · 없는 항목은 중립으로 처리하고 우호는 제한했습니다.", True
    close = v["close"]
    s20, t20 = _wsma(close, v.get("sma20"))
    s50, t50 = _wsma(close, v.get("sma50"))
    s200, t200 = _wsma(close, v.get("sma200"))
    rsi = _wnum(v.get("rsi14"))
    rsi_tag = "—" if rsi is None else (f"{rsi:.0f} · 과열" if rsi >= wl.RSI_OVERBOUGHT else
                                      (f"{rsi:.0f} · 과매도" if rsi <= wl.RSI_OVERSOLD else f"{rsi:.0f} · 중립"))
    vr = _wnum(v.get("volume_ratio"))
    metrics = [
        {"k": "1일", "v": _wpct(v.get("ret_1d")), "tone": _wtone(v.get("ret_1d"))},
        {"k": "20일", "v": _wpct(v.get("ret_20d")), "tone": _wtone(v.get("ret_20d"))},
        {"k": "SMA20", "v": s20, "tone": t20}, {"k": "SMA50", "v": s50, "tone": t50},
        {"k": "SMA200", "v": s200, "tone": t200},
        {"k": "RSI14", "v": rsi_tag, "tone": ""},
        {"k": "거래량", "v": "—" if vr is None else f"평균 {vr:.1f}배", "tone": ""},
    ]
    pts = v.get("points") if isinstance(v.get("points"), int) and not isinstance(v.get("points"), bool) else None
    return {"symbol": symbol, "name": v["name"], "status": v["status"], "state": state,
            "cls": W_LABEL_CLASS[v["label"]], "label": v["label"], "score": v["score"],
            "score_text": f'{v["score"]} / 100', "price": _wprice(close, cur), "currency": cur,
            "ret": _wpct(v.get("ret_1d")), "ret_tone": _wtone(v.get("ret_1d")), "fresh": fresh_txt,
            "src_date": v["src_date"], "warn": warn, "warn_soft": soft,
            "quality": v.get("quality"), "close": _wnum(close), "ret_1d": _wnum(v.get("ret_1d")),
            "ret_20d": _wnum(v.get("ret_20d")), "sma20": _wnum(v.get("sma20")), "sma50": _wnum(v.get("sma50")),
            "sma200": _wnum(v.get("sma200")), "rsi14": rsi, "volume_ratio": vr,
            "metrics": metrics, "chips": _wchip_list(v.get("reasons")),
            "foot": W_FOOT.format(n="—" if pts is None else pts)}


def _wcard_html(d, idx):
    """압축 요약 카드: 이름/심볼 · 점수+라벨 · 가격 · 1일 수익률 · 신선도. 카드 전체가 하나의 <button>."""
    sym, name = _e(d["symbol"]), _e(d["name"])
    score = "—" if d["score"] is None else str(d["score"])
    aria = f'{name} ({sym}) 상세 보기, {_e(d["label"])}' + ("" if d["score"] is None else f" {score}점")
    date = f'<span class="wdate">{_e(d["src_date"])}</span>' if d["src_date"] else ""
    price = (f'<span class="wprice"><b>{_e(d["price"])}</b><span>{_e(d["currency"])}</span></span>'
             if d["status"] != "unavailable" else '<span class="wprice"><b>—</b></span>')
    ret = f'<span class="wret {d["ret_tone"]}">1일 {_e(d["ret"])}</span>' if d["status"] != "unavailable" else ""
    return (f'<article class="wcard {d["cls"]}"><button type="button" class="wbtn" data-idx="{idx}" '
            f'aria-haspopup="dialog" aria-label="{aria}">'
            f'<span class="wname">{name}</span><span class="wsym">{sym}</span>'
            f'<span class="wscore"><span class="wlabel">{_e(d["label"])}</span><span class="wnum">{score}</span></span>'
            f'{price}{ret}'
            f'<span class="wmeta"><span class="wfresh {d["state"]}">{_e(d["fresh"])}</span>{date}</span>'
            f'</button></article>')


def _json_for_script(obj):
    """<script type="application/json"> 안에 안전하게 넣는 JSON. <, >, &, 줄구분자를 이스케이프해 </script> 탈출을 막는다."""
    txt = json.dumps(obj, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return txt.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


W_DIALOG = """<dialog id="wl-dialog" class="wdlg" aria-labelledby="wl-dlg-title">
    <div class="wdlg-in">
      <div class="wdlg-head">
        <div class="wid"><h2 id="wl-dlg-title" class="wdlg-name"></h2><span id="wl-dlg-sym" class="wsym"></span></div>
        <button type="button" class="wl-close" aria-label="닫기">✕ 닫기</button>
      </div>
      <div class="wdlg-score"><span id="wl-dlg-label" class="wlabel"></span><span id="wl-dlg-score" class="wnum"></span></div>
      <div class="wprice"><b id="wl-dlg-price"></b><span id="wl-dlg-cur"></span></div>
      <div class="wmeta"><span id="wl-dlg-fresh" class="wfresh"></span><span id="wl-dlg-date"></span></div>
      <p id="wl-dlg-warn" class="wwarn" hidden></p>
      <div id="wl-dlg-metrics" class="wgrid"></div>
      <ul id="wl-dlg-chips" class="wchips"></ul>
      <footer id="wl-dlg-foot" class="wfoot"></footer>
    </div>
  </dialog>"""

# 팝업 동작 JS: 데이터는 JSON.parse → textContent/createElement로만 DOM에 넣는다(HTML 문자열 주입 없음).
W_SCRIPT = """(function(){
var dlg=document.getElementById('wl-dialog'),src=document.getElementById('wl-items'),list=document.getElementById('wl-list');
if(!dlg||!src||!list||typeof dlg.showModal!=='function')return;
var items;try{items=JSON.parse(src.textContent)}catch(err){return}
var opener=null;
function el(id){return document.getElementById(id)}
function txt(id,t){el(id).textContent=t==null?'':String(t)}
function fill(d){
txt('wl-dlg-title',d.name);txt('wl-dlg-sym',d.symbol);
txt('wl-dlg-label',d.label);el('wl-dlg-label').className='wlabel '+d.cls;
txt('wl-dlg-score',d.score_text);txt('wl-dlg-price',d.price);txt('wl-dlg-cur',d.currency);
txt('wl-dlg-fresh',d.fresh);el('wl-dlg-fresh').className='wfresh '+d.state;
txt('wl-dlg-date','기준일 '+(d.src_date||'—'));
var w=el('wl-dlg-warn');w.textContent=d.warn||'';w.hidden=!d.warn;w.className='wwarn'+(d.warn_soft?' soft':'');
var m=el('wl-dlg-metrics');m.textContent='';
d.metrics.forEach(function(x){var b=document.createElement('div');b.className='wm';
var k=document.createElement('span');k.className='wk';k.textContent=x.k;
var v=document.createElement('span');v.className='wv '+x.tone;v.textContent=x.v;
b.appendChild(k);b.appendChild(v);m.appendChild(b)});
var c=el('wl-dlg-chips');c.textContent='';
d.chips.forEach(function(x){var li=document.createElement('li');li.className=x.tone;li.textContent=x.text;c.appendChild(li)});
txt('wl-dlg-foot',d.foot);
}
list.addEventListener('click',function(e){
var b=e.target.closest('button[data-idx]');if(!b)return;
var d=items[Number(b.getAttribute('data-idx'))];if(!d)return;
fill(d);opener=b;document.body.style.overflow='hidden';dlg.showModal();dlg.scrollTop=0;
});
dlg.querySelector('.wl-close').addEventListener('click',function(){dlg.close()});
dlg.addEventListener('click',function(e){if(e.target === dlg)dlg.close()});
dlg.addEventListener('close',function(){document.body.style.overflow='';if(opener){opener.focus();opener=null}});
})();"""


def watchlist_pane_html(data):
    wdata = data.get("watchlist")
    raw = wdata.get("items") if isinstance(wdata, dict) and isinstance(wdata.get("items"), list) else []
    by_sym = {i.get("symbol"): i for i in raw if isinstance(i, dict) and isinstance(i.get("symbol"), str)}
    as_of = str(data.get("asOf", ""))
    views = [(sym, name, _wview(by_sym.get(sym), sym, name)) for sym, name in wl.DEFAULT_WATCHLIST]
    details = [_wdetail(v, sym, name, as_of) for sym, name, v in views]
    cards = "".join(_wcard_html(d, i) for i, d in enumerate(details))
    counts = {k: 0 for k in (*wl.LABELS, "데이터 없음")}
    states = []
    dates = []
    for _, _, v in views:
        counts[v["label"] if v else "데이터 없음"] += 1
        if v:
            states.append(wl.freshness(v, as_of)[0])
            dates.append(v["src_date"])
    cls = {"우호": "w-fav", "관망": "w-wait", "주의": "w-warn", "데이터 없음": "w-na"}
    strip = "".join(f'<div class="wsum-item {cls[k]}"><b>{n}</b><span>{_e(k)}</span></div>' for k, n in counts.items())
    if not states:
        overall, otxt = "unavailable", "데이터 없음"
    elif "stale" in states:
        overall, otxt = "stale", "일부 갱신 실패"
    elif "delayed" in states or "unknown" in states:
        overall, otxt = "delayed", "일부 지연"
    else:
        overall, otxt = "fresh", "최신"
    latest = max(dates) if dates else "—"
    rules = "".join(f"<li>{_e(line)}</li>" for line in wl.formula_lines())
    limits = "".join(f"<li>{_e(t)}</li>" for t in W_LIMITS)
    return f"""<section class="pane pane-wl">
  <div class="hero whero">
    <div class="eyebrow">관심 종목 · {len(wl.DEFAULT_WATCHLIST)}개 고정</div>
    <h2 class="wtitle">관심 종목 일일 리포트</h2>
    <div class="wasof">최신 데이터 · <b>{_e(latest)}</b> <span class="wfresh {overall}">{_e(otxt)}</span></div>
    <p class="wnote">AI 분석이 아닌 규칙 기반 계산이며 투자 조언이 아닙니다. 가격·이동평균·RSI·거래량만으로 매기는 점수라 참고용입니다.</p>
    <div class="wsum">{strip}</div>
  </div>
  <div class="wlist" id="wl-list">{cards}</div>
  <noscript><p class="wnote">종목 카드를 눌러 보는 상세 팝업은 JavaScript가 필요합니다. 카드의 요약(점수·가격·1일 수익률·기준일)은 그대로 볼 수 있습니다.</p></noscript>
  {W_DIALOG}
  <script type="application/json" id="wl-items">{_json_for_script(details)}</script>
  <script>{W_SCRIPT}</script>
  <details class="wformula"><summary>점수 산정 방식 · 데이터 한계</summary>
    <div class="wf-body">
      <b>점수 공식 (v{wl.FORMULA_VERSION})</b><ol>{rules}</ol>
      <b>RSI 계산</b><p>{_e(wl.RSI_FORMULA)}</p>
      <b>데이터 한계</b><ul>{limits}</ul>
    </div>
  </details>
  <div class="srcs">SRC · Yahoo Finance chart(일봉 1년) · 규칙 기반 계산 · 갱신은 다른 탭과 동일한 스케줄</div>
</section>"""

# ── 4) 페이지 (라디오+CSS 탭, 관심 종목 팝업만 최소 JS) ──────────────────
PAGE = '''<!DOCTYPE html>
<html lang="ko"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>시장 신호 대시보드</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard/dist/web/static/pretendard.css">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Space+Grotesk:wght@500;600;700&display=swap" rel="stylesheet">
<style>
  :root{--bg:#0B1017;--panel:#111823;--panel-2:#0E141D;--line:#202A38;--hi:#E8EDF4;--mid:#93A1B5;--dim:#5C6C82;
    --green:#4FB286;--amber:#D9A441;--red:#E06A5C;--steel:#5FA8C4;
    --mono:'IBM Plex Mono',ui-monospace,Menlo,monospace;--disp:'Space Grotesk','Pretendard',sans-serif;
    --body:'Pretendard',-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo',sans-serif;}
  *{box-sizing:border-box;margin:0;padding:0}html{-webkit-text-size-adjust:100%}
  body{background:radial-gradient(1100px 480px at 80% -10%, rgba(95,168,196,.06), transparent 60%), var(--bg);
    color:var(--hi);font-family:var(--body);line-height:1.5;padding:18px 15px 60px;min-height:100vh;-webkit-font-smoothing:antialiased}
  .wrap{max-width:1080px;margin:0 auto}
  .eyebrow{font-family:var(--mono);font-size:11px;letter-spacing:.22em;text-transform:uppercase;color:var(--steel)}
  .tabs-radio{position:absolute;left:-9999px;width:0;height:0;opacity:0}
  .tabbar{display:flex;gap:6px;background:var(--panel-2);border:1px solid var(--line);border-radius:12px;padding:5px;margin-bottom:14px}
  .tab{flex:1;min-width:0;min-height:44px;color:var(--mid);font-family:var(--body);font-weight:600;font-size:15px;padding:10px 10px;border-radius:8px;
    cursor:pointer;transition:all .15s;display:flex;align-items:center;justify-content:center;gap:8px;user-select:none;text-align:center}
  @media(max-width:480px){.tab{font-size:13px;gap:4px;padding:10px 4px}.tab .flag{font-size:14px}}
  .tab .flag{font-size:16px}
  #t-us:checked ~ .tabbar label[for="t-us"], #t-kr:checked ~ .tabbar label[for="t-kr"], #t-wl:checked ~ .tabbar label[for="t-wl"]{background:var(--panel);color:var(--hi);box-shadow:inset 0 0 0 1px var(--line)}
  .pane{display:none}
  #t-us:checked ~ .content .pane-us{display:block}
  #t-kr:checked ~ .content .pane-kr{display:block}
  #t-wl:checked ~ .content .pane-wl{display:block}
  .hero{border:1px solid var(--line);border-radius:16px;background:linear-gradient(180deg,var(--panel),var(--panel-2));padding:20px 20px 22px;margin-bottom:14px}
  .hero .top{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:8px}
  .hero .asof{font-family:var(--mono);font-size:11.5px;color:var(--dim);text-align:right}.hero .asof b{color:var(--mid);font-weight:500}
  .flows-warn{color:var(--amber);font-family:var(--mono);font-size:11.5px}.flows-warn.stale,.flows-warn.unknown{color:var(--red)}.basis{font-family:var(--mono);font-size:11.5px;color:var(--dim)}
  .badge{display:inline-block;margin-top:10px;font-size:11.5px;font-family:var(--mono);color:var(--amber);
    background:rgba(217,164,65,.1);border:1px solid rgba(217,164,65,.3);border-radius:6px;padding:4px 9px}
  .badge + .badge{margin-left:6px}.pbr-badge{color:var(--steel);background:rgba(95,168,196,.1);border-color:rgba(95,168,196,.35)}
  .stance-label{font-family:var(--disp);font-weight:700;font-size:29px;letter-spacing:-.01em;line-height:1.1;margin:12px 0 4px}
  .stance-label .tone-amber{color:var(--amber)}.stance-label .tone-green{color:var(--green)}.stance-label .tone-red{color:var(--red)}
  .stance-directive{font-size:14.5px;color:var(--mid);margin-bottom:20px}.stance-directive b{color:var(--hi);font-weight:600}
  .meter-track{position:relative;height:16px;border-radius:9px;background:linear-gradient(90deg,#2E8B6E 0%,#4FB286 24%,#6C7C92 50%,#D9A441 74%,#E06A5C 100%);opacity:.92}
  .meter-marker{position:absolute;top:50%;width:4px;height:34px;background:var(--hi);border-radius:3px;transform:translate(-50%,-50%);box-shadow:0 0 0 3px rgba(11,16,23,.9),0 0 14px rgba(232,237,244,.5)}
  .meter-marker::after{content:"";position:absolute;left:50%;top:-11px;transform:translateX(-50%);border-left:6px solid transparent;border-right:6px solid transparent;border-top:8px solid var(--hi)}
  .meter-scale{display:flex;justify-content:space-between;margin-top:14px}
  .meter-scale span{font-family:var(--mono);font-size:10.5px;color:var(--dim);letter-spacing:.02em;text-align:center;flex:1}
  .meter-scale span.act{color:var(--amber);font-weight:600}
  .caveat{margin-top:16px;font-size:12px;color:var(--dim);font-family:var(--mono);display:flex;gap:7px;align-items:baseline}.caveat i{color:var(--steel);font-style:normal}
  .pm-card{margin-top:16px;border:1px solid rgba(95,168,196,.32);border-radius:14px;background:rgba(95,168,196,.055);padding:14px 15px}
  .pm-head{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:8px}.pm-conf{font-family:var(--mono);font-size:11px;border-radius:999px;padding:4px 8px;border:1px solid var(--line)}
  .pm-conf.green{color:var(--green);border-color:rgba(79,178,134,.35);background:rgba(79,178,134,.08)}.pm-conf.amber{color:var(--amber);border-color:rgba(217,164,65,.35);background:rgba(217,164,65,.08)}.pm-conf.red{color:var(--red);border-color:rgba(224,106,92,.35);background:rgba(224,106,92,.08)}
  .pm-verdict{font-size:13.5px;color:var(--hi);font-weight:600;margin-bottom:10px}.pm-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:10px}@media(max-width:720px){.pm-grid{grid-template-columns:1fr}}
  .pm-pill{border:1px solid var(--line);border-radius:10px;padding:9px 10px;background:rgba(11,16,23,.35)}.pm-pill b{display:block;font-size:11px;font-family:var(--mono);margin-bottom:3px}.pm-pill span{font-size:12px;color:var(--mid)}.pm-pill.green b{color:var(--green)}.pm-pill.amber b{color:var(--amber)}.pm-pill.red b{color:var(--red)}
  .pm-cols{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px}@media(max-width:720px){.pm-cols{grid-template-columns:1fr}}.pm-cols>div{border-top:1px solid rgba(32,42,56,.8);padding-top:8px}.pm-cols b{font-size:12px;color:var(--steel)}.pm-cols ul{margin:5px 0 0 17px;color:var(--mid);font-size:12px;line-height:1.55}.pm-note{margin-top:10px;color:var(--dim);font-family:var(--mono);font-size:10.5px;line-height:1.55}
  .tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:14px}@media(max-width:720px){.tiles{grid-template-columns:1fr}}
  .tile{border:1px solid var(--line);border-radius:14px;background:var(--panel);padding:15px 16px;position:relative;overflow:hidden}
  .tile::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px}
  .tile.buy::before{background:var(--green)}.tile.trim::before{background:var(--amber)}.tile.exit::before{background:var(--red)}
  .tile .tname{font-family:var(--disp);font-weight:600;font-size:15px}.tile .torig{font-family:var(--mono);font-size:10.5px;color:var(--dim);margin-top:3px}
  .tile .big{font-family:var(--disp);font-weight:700;font-size:20px;line-height:1;margin-top:11px}
  .tile .big.g{color:var(--green)}.tile .big.a{color:var(--amber)}.tile .big.r{color:var(--red)}.tile .tmeta{font-size:12px;color:var(--mid);margin-top:8px}
  .section-h{display:flex;align-items:center;gap:10px;margin:22px 4px 12px}.section-h .rule{height:1px;background:var(--line);flex:1}
  .detail{border:1px solid var(--line);border-radius:14px;background:var(--panel);overflow:hidden}
  details.drow{border-bottom:1px solid rgba(32,42,56,.7)}details.drow:last-child{border-bottom:none}
  details.drow summary{list-style:none;cursor:pointer;padding:13px 16px;display:flex;align-items:center;gap:10px}
  details.drow summary::-webkit-details-marker{display:none}
  .dot{width:10px;height:10px;border-radius:50%;flex:none}
  .dot.green{background:var(--green)}.dot.amber{background:var(--amber)}.dot.red{background:var(--red)}.dot.gray{background:#3A4759}
  .dname{font-size:14.5px;font-weight:500;flex:1}.dval{font-family:var(--mono);font-size:12.5px;font-weight:500;text-align:right}
  .dval.green{color:var(--green)}.dval.amber{color:var(--amber)}.dval.red{color:var(--red)}.dval.gray{color:var(--dim)}
  .caret{font-family:var(--mono);font-size:10.5px;color:var(--dim);border:1px solid var(--line);border-radius:5px;padding:2px 6px;flex:none}
  details[open] .caret{color:var(--steel);border-color:var(--steel)}
  .help{margin:0 16px 13px 36px;padding:11px 13px;border-left:2px solid var(--steel);background:rgba(95,168,196,.06);
    border-radius:0 8px 8px 0;font-size:13px;color:var(--mid);line-height:1.55}
  .help .orig{display:inline-block;font-family:var(--mono);font-size:11.5px;color:var(--steel);margin-bottom:5px}
  .help .thr{font-family:var(--mono);font-size:12px;color:var(--hi);display:block;margin-top:8px}
  .more-wrap{margin-top:10px}
  .more-btn{list-style:none;cursor:pointer;display:block;text-align:center;padding:11px;border:1px dashed var(--line);
    background:transparent;color:var(--mid);font-family:var(--body);font-size:13px;font-weight:500;border-radius:10px}
  .more-btn::-webkit-details-marker{display:none}
  details[open] > .more-btn{color:var(--steel);border-color:var(--steel)}
  .summary{border:1px solid var(--line);border-radius:14px;background:var(--panel-2);padding:16px 17px}
  .sline{padding:11px 0;border-bottom:1px solid rgba(32,42,56,.6);font-size:13.5px;color:var(--mid);line-height:1.55}
  .sline:first-of-type{padding-top:2px}.sline:last-child{border-bottom:none}.sline b{color:var(--hi);font-weight:600}
  .sline .th{font-family:var(--mono);font-size:12px;color:var(--steel)}
  .sline .now-red{color:var(--red);font-weight:600}.sline .now-amber{color:var(--amber);font-weight:600}.sline .now-green{color:var(--green);font-weight:600}
  /* 관심 종목 탭 */
  .whero{padding:18px 16px 18px}.whero .eyebrow{font-size:12px}.wtitle{font-family:var(--disp);font-weight:700;font-size:22px;line-height:1.25;margin:8px 0 6px;letter-spacing:-.01em}
  .wasof{font-family:var(--mono);font-size:12.5px;color:var(--mid)}.wasof b{color:var(--hi);font-weight:500}
  .wnote{font-size:13.5px;color:var(--mid);margin:10px 0 14px;overflow-wrap:anywhere}
  .wsum{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
  .wsum-item{border:1px solid var(--line);border-radius:10px;background:rgba(11,16,23,.35);padding:8px 4px;text-align:center;min-width:0}
  .wsum-item b{display:block;font-family:var(--disp);font-size:22px;line-height:1.1}.wsum-item span{font-size:12px;color:var(--mid);overflow-wrap:anywhere}
  .wsum-item.w-fav b{color:var(--green)}.wsum-item.w-wait b{color:var(--steel)}.wsum-item.w-warn b{color:var(--amber)}.wsum-item.w-na b{color:var(--dim)}
  .wfresh{display:inline-block;font-family:var(--mono);font-size:12px;border-radius:999px;padding:2px 8px;border:1px solid var(--line);color:var(--mid);margin-left:4px}
  .wfresh.fresh{color:var(--green);border-color:rgba(79,178,134,.4)}.wfresh.delayed,.wfresh.unknown{color:var(--amber);border-color:rgba(217,164,65,.4)}.wfresh.stale{color:var(--red);border-color:rgba(224,106,92,.4)}
  .wlist{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:14px}
  @media(min-width:600px){.wlist{grid-template-columns:repeat(4,minmax(0,1fr))}}
  @media(min-width:960px){.wlist{grid-template-columns:repeat(6,minmax(0,1fr))}}
  .wcard{min-width:0;border:1px solid var(--line);border-radius:12px;background:var(--panel);position:relative;overflow:hidden}
  .wcard::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--dim)}
  .wcard.w-fav::before{background:var(--green)}.wcard.w-wait::before{background:var(--steel)}.wcard.w-warn::before{background:var(--amber)}
  .wbtn{display:flex;flex-direction:column;align-items:flex-start;gap:3px;width:100%;min-width:0;min-height:44px;height:100%;padding:11px 10px 10px 13px;
    background:transparent;border:0;color:inherit;font:inherit;text-align:left;cursor:pointer;overflow-wrap:anywhere;-webkit-tap-highlight-color:transparent}
  .wbtn:hover{background:rgba(95,168,196,.06)}.wbtn:focus-visible,.wl-close:focus-visible{outline:2px solid var(--steel);outline-offset:-2px}
  .wname{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;max-width:100%;font-size:14px;font-weight:600;line-height:1.3;overflow-wrap:anywhere}
  .wsym{font-family:var(--mono);font-size:12px;color:var(--dim);max-width:100%;overflow-wrap:anywhere}
  .wscore{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;margin-top:4px}
  .wlabel{font-family:var(--disp);font-weight:700;font-size:16px;line-height:1.1}
  .w-fav .wlabel,.wlabel.w-fav{color:var(--green)}.w-wait .wlabel,.wlabel.w-wait{color:var(--steel)}.w-warn .wlabel,.wlabel.w-warn{color:var(--amber)}.w-na .wlabel,.wlabel.w-na{color:var(--dim)}
  .wnum{font-family:var(--mono);font-size:14px;font-weight:600;color:var(--hi)}
  .wprice{display:flex;align-items:baseline;gap:5px;flex-wrap:wrap;margin-top:2px}.wprice b{font-family:var(--disp);font-size:16px;font-weight:700;overflow-wrap:anywhere}.wprice span{font-family:var(--mono);font-size:12px;color:var(--dim)}
  .wret{font-family:var(--mono);font-size:13px;color:var(--mid)}.wret.pos{color:var(--green)}.wret.neg{color:var(--red)}
  .wmeta{display:flex;flex-wrap:wrap;align-items:center;gap:4px 6px;margin-top:4px;font-family:var(--mono);font-size:12px;color:var(--mid)}.wmeta .wfresh{margin-left:0}
  .wdate{font-family:var(--mono);font-size:12px;color:var(--dim)}
  .wdlg{width:calc(100% - 24px);max-width:520px;max-height:calc(100vh - 24px);max-height:calc(100dvh - 24px);overflow-y:auto;overscroll-behavior:contain;padding:0;margin:auto;
    border:1px solid var(--line);border-radius:16px;background:var(--panel);color:var(--hi)}
  .wdlg::backdrop{background:rgba(5,8,12,.72)}
  .wdlg-in{padding:16px 16px calc(16px + env(safe-area-inset-bottom));min-width:0;overflow-wrap:anywhere}
  .wdlg-head{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}.wid{min-width:0}
  .wdlg-name{font-size:20px;font-weight:700;line-height:1.3;overflow-wrap:anywhere}
  .wl-close{flex:none;min-height:44px;min-width:44px;padding:0 12px;border:1px solid var(--line);border-radius:10px;background:var(--panel-2);color:var(--hi);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
  .wdlg-score{display:flex;align-items:baseline;gap:10px;margin-top:10px}.wdlg-score .wlabel{font-size:24px}.wdlg .wprice b{font-size:26px}
  .wfresh.unavailable{color:var(--dim)}
  .wwarn{margin-top:10px;font-size:13px;line-height:1.5;color:var(--red);background:rgba(224,106,92,.08);border:1px solid rgba(224,106,92,.3);border-radius:8px;padding:8px 10px}
  .wwarn.soft{color:var(--amber);background:rgba(217,164,65,.08);border-color:rgba(217,164,65,.3)}
  .wgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:12px}
  .wm{border:1px solid rgba(32,42,56,.9);border-radius:10px;background:rgba(11,16,23,.35);padding:7px 9px;min-width:0}
  .wk{display:block;font-family:var(--mono);font-size:12px;color:var(--dim)}.wv{display:block;font-size:14px;font-weight:600;color:var(--hi);overflow-wrap:anywhere}
  .wv.pos{color:var(--green)}.wv.neg{color:var(--red)}
  .wchips{list-style:none;display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
  .wchips li{font-size:12.5px;line-height:1.35;padding:5px 10px;border-radius:999px;border:1px solid var(--line);color:var(--mid);min-width:0;overflow-wrap:anywhere}
  .wchips li.pos{color:var(--green);border-color:rgba(79,178,134,.4);background:rgba(79,178,134,.07)}
  .wchips li.neg{color:var(--amber);border-color:rgba(217,164,65,.4);background:rgba(217,164,65,.07)}
  .wfoot{margin-top:12px;font-family:var(--mono);font-size:12px;color:var(--dim);line-height:1.5}
  .wformula{border:1px solid var(--line);border-radius:14px;background:var(--panel-2);margin-top:2px}
  .wformula summary{list-style:none;cursor:pointer;min-height:44px;display:flex;align-items:center;padding:10px 16px;font-size:14px;font-weight:600;color:var(--mid)}
  .wformula summary::-webkit-details-marker{display:none}.wformula[open] summary{color:var(--steel)}
  .wf-body{padding:0 16px 14px;font-size:13px;color:var(--mid);line-height:1.6;overflow-wrap:anywhere}.wf-body b{display:block;color:var(--hi);margin:10px 0 4px}
  .pane-wl .srcs{font-size:12px}
  .wf-body ol,.wf-body ul{margin:0 0 0 18px}.wf-body li{margin-bottom:4px}
  .disclaimer{margin-top:14px;font-size:11.5px;color:var(--dim);line-height:1.55}
  .srcs{margin-top:10px;font-family:var(--mono);font-size:10.5px;color:#3F4C5E;line-height:1.7}

  .qqq-card{margin:16px 0 14px;border:1px solid #304054;border-radius:15px;background:linear-gradient(125deg,#162333,var(--panel) 62%);padding:16px 18px}
  .qqq-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap}
  .qqq-title{font-size:17px;font-weight:700;line-height:1.3}.qqq-state{font-size:12px;font-weight:700;padding:3px 9px;border:1px solid currentColor;border-radius:99px;color:#b9cce2}
  .qqq-state.near{color:#ffd07a}.qqq-state.below{color:#ffaaa1}.qqq-state.recovered{color:#80d7a8}
  .qqq-quote{margin-top:12px;display:flex;align-items:baseline;gap:5px 11px;flex-wrap:wrap}
  .qqq-quote strong{font:700 clamp(25px,5vw,34px)/1.1 var(--disp);font-variant-numeric:tabular-nums}.qqq-quote small{font-size:12px;color:#b9cce2}
  .qqq-gap{font:600 14px var(--mono);color:#abdff5}
  .qqq-weekly{display:block;width:100%;max-height:330px;margin:12px auto 2px}
  .qqq-weekly text{fill:#bac8d8;font:13px var(--mono)}
  .qqq-legend{display:flex;flex-wrap:wrap;gap:4px 13px;color:#b8c8d9;font-size:11px;margin:0 0 9px}
  .qqq-legend span::before{display:inline-block;content:"";margin-right:4px;width:9px;height:8px;background:#72c4ae}
  .qqq-legend .qqq-key-line::before{height:2px;vertical-align:middle;background:#f2c36c}
  .qqq-legend .qqq-key-band::before{background:#9a7338}
  .qqq-legend .qqq-key-now::before{width:7px;height:7px;border-radius:50%;background:#eff9ff}
  .qqq-levels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:10px}
  .qqq-level{min-width:0;padding:7px 9px;background:#0d1621;border:1px solid #2a394d;border-radius:8px;font-size:12px;color:#b9cce2}
  .qqq-level b{display:block;font:600 14px var(--mono);color:var(--hi);margin-top:1px}
  .qqq-note{font-size:11px;color:#a6b5c8;margin-top:9px;line-height:1.45}
  @media(max-width:480px){.qqq-card{padding:13px 12px}.qqq-title{font-size:16px}}
</style>
</head><body><div class="wrap">
  <input type="radio" name="tab" id="t-us" class="tabs-radio" checked>
  <input type="radio" name="tab" id="t-kr" class="tabs-radio">
  <input type="radio" name="tab" id="t-wl" class="tabs-radio">
  <div class="tabbar">
    <label class="tab" for="t-us"><span class="flag">🇺🇸</span> 미국 증시</label>
    <label class="tab" for="t-kr"><span class="flag">🇰🇷</span> 국내 증시</label>
    <label class="tab" for="t-wl">📌 관심 종목</label>
  </div>
  <div class="content">__US____KR____WL__</div>
</div></body></html>'''

def qqq_weekly_svg(q):
    from datetime import date
    from math import ceil, floor, isfinite
    series = []
    for row in (q.get("weekly_chart") or [])[-26:]:
        try:
            day = date.fromisoformat(row[0])
            op, hi, lo, close, sma = map(float, row[1:])
            if not all(isfinite(v) and v > 0 for v in (op, hi, lo, close, sma)):
                continue
            if not lo <= min(op, close) <= max(op, close) <= hi:
                continue
            series.append((day, op, hi, lo, close, sma))
        except (ValueError, IndexError, TypeError, OverflowError):
            continue
    if len(series) < 2:
        return '<p class="qqq-note">주봉 차트 데이터 대기 중</p>'
    bottom = min(min(r[3], r[5]) for r in series)
    top = max(max(r[2], r[5] * 1.03) for r in series)
    span = max(top - bottom, 5)
    step = next((v for v in (2, 5, 10, 20, 25, 50, 100, 200, 500, 1000) if v >= span / 5), 2000)
    min_y, max_y = floor((bottom - span * .035) / step) * step, ceil((top + span * .035) / step) * step
    left, right, upper, lower = 18, 423, 13, 175
    pitch = (right-left) / len(series)
    def x(i):
        return left + (i + .5) * pitch
    def y(v):
        return lower - (v-min_y) / (max_y-min_y) * (lower-upper)
    grids = []
    for value in range(min_y, max_y+1, step):
        yy = y(value)
        grids.append(f'<path d="M{left} {yy:.1f}H{right}" stroke="#2c3b4e"/>'
                     f'<text x="430" y="{yy+4:.1f}">${value:,}</text>')
    lows = [(x(i),y(r[5])) for i,r in enumerate(series)]
    highs = [(x(i),y(r[5]*1.03)) for i,r in enumerate(series)]
    def points(seq):
        return " ".join(f"{a:.1f},{b:.1f}" for a,b in seq)
    candles = []
    for i,(d,op,hi,lo,close,sma) in enumerate(series):
        xx, yy = x(i), min(y(op),y(close))
        color = "#72c4ae" if close >= op else "#ec8f88"
        width = min(pitch*.58,12)
        current = i == len(series)-1
        fill = "#152232" if current else color
        dash = ' stroke-dasharray="2 1"' if current else ""
        close_mark = (f'<circle cx="{xx:.1f}" cy="{y(close):.1f}" r="3.1" fill="#eff9ff" stroke="#14202e"/>' if current else "")
        candles.append(f'<g><title>{d} 시가 ${op:.2f} · 고가 ${hi:.2f} · 저가 ${lo:.2f} · 종가/최근가 ${close:.2f} · 120주선 ${sma:.2f}</title>'
                       f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="{y(hi):.1f}" y2="{y(lo):.1f}" stroke="{color}"/>'
                       f'<rect x="{xx-width/2:.1f}" y="{yy:.1f}" width="{width:.1f}" height="{max(1.5, abs(y(op)-y(close))):.1f}"'
                       f' rx=".6" fill="{fill}" stroke="{color}"{dash}/>{close_mark}</g>')
    dates = []
    for i in sorted({0, len(series)//2, len(series)-1} if len(series)>4 else {0,len(series)-1}):
        d = series[i][0]
        anchor = "start" if i==0 else ("end" if i==len(series)-1 else "middle")
        dates.append(f'<text x="{x(i):.1f}" y="195" text-anchor="{anchor}">{d.month}/{d.day:02d}</text>')
    return (f'<svg class="qqq-weekly" viewBox="0 0 482 203" role="img" aria-label="QQQ 최근 주봉 캔들, 120주선, 3% 사전 알림 구간">'
            f'{"".join(grids)}<polygon points="{points(highs+list(reversed(lows)))}" fill="#f5ba55" fill-opacity=".18"/>'
            f'<polyline points="{points(highs)}" fill="none" stroke="#e4b45b" stroke-dasharray="4 4"/>'
            f'<polyline points="{points(lows)}" fill="none" stroke="#f2c36c" stroke-width="2"/>'
            f'{"".join(candles)}{"".join(dates)}</svg>'
            '<div class="qqq-legend"><span>주봉 캔들</span><span class="qqq-key-line">120주선</span>'
            '<span class="qqq-key-band">+3% 사전 알림 구간</span><span class="qqq-key-now">이번 주 · 흰 점은 최근가</span></div>')


def qqq_card(data):
    q = data.get("qqq") or {}
    title = '<h2 class="qqq-title">QQQ · 120주 이동평균</h2>'
    try:
        price, sma = (float(q[k]) for k in ("price", "sma120"))
        from math import isfinite
        from datetime import date, datetime
        if not all(map(isfinite, (price, sma))) or min(price, sma) <= 0:
            raise ValueError()
        day = date.fromisoformat(q["date"])
        through = date.fromisoformat(q["weekly_through"])
        stamp = datetime.fromisoformat(q["quote_at"])
        age = (datetime.now(stamp.tzinfo) - stamp).total_seconds()
        stale = q.get("status") != "ok" or age > 5 * 86400 or age < -120
        gap = (price - sma) / sma * 100
        if not isfinite(gap):
            raise ValueError()
    except (KeyError, ValueError, TypeError, OverflowError):
        return (f'<section class="qqq-card" aria-label="QQQ 120주 이동평균">{title}'
                '<p class="qqq-note">시세 확인 대기 중</p></section>')

    if stale:
        state, tone = "시세 갱신 지연", ""
    elif gap <= 0:
        state, tone = "120주선 터치·하회", "below"
    elif q.get("below_cycle"):
        state, tone = "종가 복귀 확인 대기", "near"
    elif any(isinstance(e, dict) and e.get("stage") == "recovery" and e.get("date") == day.isoformat()
             for e in (q.get("events") or [])):
        state, tone = "120주선 위 종가 복귀", "recovered"
    elif gap <= 3 + 1e-10:
        state, tone = "사전 알림 구간", "near"
    else:
        state, tone = "알림 구간 밖", ""
    quote_label = "이전 시세" if stale else ("정규장 종가" if q.get("session_closed") else "정규장 시세")
    return f"""<section class="qqq-card" aria-label="QQQ 120주 이동평균">
      <div class="qqq-head">{title}<span class="qqq-state {tone}">{state}</span></div>
      <div class="qqq-quote"><small>{quote_label}</small><strong>${price:,.2f}</strong>
        <span class="qqq-gap">{gap:+.2f}%</span><small>120주선 대비</small></div>
      {qqq_weekly_svg(q)}
      <div class="qqq-levels">
        <div class="qqq-level">120주선 · 터치 기준<b>${sma:,.2f}</b></div>
        <div class="qqq-level">120주선 +3% · 사전 알림 상단<b>${sma * 1.03:,.2f}</b></div>
      </div>
      <p class="qqq-note">{day} 미국 현지 기준 · 완료 주봉 {through}까지 · Yahoo Finance</p>
    </section>"""


def build_page(data):
    panes = {"US": pane_html("us", data), "KR": pane_html("kr", data), "WL": watchlist_pane_html(data)}
    # 한 번에 치환: 동적 값에 "__KR__" 같은 문자열이 있어도 다른 자리표시자가 오염되지 않는다.
    return re.sub(r"__(US|KR|WL)__", lambda m: panes[m.group(1)], PAGE)

def main():
    with open(os.path.join(HERE,"data.json"),encoding="utf-8") as f:
        data=json.load(f)
    page=build_page(data)
    out=os.path.join(HERE,"dashboard.html")
    open(out,"w",encoding="utf-8").write(page)
    for mkt in ("us","kr"):
        inds,pos,ex=compute(mkt,data)
        print(f"[{mkt}] pos={pos} -> {band(pos)[0]}  exit={ex}")
    items = (data.get("watchlist") or {}).get("items") or []
    print("[watchlist]", ", ".join(f"{i.get('symbol')}={i.get('label') or '데이터 없음'}({i.get('status')})" for i in items if isinstance(i, dict)) or "없음")
    print("OK ->",out)

if __name__=="__main__": main()
