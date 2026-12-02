# 의정부 병원 길잡이

지금 문 연 병원·약국, 비급여 가격 비교, 병원 성적표(심평원 평가), 교통사고(자동차보험) 진료기관을 **동네(법정동)별로** 찾는 사이트입니다.
화면은 GitHub Pages, 데이터는 GitHub Actions가 매일 새벽(한국시간 05:17) 공공데이터 API에서 받아 갱신합니다.

- AI 판단 없음: 신고 자료를 정해진 규칙으로 거르고 정렬만 합니다.
- 내 위치를 묻지 않습니다. 동네는 사용자가 직접 고릅니다.
- 서버가 없습니다. 공공데이터 인증키는 GitHub Secrets에만 있고 화면 코드에는 없습니다.

## 폴더 구성

| 경로 | 내용 |
|---|---|
| `web/index.html`, `web/app.css`, `web/app.js` | 화면 (약봉투·처방전 디자인, PC·휴대전화 겸용) |
| `web/config.js` | 브이월드 지도 키 (비워 두면 지도 대신 길찾기 버튼만) |
| `web/lib/` | Leaflet 지도 라이브러리 |
| `web/data/places.json` | 수집된 데이터 (Actions가 자동으로 채움) |
| `web/data/status.json` | 수집 결과 점검표 (건수, 오류, 응답 항목 이름) |
| `collector/collect.py` | 수집기 (파이썬 표준 라이브러리만 사용) |
| `.github/workflows/update.yml` | 매일 수집 → 저장 → Pages 배포 |

## 처음 설정 (한 번만)

1. **공공데이터포털 활용신청** — 아래 8개 API를 각각 활용신청합니다. 인증키는 계정에 하나입니다.
   | API | 링크 |
   |---|---|
   | 국립중앙의료원 전국 병·의원 찾기 서비스 | https://www.data.go.kr/data/15000736/openapi.do |
   | 국립중앙의료원 전국 약국 정보 조회 서비스 | https://www.data.go.kr/data/15000576/openapi.do |
   | 건강보험심사평가원 병원정보서비스 | https://www.data.go.kr/data/15001698/openapi.do |
   | 건강보험심사평가원 비급여진료비정보조회서비스 | https://www.data.go.kr/data/15001700/openapi.do |
   | 건강보험심사평가원 병원평가정보서비스 | https://www.data.go.kr/data/15094093/openapi.do |
   | 건강보험심사평가원 우수기관병원평가정보서비스 | https://www.data.go.kr/data/15094089/openapi.do |
   | 건강보험심사평가원 자동차보험진료(청구)기관조회서비스 | https://www.data.go.kr/data/15144101/openapi.do |
   | 한국천문연구원 특일 정보 | https://www.data.go.kr/data/15012690/openapi.do |
2. **Secrets 등록** — 저장소 Settings → Secrets and variables → Actions → New repository secret
   이름 `DATA_GO_KR_KEY`, 값은 공공데이터포털 '일반 인증키(Decoding)'.
3. **Pages 켜기** — Settings → Pages → Build and deployment → Source: **GitHub Actions**.
4. **첫 실행** — Actions → '데이터 수집·배포' → Run workflow.
5. **지도 키(선택)** — 브이월드에서 이 사이트 주소(예: `https://<계정>.github.io/<저장소>/`)를 서비스 URL로 등록한 키를 `web/config.js`에 넣습니다.

## 첫 수집 후 확인

`web/data/status.json`을 열어 봅니다.

- `counts`: API별 건수. `nmc_hospital`, `nmc_pharmacy`가 0이면 핵심 자료가 안 받아진 것입니다(이 경우 이전 데이터 유지).
- `notes`: 심평원과 국립중앙의료원 기관 연결률.
- `errors`: 실패한 단계와 이유. `SERVICE_KEY_IS_NOT_REGISTERED_ERROR`는 해당 API 활용신청이 아직 반영되지 않은 것입니다(승인 후 1~2시간).
- `samples`: 각 API 응답의 항목 이름. 비급여·평가 항목이 비어 있으면 이 이름을 보고 `collector/collect.py` 맨 위 `FIELD` 표의 이름을 고칩니다.

## 운영 기준

- 비급여 가격은 병원급 이상 기관이 신고한 값입니다. 동네 의원은 자료에 없습니다.
- 성적표는 순위가 아닙니다. 기본 정렬은 가나다순이며 '평가 대상 아님'은 나쁜 결과가 아닙니다.
- 진료시간은 기관이 신고한 값입니다. 화면마다 "방문 전 전화 확인"을 안내합니다.
- 응급 판단·의료 판단을 하지 않으며 응급 상황은 119로 안내합니다.
