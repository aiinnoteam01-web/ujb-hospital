"""의정부 병원 길잡이 — 공공데이터 수집기

GitHub Actions 에서 하루 한 번 실행되어 web/data/places.json 과 web/data/status.json 을 만듭니다.
- 표준 라이브러리만 사용합니다 (pip 설치 불필요).
- 인증키는 환경변수 DATA_GO_KR_KEY (공공데이터포털 '일반 인증키(Decoding)') 로 받습니다.
- 핵심 자료(국립중앙의료원 병·의원·약국)가 실패하면 기존 파일을 지우지 않고 실패로 끝냅니다.
- 나머지 자료(심평원 비급여·평가·자동차보험, 공휴일)는 실패해도 그 부분만 비워 두고 계속합니다.
- 응답 항목 이름은 status.json 의 'samples' 에 기록해 두어, 이름이 다르면 FIELD 표만 고치면 됩니다.
"""
import json, os, re, sys, time, urllib.parse, urllib.request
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

# 응답 항목 이름 후보 (앞에서부터 찾음). 첫 수집 후 status.json 'samples' 를 보고 필요하면 고칩니다.
FIELD = {
    "np_item": ["npayKorNm", "npayItemNm", "itemNm", "korNm", "npayNm"],
    "np_amt": ["curAmt", "amt", "npayAmt", "maxPrc", "prc"],
    "asm_item": ["asmNm", "asmItemNm", "evlNm", "asmGrdItemNm"],
    "asm_grade": ["asmGrd", "asmGrdNm", "grd", "grdNm"],
    "asm_year": ["asmYr", "evlYr", "asmYm", "yr"],
}
# 화면에 고를 수 있게 보여 줄 비급여 항목 (이름에 이 글자가 들어 있으면 같은 항목으로 묶음)
NP_GROUPS = ["도수치료", "MRI", "초음파", "1인실", "진단서"]

status = {"ok": False, "run_at": NOW.isoformat(timespec="seconds"), "counts": {}, "errors": [], "samples": {}, "notes": []}


def log(msg):
    print(msg, flush=True)


def call(url, params, tries=3):
    """공공데이터 API 호출 → (header 결과코드, item 목록, totalCount)."""
    q = urllib.parse.urlencode({"serviceKey": KEY, **params})
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(f"{url}?{q}", timeout=40) as r:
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


def call_all(url, params, rows=1000, max_pages=10):
    out, page = [], 1
    while page <= max_pages:
        code, items, total = call(url, {**params, "numOfRows": rows, "pageNo": page})
        out += items
        if len(out) >= total or not items:
            break
        page += 1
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
    hosp = call_all(f"{NMC}/HsptlAsembySearchService/getHsptlMdcncListInfoInqire", {"Q0": SIDO, "Q1": SIGUNGU})
    phar = call_all(f"{NMC}/ErmctInsttInfoInqireService/getParmacyListInfoInqire", {"Q0": SIDO, "Q1": SIGUNGU})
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


# ---------------------------------------------------------------- 3. 비급여·평가·우수기관
def collect_hira_details(places):
    np_n = asm_n = 0
    first_np = first_asm = True
    for p in places:
        if not p["ykiho"]:
            continue
        if is_hospital_level(p["level"]):
            try:
                _, items, _ = call(f"{HIRA}/nonPaymentDamtInfoService/getNonPaymentItemHospDtlList", {"ykiho": p["ykiho"], "numOfRows": 500})
                if first_np and items:
                    sample("hira_nonpay", items); first_np = False
                for it in items:
                    name, amt = pick(it, FIELD["np_item"]), digits(str(pick(it, FIELD["np_amt"])))
                    if name and amt:
                        p["np"].append({"item": name, "amt": int(amt)})
                np_n += 1 if p["np"] else 0
            except Exception as e:
                status["errors"].append(f"비급여 {p['name']}: {e}")
        try:
            _, items, _ = call(f"{HIRA}/hospAsmInfoService1/getHospAsmInfo1", {"ykiho": p["ykiho"], "numOfRows": 100})
            if first_asm and items:
                sample("hira_asm", items); first_asm = False
            for it in items:
                item, grade = pick(it, FIELD["asm_item"]), pick(it, FIELD["asm_grade"])
                if item and grade:
                    p["grades"].append({"item": item, "grade": str(grade), "year": str(pick(it, FIELD["asm_year"]))})
            asm_n += 1 if p["grades"] else 0
            _, ex, _ = call(f"{HIRA}/exclInstHospAsmInfoService1/getExclInstHospAsmInfo1", {"ykiho": p["ykiho"], "numOfRows": 10})
            p["good"] = len(ex) > 0
        except Exception as e:
            status["errors"].append(f"평가 {p['name']}: {e}")
        time.sleep(0.05)
    status["counts"]["with_nonpay"] = np_n
    status["counts"]["with_grades"] = asm_n


def collect_car(places):
    items = call_all(f"{HIRA}/adscDamtDmdAdmInqService1.1/getAdscDamtDmdAdmList1.1", {"sidoCd": "310000"}, max_pages=20)
    sample("hira_car", items)
    status["counts"]["hira_car_rows"] = len(items)
    yk = {i.get("ykiho") for i in items if i.get("ykiho")}
    names = {norm_name(i.get("yadmNm")) for i in items if i.get("yadmNm")}
    for p in places:
        p["car"] = bool((p["ykiho"] and p["ykiho"] in yk) or (p["kind"] != "약국" and norm_name(p["name"]) in names))
    status["counts"]["car"] = sum(1 for p in places if p["car"])


def collect_holidays():
    days = []
    for y in (NOW.year, NOW.year + 1):
        for m in range(1, 13):
            _, items, _ = call(f"{KASI}/getRestDeInfo", {"solYear": str(y), "solMonth": f"{m:02d}", "numOfRows": 50})
            days += [f"{i['locdate'][:4]}-{i['locdate'][4:6]}-{i['locdate'][6:]}" for i in items if i.get("isHoliday") == "Y" and i.get("locdate")]
    status["counts"]["holidays"] = len(days)
    return sorted(set(days))


def main():
    if not KEY:
        sys.exit("DATA_GO_KR_KEY 가 없습니다. 저장소 Settings → Secrets 에 등록하세요.")
    os.makedirs(OUT, exist_ok=True)
    try:
        places = collect_core()
    except Exception as e:
        status["errors"].append(f"[핵심] {e}")
        json.dump(status, open(os.path.join(OUT, "status.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        log(f"핵심 자료 실패 — 기존 places.json 유지: {e}")
        sys.exit(1)
    for step, fn in [("심평원 연결", lambda: link_hira(places)), ("비급여·평가", lambda: collect_hira_details(places)),
                     ("자동차보험", lambda: collect_car(places))]:
        try:
            fn()
            log(f"완료: {step}")
        except Exception as e:
            status["errors"].append(f"{step}: {e}")
            log(f"실패(계속 진행): {step} — {e}")
    try:
        holidays = collect_holidays()
    except Exception as e:
        status["errors"].append(f"공휴일: {e}")
        holidays = []
    places = [p for p in places if p["name"]]
    for p in places:
        p.pop("ykiho", None)
    data = {
        "updated": NOW.strftime("%Y-%m-%d %H:%M"), "holidays": holidays, "np_groups": NP_GROUPS,
        "dongs": sorted({p["dong"] for p in places if p["dong"] and p["dong"] != "기타"}), "places": places,
    }
    json.dump(data, open(os.path.join(OUT, "places.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    status["ok"] = True
    status["counts"]["places"] = len(places)
    json.dump(status, open(os.path.join(OUT, "status.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log(json.dumps(status["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
