# LLM 사용 기록

수업 규정(01_Introduction 슬라이드 10): "Keep note of how/when/why you use LLM".
아래 기록은 지금까지의 사용 내역이다. 앞으로 사용할 때마다 표에 한 줄씩 추가할 것.
**"직접 확인한 것" 칸이 중요하다.** 데모 때 질문에 답할 수 있다는 근거가 된다.

| 날짜 | 도구 | 무엇을 (how) | 왜 (why) | 결과물 | 직접 확인한 것 |
|---|---|---|---|---|---|
| 2026-11-11 | Claude | MiniC vs MiniUSD 난이도 비교, 주제 후보 탐색 (쇼룸, 창고, 드론 등) | USD를 처음 접해서 과제 범위 파악 | 주제 후보 목록 | |
| 2026-11-12 | Claude | 데이터센터 주제 구체화, HCL 참고 범위 정리, 제안서 문장 다듬기 | 팀원 아이디어(while문, live binding)를 과제 조건에 맞게 조정 | 제안서 (Plenum) | |
| 2026-11-25 | Claude | 컴파일러 1차 구현: 8단계 모듈, 예제, 테스트 | 전체 구조를 빨리 세우고 단계별로 이해하기 위해 | `plenum/` 1차 버전 | |
| 2026-11-26 | Claude | 수업 자료 요구사항 반영: 스키마 검사, 합성 후 검사, 레코드 리스트, 최적화 패스 2개, .obj 백엔드, usdcat 비교 도구 | 슬라이드 노트의 채점 기준·마일스톤과 맞추기 위해 | `semantic.py`, `records.py`, `optimize.py`, `backends/` (feature/composition 브랜치에 보관) | |
| 2026-11-26 | Claude | composition 제거 버전으로 main 정리, composition 버전은 브랜치로 분리. 스냅샷을 usage() 함수가 파일로 직접 읽게 변경 | 교수님이 composition은 안 해도 된다고 하심. 먼저 감당 가능한 범위부터 | `scene.py`, `evaluate.py`, 테스트 57개 | |

## 기록 예시 (앞으로 이런 식으로)

| 날짜 | 도구 | 무엇을 | 왜 | 결과물 | 직접 확인한 것 |
|---|---|---|---|---|---|
| 2026-12-01 | Claude | compose.py의 fixpoint 반복이 왜 필요한지 질문 | 데모 질문 대비 | 설명 | reference 안의 variant 안의 reference 예제를 직접 만들어 `emit stage`로 확인 |
