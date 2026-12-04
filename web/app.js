/* 의정부 병원 길잡이 — 화면 (데이터: data/places.json, 수집: collector/collect.py)
   순서: 용법(메뉴) → 숫자 칸 → 동네 → 조건 → 장부(30곳씩) → 진료안내서(dialog)
   AI 판단 없음: 모든 결과는 신고 자료를 정해진 규칙으로 거르고 정렬한 것입니다. 내 위치는 쓰지 않습니다. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const won = (n) => (n == null ? "-" : `${Math.round(n).toLocaleString("ko-KR")}원`);
  const wonRange = (x) => (x.max ? `${won(x.amt)} ~ ${won(x.max)}` : won(x.amt)); // 같은 항목 여러 가격 신고 시 최저~최고
  const KEY = String(window.VWORLD_KEY || "").trim(); // config.js
  const PAGE = 30;
  const DAY =["일", "월", "화", "수", "목", "금", "토"];
  const DAYKEY = [["1", "월"], ["2", "화"], ["3", "수"], ["4", "목"], ["5", "금"], ["6", "토"], ["7", "일"], ["8", "공휴일"]];
  const S = { tab: "now", dong: "전체", kind: "전체", car: false, np: null, asm: null, asmMore: false, shown: PAGE, from: "now" };
  let DATA = { places: [], holidays: [], dongs: [], np_groups: [] };
  let NOW = null;

  // ---------- 시간 ----------
  function nowInfo() {
    const d = new Date();
    const ymd = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    const hol = (DATA.holidays || []).includes(ymd), wd = d.getDay();
    const hh = String(d.getHours()).padStart(2, "0"), mm = String(d.getMinutes()).padStart(2, "0");
    return { key: hol ? "8" : String(wd === 0 ? 7 : wd), hhmm: d.getHours() * 100 + d.getMinutes(), hol,
      label: `${d.getMonth() + 1}월 ${d.getDate()}일 ${DAY[wd]}요일${hol ? "(공휴일)" : ""} ${hh}:${mm}` };
  }
  const hm = (s) => `${s.slice(0, 2)}:${s.slice(2, 4)}`;
  const today = (p) => p.hours && p.hours[NOW.key];
  function isOpen(p) {
    const h = today(p); if (!h) return false;
    const s = +h[0], e = +h[1];
    return e <= s ? NOW.hhmm >= s || NOW.hhmm < e : NOW.hhmm >= s && NOW.hhmm < e;
  }
  // 외래 진료 끝나는 시각 (응급실 기관은 응급실과 따로 표시)
  function until(p) {
    const h = today(p); if (!h) return "오늘 휴진";
    if (+h[0] === 0 && +h[1] >= 2359) return "24시간";
    return `${hm(h[1])}까지`;
  }
  const closeRank = (p) => { const h = today(p); if (!h) return -1; const s = +h[0], e = +h[1]; return e <= s ? e + 2400 : e; };

  // ---------- 비급여 · 평가 ----------
  // 비급여 항목: 화면 이름(label) ↔ 심평원 표준 항목명(item). 정확히 같은 항목끼리만 비교합니다.
  const npItem = (label) => { const g = (DATA.np_groups || []).find((x) => (x.label || x) === label); return g ? (g.item || g) : label; };
  function npOf(p, label) { const it = npItem(label); return (p.np || []).find((x) => x.item === it) || null; }
  const prettyItem = (s) => String(s).replace(/\//g, " › ");
  function median(arr) { if (!arr.length) return null; const a = [...arr].sort((x, y) => x - y), i = Math.floor(a.length / 2); return a.length % 2 ? a[i] : (a[i - 1] + a[i]) / 2; }
  // 병원별 판정: 신고 가격 범위(최저~최고) 전체를 의정부 중간값과 비교
  function cmp(x, med) {
    if (!x || med == null) return null;
    const lo = x.amt, hi = x.max || x.amt;
    if (hi <= med * 0.9) return ["s-low", "중간값보다 낮음"];
    if (lo >= med * 1.1) return ["s-high", "중간값보다 높음"];
    if (lo > med * 0.9 && hi < med * 1.1) return ["s-mid", "중간값과 비슷"];
    return ["s-wide", "가격 폭 넓음"];
  }
  const gradeOf = (p, item) => (p.grades || []).find((g) => g.item === item);
  const goods = (p) => (Array.isArray(p.good) ? p.good : []);          // 우수기관으로 선정된 평가 항목들
  const isGood = (p, item) => goods(p).includes(item);
  const gradeText = (g) => (g === "0등급" ? "등급 없음" : g);
  const ASM_TOP = 8;  // 평가 항목 버튼: 평가 기관이 많은 순으로 8개 먼저, 나머지는 '더보기'
  function asmAll() {
    const c = new Map();
    for (const p of DATA.places) for (const g of p.grades || []) c.set(g.item, (c.get(g.item) || 0) + 1);
    return [...c.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "ko"));
  }
  const asmItems = () => asmAll().slice(0, ASM_TOP).map((x) => x[0]);
  // 심평원이 우수기관을 발표하는 항목인지: 받은 자료에 그 항목 우수기관이 한 곳이라도 있으면 발표 항목으로 봄
  const goodProgram = (item) => DATA.places.some((p) => isGood(p, item));
  const stamp = (cls, t) => `<span class="stamp ${cls}">${esc(t)}</span>`;
  function statusStamps(p) {
    const out = [p.er ? stamp("s-er", "응급실") : isOpen(p) ? stamp("s-open", "진료 중") : stamp("s-closed", "지금 진료 안 함")];
    if (p.car) out.push(stamp("s-car", "자동차보험"));
    if (goods(p).length) out.push(stamp("s-good", `평가 우수 ${goods(p).length}개 항목`));
    return out.join("");
  }

  // ---------- 목록 계산 ----------
  function base() {
    const P = DATA.places;
    if (S.tab === "price") return P.filter((p) => npOf(p, S.np));
    if (S.tab === "grade") return P.filter((p) => gradeOf(p, S.asm));
    // 응급실은 24시간 운영이라 외래 진료시간이 끝나도 항상 목록에 나옴
    return P.filter((p) => (p.er || isOpen(p)) && (S.kind === "전체" || p.kind === S.kind) && (!S.car || p.car));
  }
  function sorted(list) {
    if (S.tab === "price") return list.sort((a, b) => npOf(a, S.np).amt - npOf(b, S.np).amt);
    if (S.tab === "grade") return list.sort((a, b) => a.name.localeCompare(b.name, "ko"));
    return list.sort((a, b) => (b.er - a.er) || (closeRank(b) - closeRank(a)) || a.name.localeCompare(b.name, "ko"));
  }
  const inDong = (p) => S.dong === "전체" || p.dong === S.dong;

  // ---------- 그리기 ----------
  const MENUS = [["now", "지금 진료"], ["price", "비급여 비교"], ["grade", "평가 정보"], ["car", "교통사고 진료"]];
  const activeMenu = () => (S.tab === "now" && S.car ? "car" : S.tab);
  function renderMenus() {
    const act = activeMenu();
    $("#menus").innerHTML = MENUS.map(([k, t]) => `<button type="button" data-menu="${k}"${k === act ? ' aria-current="page"' : ""}><span class="mk" aria-hidden="true">${k === act ? "■" : "□"}</span>${t}</button>`).join("");
    $("#lead").textContent = { now: "지금 문 연 병원·약국을 동네별로 찾습니다", car: "교통사고 후 자동차보험으로 진료받을 수 있는 곳을 찾습니다", price: "비급여 항목별로 병원 가격을 비교합니다", grade: "심평원 평가 결과를 동네별로 봅니다" }[act];
  }
  function renderTiles(all) {
    let tiles, note;
    if (S.tab === "price") {
      const v = all.map((p) => npOf(p, S.np).amt);
      const hi = all.map((p) => npOf(p, S.np).max || npOf(p, S.np).amt);
      tiles = [["비교 병원", `${v.length}곳`], ["최저가", won(v.length ? Math.min(...v) : null)], ["중간값", won(median(v))], ["최고가", won(hi.length ? Math.max(...hi) : null)]];
      note = `비교 병원 ${v.length}곳은 '${S.np}' 가격을 신고한 의정부 병원급 기관 수로, 중간값은 이 ${v.length}곳의 최저 신고가로 계산합니다. 병원마다 신고한 가격 범위 전체를 중간값과 견줘 판정합니다. 동네 의원은 자료에 없습니다.`;
    } else if (S.tab === "grade") {
      const gs = all.map((p) => gradeOf(p, S.asm));
      tiles = [[`${S.asm} 평가 기관`, `${all.length}곳`], ["1등급 기관", `${gs.filter((g) => /^1/.test(g.grade)).length}곳`], ["이 항목 우수기관", goodProgram(S.asm) ? `${all.filter((p) => isGood(p, S.asm)).length}곳` : "해당 없음"], ["등급제외·등급 없음", `${gs.filter((g) => g.grade === "등급제외" || gradeText(g.grade) === "등급 없음").length}곳`]];
      note = "심평원 평가 결과를 그대로 옮겼습니다. 순위가 아니며, 평가 대상이 아닌 기관은 목록에 나오지 않습니다." + (goodProgram(S.asm) ? "" : ` '${S.asm}' 항목은 심평원이 우수기관을 발표하지 않습니다.`);
    } else {
      const P = DATA.places, open = P.filter((p) => p.er || isOpen(p));
      tiles = [["지금 문 연 곳", `${open.length}곳`], ["24시간 응급실", `${P.filter((p) => p.er).length}곳`], ["문 연 약국", `${open.filter((p) => p.kind === "약국").length}곳`], ["자동차보험 진료", `${open.filter((p) => p.car).length}곳`]];
      note = `${NOW.label} 기준입니다. 진료시간은 기관이 신고한 값이라 실제와 다를 수 있습니다.`;
    }
    $("#tiles").innerHTML = tiles.map(([l, v]) => `<div class="tile"><span>${esc(l)}</span><b>${esc(v)}</b></div>`).join("");
    $("#tile-note").textContent = `※ ${note}`;
  }
  function renderDongs(all) {
    const names = ["전체", ...DATA.dongs];
    $("#dong-note").textContent = { now: "숫자는 지금 문 연 곳 수", price: "숫자는 이 항목을 신고한 병원 수", grade: "숫자는 이 항목 평가 대상 기관 수" }[S.tab] + " · 법정동 기준";
    $("#dongs").innerHTML = names.map((d) => {
      const n = d === "전체" ? all.length : all.filter((p) => p.dong === d).length;
      return `<button type="button" class="chip" data-dong="${esc(d)}" aria-pressed="${S.dong === d}"><span>${esc(d)}</span><small>${n}곳</small></button>`;
    }).join("");
  }
  const chips = (key, vals, cur) => vals.map((v) => `<button type="button" class="chip" data-${key}="${esc(v)}" aria-pressed="${v === cur}">${esc(v)}</button>`).join("");
  function renderConds() {
    let h = "";
    if (S.tab === "now") h = `<div class="grp" role="group" aria-label="종류"><span class="lbl">종류</span>${chips("kind", ["전체", "병·의원", "약국", "응급실"], S.kind)}</div><button type="button" class="chip" data-car="1" aria-pressed="${S.car}">자동차보험 진료만</button>`;
    if (S.tab === "price") h = `<div class="grp" role="group" aria-label="비급여 항목"><span class="lbl">항목</span>${chips("np", DATA.np_groups.map((g) => g.label || g), S.np)}</div>`;
    if (S.tab === "grade") {
      const all = asmAll(), rest = all.length - ASM_TOP;
      const shown = S.asmMore ? all : all.filter((x, i) => i < ASM_TOP || x[0] === S.asm);  // 접혀 있어도 고른 항목은 보이게
      h = all.length ? `<div class="grp" role="group" aria-label="평가 항목"><span class="lbl">평가 항목</span>${shown.map(([v]) => `<button type="button" class="chip" data-asm="${esc(v)}" aria-pressed="${v === S.asm}">${esc(v)}</button>`).join("")}${rest > 0 ? `<button type="button" class="chip more-chip" data-asmmore="1" aria-expanded="${S.asmMore}">${S.asmMore ? "접기 ▴" : `더보기 ${rest}개 ▾`}</button>` : ""}</div>` : "";
    }
    $("#conds").innerHTML = h;
  }
  function row(p, i) {
    let a, b, tags;
    if (S.tab === "price") {
      const it = npOf(p, S.np), c = cmp(it, MED);
      a = [S.np, "비급여 항목"]; b = [wonRange(it), it.max ? "신고 가격(최저~최고)" : "신고 가격"]; tags = c ? stamp(c[0], c[1]) : "";
    } else if (S.tab === "grade") {
      const g = gradeOf(p, S.asm);
      a = [S.asm, "평가 항목"]; b = [gradeText(g.grade), "등급"]; tags = isGood(p, S.asm) ? stamp("s-good", "이 항목 우수기관") : "";
    } else { a = [p.dept, "진료과목"]; b = p.er ? ["24시간", `응급실 · 외래 ${isOpen(p) ? until(p) : "마감"}`] : [until(p), "오늘 진료"]; tags = statusStamps(p); }
    return `<button type="button" class="row" data-id="${esc(p.id)}"><span class="no">${String(i + 1).padStart(2, "0")}</span>
      <span class="nm"><b>${esc(p.name)}</b><span>${esc(p.dong)} · ${esc(p.level)} · ${esc(p.addr)}</span></span>
      <span class="col"><b>${esc(a[0])}</b><span>${a[1]}</span></span><span class="col b"><b>${esc(b[0])}</b><span>${b[1]}</span></span>
      <span class="tags">${tags}</span></button>`;
  }
  let MED = null;
  function renderList(all) {
    const list = sorted(all.filter(inDong));
    MED = S.tab === "price" ? median(all.map((p) => npOf(p, S.np).amt)) : null;
    $("#list-title").textContent = { now: "진료 장부", price: "가격 장부", grade: "평가 장부" }[S.tab];
    $("#count").textContent = `${list.length.toLocaleString()}곳`;
    const parts = [S.dong === "전체" ? "모든 동네" : S.dong];
    if (S.tab === "now") parts.push(S.kind === "전체" ? "모든 종류" : S.kind, "지금 진료", ...(S.car ? ["자동차보험"] : []), "응급실 먼저, 늦게까지 여는 순");
    if (S.tab === "price") parts.push(S.np, "낮은 가격 순");
    if (S.tab === "grade") parts.push(S.asm || "", "가나다순");
    $("#cond").textContent = parts.join(" · ");
    const box = $("#list");
    if (!DATA.places.length) { box.innerHTML = `<p class="empty">아직 데이터가 수집되지 않았습니다. GitHub Actions의 '데이터 수집·배포'를 실행하면 채워집니다.</p>`; return; }
    if (!list.length) { box.innerHTML = `<p class="empty">조건에 맞는 곳이 없어요. 동네나 조건을 바꿔 보세요.</p>`; return; }
    box.innerHTML = list.slice(0, S.shown).map(row).join("") + (list.length > S.shown ? `<button type="button" class="more" data-more="1">${PAGE}곳 더 보기 (${S.shown}/${list.length})</button>` : "");
  }
  function draw() {
    NOW = nowInfo();
    $("#updated").textContent = DATA.updated ? `${DATA.updated} 수집 · 지금 ${NOW.label}` : "데이터 수집 전";
    const all = base();
    renderMenus(); renderTiles(all); renderDongs(all); renderConds(); renderList(all);
    $("#foot-note").textContent = "· " + (S.tab === "price" ? "비급여 가격은 기관이 신고한 값이며 실제 금액은 다를 수 있습니다." : S.tab === "grade" ? "'평가 대상 아님'은 나쁜 결과를 뜻하지 않습니다." : "진료시간은 기관이 신고한 값이라 바뀔 수 있습니다. 방문 전 꼭 전화로 확인하세요.");
  }

  // ---------- 진료안내서 ----------
  let MAP = null;
  function secTime(p) {
    // 길찾기: 상호+주소를 함께 넘기면 검색이 안 되므로 따로 넘김
    const road = (p.addr || "").replace(/\s*\(.*$/, "").replace(/,.*$/, "").trim();  // "경기도 의정부시 동일로 712"
    const naver = `https://map.naver.com/p/search/${encodeURIComponent(road || p.name)}`;     // 네이버: 도로명 주소로 위치 검색
    const kakao = p.lat && p.lng
      ? `https://map.kakao.com/link/to/${encodeURIComponent(p.name.replace(/,/g, " "))},${p.lat},${p.lng}`  // 카카오: 좌표로 바로 길찾기(도착지)
      : `https://map.kakao.com/link/search/${encodeURIComponent(road || p.name)}`;
    const rows = DAYKEY.map(([k, d]) => { const h = p.hours && p.hours[k]; return `<tr${k === NOW.key ? ' class="hl"' : ""}><td>${d}${k === NOW.key ? " (오늘)" : ""}</td><td>${h ? `${hm(h[0])} ~ ${hm(h[1])}` : "휴진 또는 정보 없음"}</td></tr>`; }).join("");
    const mapBox = KEY && p.lat ? `<div id="vmap" class="vmap" role="region" aria-label="${esc(p.name)} 위치 지도"></div>` : `<p class="nomap">${p.lat ? "지도 키가 설정되지 않아 지도를 표시하지 않습니다." : "좌표 정보가 없어 지도를 표시하지 못했습니다."} 아래 길찾기를 이용하세요.</p>`;
    return `<table class="t"><tbody><tr><th>오늘 진료</th><td><b>${p.er ? "응급실 24시간" : esc(until(p))}</b>${p.er ? `<br><small class="muted">외래 진료 ${isOpen(p) ? esc(until(p)) : "마감"}</small>` : ""}</td><th>전화</th><td>${p.tel ? `<a href="tel:${esc(p.tel.replace(/[^0-9]/g, ""))}"><b>${esc(p.tel)}</b></a>` : "-"}</td></tr></tbody></table>
      ${mapBox}
      <div class="ext"><a href="${naver}" target="_blank" rel="noopener">네이버지도 길찾기 ↗</a><a href="${kakao}" target="_blank" rel="noopener">카카오맵 길찾기 ↗</a></div>
      <div class="scroll"><table class="t"><thead><tr><th>요일</th><th>${p.er ? "외래 진료시간 (응급실은 24시간)" : "진료시간"}</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  function secPrice(p) {
    if (!(p.np || []).length) return `<p class="muted">이곳은 심평원 비급여 가격 자료(병원급 이상)에 없습니다. 가격은 기관에 직접 문의하세요.</p>`;
    const meds = new Map();  // 항목별 의정부 병원들의 최저 신고가 목록
    for (const q of DATA.places) for (const x of q.np || []) { if (!meds.has(x.item)) meds.set(x.item, []); meds.get(x.item).push(x.amt); }
    const cur = S.np ? npItem(S.np) : null;
    const items = [...p.np].sort((a, b) => (b.item === cur) - (a.item === cur) || a.item.localeCompare(b.item, "ko"));
    return `<div class="scroll"><table class="t"><thead><tr><th>항목</th><th>이 병원</th><th>의정부 중간값</th><th>비교</th></tr></thead><tbody>${items.map((x) => {
      const list = meds.get(x.item) || [], m = median(list), c = cmp(x, m), hl = S.from === "price" && x.item === cur;
      const sub = (x.sub || []).map((s) => `<li>${esc(s.n)} <b>${won(s.a)}${s.b ? ` ~ ${won(s.b)}` : ""}</b></li>`).join("");
      return `<tr${hl ? ' class="hl"' : ""}><td>${esc(prettyItem(x.item))}${sub ? `<ul class="sub">${sub}</ul>` : ""}</td><td>${wonRange(x)}</td><td>${won(m)}<br><small class="muted">${list.length}곳 기준</small></td><td>${c ? stamp(c[0], c[1]) : "-"}</td></tr>`;
    }).join("")}</tbody></table></div><p class="muted">※ 기관이 신고한 가격이며 실제 금액은 다를 수 있습니다. 중간값은 같은 항목을 신고한 의정부 병원들의 최저 신고가로 계산하며, 몇 곳 기준인지 중간값 아래에 적었습니다. 판정은 이 병원의 신고 가격 범위 전체로 합니다: 최고가까지 중간값보다 10% 이상 싸면 '낮음', 최저가부터 10% 이상 비싸면 '높음', 범위 전체가 ±10% 안이면 '비슷', 범위가 중간값을 걸치면 '가격 폭 넓음'. 가격이 여러 개인 항목은 병원이 쓴 세부 명칭별 가격을 함께 보여 줍니다.</p>`;
  }
  function secGrade(p) {
    const items = [...new Set([...asmItems(), ...(p.grades || []).map((g) => g.item), ...goods(p)])];
    const rows = items.map((it) => {
      const g = gradeOf(p, it), hl = S.from === "grade" && it === S.asm;
      return `<tr${hl ? ' class="hl"' : ""}><td>${esc(it)}</td><td>${g ? esc(gradeText(g.grade)) : '<span class="muted">평가 대상 아님</span>'}${isGood(p, it) ? " " + stamp("s-good", "우수") : ""}</td></tr>`;
    }).join("");
    return `<div class="scroll"><table class="t"><thead><tr><th>평가 항목</th><th>등급</th></tr></thead><tbody>${rows || '<tr><td colspan="2">평가 자료가 없습니다.</td></tr>'}</tbody></table></div>
      <p class="muted">※ '우수'는 심평원이 우수기관을 발표하는 항목(고혈압·당뇨병, 천식, 폐렴, 암 수술 등)에서 1등급(천식은 양호)을 받아 우수기관 목록에 오른 경우입니다. '평가 대상 아님'·'등급제외'·'등급 없음'은 나쁜 결과를 뜻하지 않습니다. 평가 시기는 심평원 원문에서 확인하세요. <a href="https://www.hira.or.kr/" target="_blank" rel="noopener"><b>심평원 원문 보기 ↗</b></a></p>`;
  }
  const secCar = (p) => `<p><b>${p.car ? "자동차보험 진료(청구) 기관입니다." : "자동차보험 진료기관 목록에서 찾지 못했습니다. 진료 전 기관에 확인하세요."}</b></p><p class="muted">※ 심평원 자동차보험 진료(청구)기관 목록 기준</p>`;
  const SEC = { time: ["진료시간·위치", secTime], price: ["비급여 가격", secPrice], grade: ["평가 결과", secGrade], car: ["자동차보험", secCar] };
  const ORDER = { now: ["time", "price", "grade", "car"], car: ["time", "car", "price", "grade"], price: ["price", "time", "grade", "car"], grade: ["grade", "time", "price", "car"] };

  function openDetail(p) {
    const dlg = $("#detail"), order = ORDER[S.from] || ORDER.now;
    dlg.innerHTML = `<button type="button" class="d-close" aria-label="닫기">✕</button><div class="d-stamp" aria-hidden="true">확인</div>
      <h2 class="d-title" id="d-title">진료안내서</h2>
      <table class="d-table"><tbody><tr><th>기관명</th><td class="d-name">${esc(p.name)}</td></tr><tr><th>소재지</th><td>${esc(p.addr)}</td></tr><tr><th>종별</th><td>${esc([p.level, p.dept !== p.level ? p.dept : "", p.dong].filter(Boolean).join(" · "))}</td></tr></tbody></table>
      <nav class="d-nav" aria-label="안내서 구역">${order.map((k, i) => `<a href="#sec-${k}"${i === 0 ? ' class="first"' : ""}>${i + 1}. ${SEC[k][0]}</a>`).join("")}</nav>
      ${order.map((k, i) => `<section class="d-sec" id="sec-${k}"><h3>${i + 1}. ${SEC[k][0]}</h3>${SEC[k][1](p)}</section>`).join("")}
      <button type="button" class="d-done">닫 기</button>`;
    dlg.querySelectorAll(".d-close,.d-done").forEach((b) => b.addEventListener("click", () => dlg.close()));
    dlg.querySelectorAll(".d-nav a").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); dlg.querySelector(a.getAttribute("href")).scrollIntoView({ behavior: "smooth" }); }));
    if (!dlg.open) { dlg.showModal(); history.pushState({ detail: 1 }, ""); }
    dlg.scrollTop = 0;
    if (KEY && p.lat && window.L) drawMap(p);
  }
  function drawMap(p) {
    if (MAP) { MAP.remove(); MAP = null; }
    const L = window.L, el = $("#vmap");
    const m = L.map(el, { scrollWheelZoom: false, minZoom: 7, maxZoom: 19 }).setView([p.lat, p.lng], 17);
    m.attributionControl.setPrefix(false);
    L.tileLayer(`https://api.vworld.kr/req/wmts/1.0.0/${encodeURIComponent(KEY)}/Base/{z}/{y}/{x}.png`, { maxZoom: 19, attribution: "배경지도 © 국토교통부 브이월드" }).addTo(m);
    L.marker([p.lat, p.lng], { keyboard: false, title: p.name, icon: L.divIcon({ className: "pin", html: "이곳", iconSize: [46, 46], iconAnchor: [23, 23] }) }).addTo(m);
    setTimeout(() => m.invalidateSize(), 80);
    MAP = m;
  }

  // ---------- 이벤트 ----------
  document.addEventListener("click", (e) => {
    const t = e.target.closest("button"); if (!t) return;
    const d = t.dataset;
    if (d.menu) { if (d.menu === "car") { S.tab = "now"; S.car = true; S.kind = "전체"; } else { S.tab = d.menu; if (d.menu === "now") S.car = false; } S.shown = PAGE; draw(); }
    else if (d.dong) { S.dong = d.dong; S.shown = PAGE; draw(); }
    else if (d.kind) { S.kind = d.kind; S.shown = PAGE; draw(); }
    else if (d.car) { S.car = !S.car; S.shown = PAGE; draw(); }
    else if (d.np) { S.np = d.np; S.shown = PAGE; draw(); }
    else if (d.asm) { S.asm = d.asm; S.shown = PAGE; draw(); }
    else if (d.asmmore) { S.asmMore = !S.asmMore; draw(); }
    else if (d.more) { S.shown += PAGE; draw(); }
    else if (d.id) { const p = DATA.places.find((x) => x.id === d.id); if (p) { S.from = activeMenu(); openDetail(p); } }
  });
  const dlg = $("#detail");
  dlg.addEventListener("close", () => { if (MAP) { MAP.remove(); MAP = null; } if (history.state && history.state.detail) history.back(); });
  window.addEventListener("popstate", () => { if (dlg.open) dlg.close(); });

  // ---------- 시작 ----------
  fetch("data/places.json", { cache: "no-cache" }).then((r) => r.json()).then((j) => {
    DATA = Object.assign(DATA, j);
    const labels = DATA.np_groups.map((g) => g.label || g);
    S.np = labels.find((l) => DATA.places.some((p) => npOf(p, l))) || labels[0] || null;
    S.asm = asmItems()[0] || null;
    draw();
    setInterval(draw, 60 * 1000);
  }).catch(() => { $("#updated").textContent = "데이터를 불러오지 못했습니다"; $("#list").innerHTML = '<p class="empty">데이터 파일을 불러오지 못했습니다. 잠시 후 다시 열어 주세요.</p>'; });
})();
