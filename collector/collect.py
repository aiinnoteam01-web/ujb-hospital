"""의정부 병원 길잡이 — 공공데이터 수집기

GitHub Actions 에서 하루 한 번 실행되어 web/data/places.json 과 web/data/status.json 을 만듭니다.
- 표준 라이브러리만 사용합니다 (pip 설치 불필요).
- 인증키는 환경변수 DATA_GO_KR_KEY (공공데이터포털 '일반 인증키(Decoding)') 로 받습니다.
- 핵심 자료(국립중앙의료원 병·의원·약국)가 실패하면 기존 파일을 지우지 않고 실패로 끝냅니다.
- 나머지 자료(심평원 비급여·평가·자동차보험, 공휴일)는 실패해도 그 부분만 비워 두고 계속합니다.
- 응답 항목 이름은 status.json 의 'samples' 에 기록해 두어, 이름이 다르면 FIELD 표만 고치면 됩니다.
"""
import json, os, re, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
OUT = os.path.join(os.path.dirname(__file__), "..", "web", "data")
KST = timezone(timedelta(hours=9))
NOW = datetime.now(KST)

SIDO, SIGUNGU = "경기도", "의정부시"
CENTER = ("127.0337", "37.7381")      # 의정부시청 (심평원 좌표 검색 중심)
RADIUS = "9000"                       # m, 결과는 주소에 '의정부시'가 있는 것만 남김

NMC = "https://apis.data.go.kr/B552657"
HIRA = "https://apis.data.go.kr/B551182"
KASI = "https://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService"

# 비급여 응답 항목 이름 (2026-12 첫 수집에서 확인: npayKorNm, curAmt)
FIELD = {"np_item": ["npayKorNm", "yadmNpayCdNm"], "np_amt": ["curAmt"]}
# 화면에서 고르는 비급여 항목: 같은 이름(심평원 표준 항목명)끼리만 비교합니다.
NP_GROUPS = [
    {"label": "도수치료", "item": "이학요법료/도수치료"},
    {"label": "허리 MRI", "item": "자기공명영상진단료(MRI-기본검사)/척추-요천추/일반"},
    {"label": "어깨 MRI", "item": "자기공명영상진단료(MRI-기본검사)/근골격계-견관절/일반"},
    {"label": "갑상선 초음파", "item": "초음파검사료(진단초음파)/두경부-경부 초음파/갑상선·부갑상선"},
    {"label": "체외충격파", "item": "처치 및 수술료(근골)/체외충격파치료[근골격계질환]"},
    {"label": "1인실", "item": "상급병실료/1인실"},
    {"label": "진단서(일반)", "item": "제증명수수료/진단서/일반"},
]
# 심평원 병원평가 응답의 등급 칸 번호 → 평가 항목 (활용가이드 2025-02-19 기준)
ASM = {"01": "급성기뇌졸중", "03": "혈액투석", "04": "의료급여정신과", "05": "수술부위 감염예방 항생제", "06": "관상동맥우회술",
       "07": "급성상기도감염 항생제 처방률", "08": "주사제 처방률", "09": "약품목수", "10": "요양병원", "12": "대장암", "13": "위암",
       "14": "유방암", "15": "폐암", "16": "천식", "17": "만성폐쇄성폐질환", "18": "폐렴", "19": "중환자실", "20": "신생아중환자실",
       "21": "마취", "22": "정신건강 입원영역", "23": "급성하기도감염 항생제 처방률", "24": "고혈압·당뇨병"}

status = {"ok": False, "run_at": NOW.isoformat(timespec="seconds"), "counts": {}, "errors": [], "samples": {}, "notes": []}


def log(msg):
    print(msg, flush=True)


def call(url, params, tries=3, timeout=40):
    """공공데이터 API 호출 → (header 결과코드, item 목록, totalCount)."""
    q = urllib.parse.urlencode({"serviceKey": KEY, **params})
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(f"{url}?{q}", timeout=timeout) as r:
                text = r.read().decode("utf-8", "replace").strip()
            return parse(text)
        except Exception as e:  # 네트워크 일시 오류는 재시도
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"호출 실패: {url} ({last})")


def parse(text):
    if text.startswith("{"):
        j = json.loads(text)
        h = j.get("response", {}).get("header", {})
        b = j.get("response", {}).get("body", {})
        items = (b.get("items") or {})
        items = items.get("item", []) if isinstance(items, dict) else items
        if isinstance(items, dict):
            items = [items]
        return str(h.get("resultCode")), items or [], int(b.get("totalCount") or 0)
    root = ET.fromstring(text)
    err = root.findtext(".//errMsg") or root.findtext(".//returnAuthMsg")
    if err:
        raise RuntimeError(f"API 오류: {err} / {root.findtext('.//returnReasonCode')}")
    items = [{c.tag: (c.text or "").strip() for c in it} for it in root.findall(".//item")]
    total = root.findtext(".//totalCount")
    return root.findtext(".//resultCode"), items, int(total) if total and total.isdigit() else len(items)


def call_all(url, params, rows=1000, max_pages=10, **kw):
    out, page = [], 1
    while page <= max_pages:
        code, items, total = call(url, {**params, "numOfRows": rows, "pageNo": page}, **kw)
        out += items
        if len(out) >= total or not items:
            break
        page += 1
    if len(out) < total:
        status["notes"].append(f"{url.rsplit('/', 1)[-1]}: 전체 {total}건 중 {len(out)}건만 받음 (쪽 수 한도)")
    return out


def pick(d, names):
    for n in names:
        v = d.get(n)
        if v not in (None, ""):
            return v
    return ""


def sample(name, items):
    if items:
        status["samples"][name] = sorted(items[0].keys())


def digits(s):
    return re.sub(r"\D", "", s or "")


def norm_name(s):
    return re.sub(r"[\s()（）·.\-]", "", s or "")


def dong_of(addr, fallback=""):
    """주소 끝의 괄호에서 법정동 이름을 찾음: '... (의정부동)' → '의정부동'."""
    m = re.search(r"\(([^()]*?동)[,)\s]", (addr or "") + " ")
    if m:
        return m.group(1).split(",")[0].strip()
    m = re.search(r"의정부시\s+(\S+동)\b", addr or "")
    return m.group(1) if m else (fallback or "기타")


DEPTS = ["소아청소년과", "정신건강의학과", "마취통증의학과", "재활의학과", "가정의학과", "영상의학과", "산부인과", "정형외과",
         "신경외과", "성형외과", "비뇨의학과", "비뇨기과", "이비인후과", "신경과", "피부과", "안과", "내과", "외과", "치과", "한의원", "한방"]


def dept_of(name, div):
    for d in DEPTS:
        if d in (name or ""):
            return "한방" if d == "한의원" else d
    return div or "기타"


def hours(item):
    """국립중앙의료원 dutyTime1s~8c → {"1": ["0900","1800"], ... "8": [...]} (1=월 … 7=일, 8=공휴일)."""
    h = {}
    for k in range(1, 9):
        s, c = item.get(f"dutyTime{k}s", ""), item.get(f"dutyTime{k}c", "")
        if s and c:
            h[str(k)] = [s.zfill(4), c.zfill(4)]
    return h


# ---------------------------------------------------------------- 1. 핵심: 병·의원, 약국 (국립중앙의료원)
def collect_core():
    def fetch(url, what):
        """서버가 가끔 0건을 돌려주므로 0건이면 30초 간격으로 3번까지 다시 받음."""
        for i in range(4):
            rows = call_all(url, {"Q0": SIDO, "Q1": SIGUNGU})
            if rows:
                return rows
            if i < 3:
                log(f"{what} 0건 → 30초 뒤 다시 받기 ({i + 1}/3)")
                time.sleep(30)
        return []
    hosp = fetch(f"{NMC}/HsptlAsembySearchService/getHsptlMdcncListInfoInqire", "병·의원")
    phar = fetch(f"{NMC}/ErmctInsttInfoInqireService/getParmacyListInfoInqire", "약국")
    sample("nmc_hospital", hosp)
    sample("nmc_pharmacy", phar)
    status["counts"]["nmc_hospital"] = len(hosp)
    status["counts"]["nmc_pharmacy"] = len(phar)
    if not hosp:
        raise RuntimeError("국립중앙의료원 병·의원 자료가 0건입니다")
    places = []
    for it in hosp:
        div = it.get("dutyDivNam", "")
        er = it.get("dutyEryn", "") == "1"
        places.append({
            "id": it.get("hpid") or f"h{len(places)}", "name": it.get("dutyName", ""), "kind": "응급실" if er else "병·의원",
            "level": div or "의료기관", "dept": dept_of(it.get("dutyName"), div), "addr": it.get("dutyAddr", ""),
            "dong": dong_of(it.get("dutyAddr")), "tel": it.get("dutyTel1", ""), "er": er,
            "lat": float(it["wgs84Lat"]) if it.get("wgs84Lat") else None, "lng": float(it["wgs84Lon"]) if it.get("wgs84Lon") else None,
            "hours": hours(it), "ykiho": None, "car": False, "good": False, "np": [], "grades": [],
        })
    for it in phar:
        places.append({
            "id": it.get("hpid") or f"p{len(places)}", "name": it.get("dutyName", ""), "kind": "약국", "level": "약국", "dept": "약국",
            "addr": it.get("dutyAddr", ""), "dong": dong_of(it.get("dutyAddr")), "tel": it.get("dutyTel1", ""), "er": False,
            "lat": float(it["wgs84Lat"]) if it.get("wgs84Lat") else None, "lng": float(it["wgs84Lon"]) if it.get("wgs84Lon") else None,
            "hours": hours(it), "ykiho": None, "car": False, "good": False, "np": [], "grades": [],
        })
    return places


# ---------------------------------------------------------------- 2. 심평원 병원정보 → 요양기호 연결
def link_hira(places):
    items = call_all(f"{HIRA}/hospInfoServicev2/getHospBasisList", {"xPos": CENTER[0], "yPos": CENTER[1], "radius": RADIUS}, max_pages=5)
    items = [i for i in items if SIGUNGU in i.get("addr", "")]
    sample("hira_hospital", items)
    status["counts"]["hira_hospital"] = len(items)
    by_tel = {digits(i.get("telno")): i for i in items if digits(i.get("telno"))}
    by_name = {norm_name(i.get("yadmNm")): i for i in items}
    linked = 0
    for p in places:
        if p["kind"] == "약국":
            continue
        h = by_tel.get(digits(p["tel"])) or by_name.get(norm_name(p["name"]))
        if h:
            p["ykiho"] = h.get("ykiho")
            p["level"] = h.get("clCdNm") or p["level"]
            if h.get("emdongNm"):
                p["dong"] = h["emdongNm"]
            linked += 1
    targets = len([p for p in places if p["kind"] != "약국"])
    status["counts"]["hira_linked"] = linked
    status["notes"].append(f"심평원 연결 {linked}/{targets}곳 ({(linked / targets * 100) if targets else 0:.0f}%)")


def is_hospital_level(level):
    return any(k in (level or "") for k in ["병원", "종합"]) and "의원" not in (level or "")


# ---------------------------------------------------------------- 3. 비급여 (병원급만, 기관별 호출)
def old_nonpay():
    """지난번 places.json 의 비급여 값 (이번 호출이 실패한 병원은 이 값을 그대로 씀)."""
    try:
        old = json.load(open(os.path.join(OUT, "places.json"), encoding="utf-8"))
        return {p["id"]: p.get("np", []) for p in old.get("places", []) if p.get("np")}
    except Exception:
        return {}


def nonpay_of(ykiho):
    items = call_all(f"{HIRA}/nonPaymentDamtInfoService/getNonPaymentItemHospDtlList", {"ykiho": ykiho},
                     rows=500, max_pages=8, timeout=90, tries=2)
    agg = {}  # 같은 항목을 여러 가격으로 신고한 경우 최저~최고로 묶음
    for it in items:
        name, amt = pick(it, FIELD["np_item"]), digits(str(pick(it, FIELD["np_amt"])))
        if name and amt:
            lo, hi = agg.get(name, (int(amt), int(amt)))
            agg[name] = (min(lo, int(amt)), max(hi, int(amt)))
    return items, [{"item": k, "amt": lo, **({"max": hi} if hi > lo else {})} for k, (lo, hi) in agg.items()]


def collect_nonpay(places):
    """병원급 40여 곳: 먼저 4곳씩 동시에 부르고, 실패한 곳(504 등)만 한 곳씩 다시 부름."""
    targets = [p for p in places if p["ykiho"] and is_hospital_level(p["level"])]
    prev = old_nonpay()
    failed = []

    def take(p, items, np):
        p["np"] = np
        if items and "hira_nonpay" not in status["samples"]:
            sample("hira_nonpay", items)

    with ThreadPoolExecutor(max_workers=4) as ex:
        futures = [(p, ex.submit(nonpay_of, p["ykiho"])) for p in targets]
        for p, f in futures:
            try:
                take(p, *f.result())
            except Exception:
                failed.append(p)
    retried = len(failed)
    kept = 0
    for p in failed:  # 서버가 바쁠 때 실패한 곳은 혼자 다시 호출
        time.sleep(3)
        try:
            take(p, *nonpay_of(p["ykiho"]))
        except Exception as e:
            p["np"] = prev.get(p["id"], [])
            kept += 1 if p["np"] else 0
            status["errors"].append(f"비급여 {p['name']}: {e}" + (" → 지난 자료 유지" if p["np"] else ""))
    status["counts"]["with_nonpay"] = sum(1 for p in targets if p["np"])
    status["counts"]["nonpay_retried"] = retried
    status["counts"]["nonpay_kept_old"] = kept


# ---------------------------------------------------------------- 4. 병원평가·우수기관 (전국 목록을 쪽 단위로 받아 의정부 기관만 사용)
def by_ykiho(places):
    m = {}
    for p in places:
        if p["ykiho"]:
            m.setdefault(p["ykiho"], []).append(p)
    return m


def grade_text(v):
    v = (v or "").strip()
    return f"{v}등급" if v.isdigit() else v


def collect_asm(places):
    ours = by_ykiho(places)
    rows = call_all(f"{HIRA}/hospAsmInfoService1/getHospAsmInfo1", {}, rows=1000, max_pages=100)
    sample("hira_asm", rows)
    status["counts"]["hira_asm_rows"] = len(rows)
    for r in rows:
        for p in ours.get(r.get("ykiho"), []):
            have = {g["item"] for g in p["grades"]}
            for k, name in ASM.items():
                g = grade_text(r.get(f"asmGrd{k}"))
                if g and name not in have:
                    p["grades"].append({"item": name, "grade": g, "year": ""})
    status["counts"]["with_grades"] = sum(1 for p in places if p["grades"])


def collect_excellent(places):
    ours = by_ykiho(places)
    rows = call_all(f"{HIRA}/exclInstHospAsmInfoService1/getExclInstHospAsmInfo1", {}, rows=1000, max_pages=50)
    sample("hira_excellent", rows)
    status["counts"]["hira_excellent_rows"] = len(rows)
    for r in rows:
        for p in ours.get(r.get("ykiho"), []):
            p["good"] = True
    status["counts"]["excellent"] = sum(1 for p in places if p["good"])


def collect_car(places):
    rows = call_all(f"{HIRA}/adscDamtDmdAdmInqService1.1/getAdscDamtDmdAdmList1.1", {}, rows=1000, max_pages=80)
    sample("hira_car", rows)
    status["counts"]["hira_car_rows"] = len(rows)
    yk = {r.get("ykiho") for r in rows if r.get("ykiho")}
    for p in places:
        p["car"] = bool(p["ykiho"] and p["ykiho"] in yk)
    status["counts"]["car"] = sum(1 for p in places if p["car"])


# ---------------------------------------------------------------- 5. 주소에 동이 없는 곳(주로 약국): 300m 이내 가장 가까운 기관의 동을 따름
def fill_dongs(places):
    known = [p for p in places if p["dong"] != "기타" and p["lat"]]
    fixed = 0
    for p in places:
        if p["dong"] != "기타" or not p["lat"]:
            continue
        best, bd = None, 1e9
        for q in known:
            d = ((p["lat"] - q["lat"]) * 111000) ** 2 + ((p["lng"] - q["lng"]) * 88000) ** 2
            if d < bd:
                best, bd = q, d
        if best and bd <= 300 ** 2:
            p["dong"] = best["dong"]
            fixed += 1
    status["counts"]["dong_from_neighbor"] = fixed
    status["counts"]["dong_unknown"] = sum(1 for p in places if p["dong"] == "기타")


def collect_holidays():
    """특일 정보: 해마다 한 번에 받고, 안 되면 달별로 받음."""
    days = []
    for y in (NOW.year, NOW.year + 1):
        try:
            _, items, _ = call(f"{KASI}/getRestDeInfo", {"solYear": str(y), "numOfRows": 100}, timeout=20)
        except Exception:
            items = []
        if not items:
            items = []
            for m in range(1, 13):
                items += call(f"{KASI}/getRestDeInfo", {"solYear": str(y), "solMonth": f"{m:02d}", "numOfRows": 50}, timeout=20)[1]
        days += [f"{i['locdate'][:4]}-{i['locdate'][4:6]}-{i['locdate'][6:]}" for i in items if i.get("isHoliday") == "Y" and i.get("locdate")]
    status["counts"]["holidays"] = len(set(days))
    return sorted(set(days))


# ---------------------------------------------------------------- 주기 (자주 안 바뀌는 자료는 가끔만 받음)
FULL = os.environ.get("FULL_RUN", "") == "1"   # Actions 화면에서 '전부 받기'로 실행한 경우
# 단계 이름: (주기, 이 단계가 채우는 항목)
CYCLE = {
    "비급여": ("monthly", ["np"]),
    "병원평가": ("weekly", ["grades"]),
    "우수기관": ("weekly", ["good"]),
    "자동차보험": ("weekly", ["car"]),
}


def load_old():
    try:
        return json.load(open(os.path.join(OUT, "places.json"), encoding="utf-8"))
    except Exception:
        return {}


def is_due(step, fetched):
    """매월 1일 이후 첫 실행(monthly), 매주 월요일 이후 첫 실행(weekly)에 받음. 전부 받기면 항상."""
    if FULL or step not in CYCLE:
        return True
    last = fetched.get(step)
    if not last:
        return True
    today = NOW.date()
    start = today.replace(day=1) if CYCLE[step][0] == "monthly" else today - timedelta(days=today.weekday())
    return last < start.isoformat()


def reuse(step, places, old_by_id):
    """받지 않거나 실패한 단계는 지난번 값을 그대로 씀."""
    for p in places:
        o = old_by_id.get(p["id"])
        if o:
            for f in CYCLE[step][1]:
                if f in o:
                    p[f] = o[f]


def main():
    if not KEY:
        sys.exit("DATA_GO_KR_KEY 가 없습니다. 저장소 Settings → Secrets 에 등록하세요.")
    os.makedirs(OUT, exist_ok=True)
    t0 = time.time()
    try:
        places = collect_core()
        log(f"완료: 병·의원·약국 ({time.time() - t0:.0f}초)")
    except Exception as e:
        status["errors"].append(f"[핵심] {e}")
        json.dump(status, open(os.path.join(OUT, "status.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        log(f"핵심 자료 실패 — 기존 places.json 유지: {e}")
        sys.exit(1)
    old = load_old()
    old_by_id = {p["id"]: p for p in old.get("places", [])}
    fetched = dict(old.get("fetched", {}))
    log("수집 방식: " + ("전부 받기" if FULL else "주기별 받기 (비급여 매월, 평가·우수기관·자동차보험 매주)"))
    for step, fn in [("심평원 연결", lambda: link_hira(places)), ("비급여", lambda: collect_nonpay(places)),
                     ("병원평가", lambda: collect_asm(places)), ("우수기관", lambda: collect_excellent(places)),
                     ("자동차보험", lambda: collect_car(places)), ("동 보완", lambda: fill_dongs(places))]:
        if not is_due(step, fetched):
            reuse(step, places, old_by_id)
            status["notes"].append(f"{step}: 이번에는 받지 않고 {fetched.get(step)} 자료 사용")
            log(f"건너뜀: {step} (지난 자료 사용, {fetched.get(step)} 받음)")
            continue
        t0 = time.time()
        try:
            fn()
            if step in CYCLE:
                fetched[step] = NOW.date().isoformat()
            log(f"완료: {step} ({time.time() - t0:.0f}초)")
        except Exception as e:
            if step in CYCLE:
                reuse(step, places, old_by_id)
            status["errors"].append(f"{step}: {e}" + (" → 지난 자료 유지" if step in CYCLE else ""))
            log(f"실패(계속 진행): {step} — {e}")
    for step in CYCLE:  # 화면 확인용 개수 (받지 않은 단계도 포함)
        f = CYCLE[step][1][0]
        status["counts"][{"np": "with_nonpay", "grades": "with_grades", "good": "excellent", "car": "car"}[f]] = sum(1 for p in places if p.get(f))
    t0 = time.time()
    try:
        holidays = collect_holidays()
        log(f"완료: 공휴일 ({time.time() - t0:.0f}초)")
    except Exception as e:
        status["errors"].append(f"공휴일: {e}")
        holidays = []
    places = [p for p in places if p["name"]]
    for p in places:
        p.pop("ykiho", None)
    data = {
        "updated": NOW.strftime("%Y-%m-%d %H:%M"), "fetched": fetched, "holidays": holidays, "np_groups": NP_GROUPS,
        "dongs": sorted({p["dong"] for p in places if p["dong"] and p["dong"] != "기타"}), "places": places,
    }
    json.dump(data, open(os.path.join(OUT, "places.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    status["ok"] = True
    status["counts"]["places"] = len(places)
    json.dump(status, open(os.path.join(OUT, "status.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log(json.dumps(status["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
