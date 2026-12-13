# Jetson 게임 런타임

Jetson Orin Nano에서 Arduino 이벤트를 처리하고 SQLite에 게임 상태를 저장한다. Web은 기존 REST와 MQTT로 결과를 표시한다. [Jetson 컴포넌트](../../components/jetson.md)의 JETSON-001~012와 [Jetson Compose 계획](../progress/jetson-compose.md)을 기준으로 한다.

## 범위 및 착수 조건

- [x] 1차 구현 범위를 합의했다. 기존 게임 규칙에 따른 상태 처리·산책 정산, 실행 ACK를 받는 게임 엔진과 실물 Arduino용 BLE central, 가상 전송을 통한 로컬 통합 검증이다. [게임 규칙](../../specifications/game-rules.md), [테이블 정의](../../specifications/table-definition.md), [Simulator 연동 계획](../requested/simulator-game-engine-integration.md)을 참조한다.
- [ ] 실물 BLE 연결 전에 적용할 프로필의 GATT 연결, 실행 ACK 대기·재시도 기준, 재시작 시 명령 ID 처리 및 방문 코드 매핑을 확인한다. 보호 연결을 사용할 때는 신뢰 장치 등록과 인증도 확인한다. [Arduino 펌웨어 계획](../progress/arduino-device-firmware.md) · [BLE 계약](../../specifications/ble-protocol.md)
- [ ] LLM 요청·응답 스키마와 인자 허용값, 실패·타임아웃 정책을 확정한다. [YOLO 구현](../../../jetson/yolo/README.md)의 음식 인식 결과를 사용하며 [LLM 명세](../../specifications/llm-interface.md)는 담당자와 협의한다.
- [ ] [웹 명령 접수](web-command-intake.md)와 합의한 [내부 계약](../../specifications/jetson-web-data.md)에 따라 런타임에서 접수 서버를 기동하고 기존 세션에서 대기열 복구와 단일 실행을 검증한다. [REST](../../specifications/restful-api.md), [MQTT](../../specifications/mqtt-protocol.md), [보안](../../guidelines/security.md) 명세를 따른다.

## 검증 및 완료 기준

- [x] 로컬 ARM64 Docker에서 게임 런타임 이미지를 빌드하고 Jetson 테스트 9건, 기존 Simulator 테스트 15건, Web 인증 테스트 5건을 통과했다.
- [x] 가상 Arduino의 상태·센서·흔들기, ACK 성공·실패·유실, 명령 ID 재시작 보존, DB 쓰기 실패 시 WALK_ACK 미전송, 재연결 후 동일 산책 중복 정산 방지를 확인했다. 현재 Arduino 펌웨어의 패킷 코어도 CPython에서 Jetson 런타임과 직접 연결해 확인했다.
- [x] 격리된 SQLite·Mosquitto·Flask에서 가상 BLE 산책을 정산하고 MQTT 이벤트, 발행·읽기 ACL, 익명 접속 거절, 인증된 Web 상태·이력을 확인했다. 테스트 DB의 컨테이너 재생성 후 보존과 테스트·운영 SQL의 별도 적용 및 초기화 재실행 거절을 확인했다.
- [x] 브로커를 사용할 수 없는 로컬 컨테이너에서도 산책 정산, WALK_ACK 및 장치 STATE 동기화가 계속되는 것을 확인했다.
- [ ] 실기 및 현장 브로커에서 단절 후 재접속을 확인하고 초기 ACK 대기 시간을 측정한다.
- [ ] 실제 Jetson에서 JetPack/L4T와 컨테이너 런타임을 식별하고, Arduino BLE 보안 및 재연결, 카메라 입력, GPU 추론과 LLM 함수 호출을 확인한다. 웹 인증·CSRF와 MQTT 발행·구독 권한의 정상 및 거절 사례를 검증한다.
- [ ] 가상·실물 결과를 각각 기록하고 실제 배포 명령과 의존성을 Jetson 실행 문서에 반영한다.

실물 연결과 기기 지원 검증은 Jetson과 Arduino를 연결할 수 있는 환경에서 수행한다. 1차 검증 환경은 로컬 ARM64 컨테이너다.

## 변경 사항 및 남은 검증

- Arduino의 캐릭터 선택 요청을 감지하면 활성 펫을 SQLite에 저장하고 상태를 발행한 뒤 STATE를 전송한다. 관측한 산책 시작·미정산 구간에는 선택을 거절하고, Arduino는 오프라인 산책을 포함한 로컬 정산 대기를 제한한다. Linux ARM64에서 선택 저장, 산책 중 거절, 재연결 후 선택 유지 검증을 포함해 13건을 통과했다. [BLE 메뉴 명세](../../specifications/ble-protocol.md#42-이벤트-코드와-payload)

- [Jetson 실행 절차](../../../jetson/README.md)에 BLE·MQTT 구성과 테스트 방법을 기록했다. SQLite 스키마와 공개 HTTP·MQTT·BLE 패킷 형식은 기존 계약을 사용한다. 런타임은 `ble-command-id`와 `runtime-status.json`을 호스트 로컬 데이터 디렉터리에서 관리한다.
- 과제 시연용 `JETSON_BLE_MODE=demo`를 추가했다. 설정한 Nano 주소로 스캔하고, 차단 여부와 게임용 GATT를 검사한 뒤 Notify 두 개를 구독한다. 격리 BlueZ D-Bus에서 페어링 없는 연결, 차단 거절과 게임 흐름을 확인했다. [정상 모드별 설정](../../../jetson/README.md#arduino-연결과-게임-런타임)
- Arduino 펌웨어에서 실제 GATT, 페어링·암호화, 미등록 접속 거절 및 산책 중·미정산 상태의 메뉴 제한을 검증해야 한다.
- 등록된 실제 장소 매핑과 LLM·웹 채팅 작업자 연동, Jetson GPU 및 USB 카메라 검증은 남아 있다. [팀 AI 연동 현황](../../AI_INTEGRATION_STATUS.md), [Arduino 진행 계획](arduino-device-firmware.md), [Simulator 후속 계획](../requested/simulator-game-engine-integration.md)을 참조한다.

## 보드 없는 환경의 배포 재검토

- Bleak 1.1.1의 스캐너가 어댑터 인자를 최상위 키워드로 받는 것을 이미지에서 확인했다. 기존 호출에서 `hci1` 지정이 기본 어댑터로 돌아갈 수 있어 수정했다. 설치된 Bleak의 스캐너에 가상 BlueZ 매니저를 연결해 지정한 `hci1`으로만 검색하는 것을 검증했다.
- 스캔 시작 대기까지 시간 제한을 적용했다. BlueZ 서비스 부재와 장치 미등록을 구분하고, BlueZ에서 차단한 장치 및 `walk`가 빠진 진단용 서비스는 게임 세션 시작 전에 거절하는 것을 확인했다.
- 수정된 ARM64 런타임·Web·조회 이미지를 빌드했다. Jetson 테스트 12건, Simulator 15건, Web 인증 5건, 런타임 의존성 검사를 통과했다. 필수 BLE 및 MQTT 설정이 비면 런타임 Compose 구성이 기동 전에 오류를 반환했다.
- 실제 런타임 진입점을 비루트로 실행해 D-Bus 소켓 부재와 BlueZ가 없는 격리 D-Bus를 각각 검증했다. 두 경우 모두 연결을 재시도하고 Arduino는 미연결로 표시했다. BLE 명령과 게임 DB 변경이 발생하지 않았으며 SIGTERM으로 정상 종료했다.
- BLE 없이 새 테스트 SQLite와 Web Compose를 기동했다. 최초 계정 설정과 로그인 후 상태·산책 이력을 조회했고, Arduino 미연결과 센서 데이터 없음이 API 응답에 반영됐다.
- Web·SQLite 조회와 가상 검증용 배포는 진행할 수 있다. 실물 BLE 운영 배포는 Arduino 게임용 GATT 펌웨어, 호스트 BlueZ 권한, 링크 암호화·미등록 장치 거절, ACK 지연과 재연결을 확인한 뒤 판정한다.

## Jetson 소프트웨어 연동 검증

- Arduino 게임 코어의 재우기 제한을 확인해 Jetson의 재우기 처리와 수면 시작 기록을 연결했다. 중복 입력에서는 시작 기록과 깨우기 보상을 각각 한 번만 반영한다.
- 별도 D-Bus에서 실제 Bleak 1.1.1 Linux 백엔드와 Arduino의 `Device`를 연결했다. 미등록 장치 거절, 검색, 연결, 두 Notify 특성 구독, 응답 있는 Write, STATE·재우기·깨우기, 산책 정산, ACTION의 실행 ACK 유실, 재연결 후 같은 ACTION의 재실행 방지, 산책 재전송의 중복 정산 방지가 통과했다.
- 이 검증은 실제 제품의 무선·암호화·지연과 Arduino의 보드 부팅·TFT·GPIO를 측정하지 않는다. 실물 펌웨어의 부팅 진입점, GATT peripheral과 연결 보안은 [Arduino 계획](arduino-device-firmware.md)에 남아 있다.

## Nano AI 연결 후속 패치 (실기 검증 전)

- [x] 선택형 FEED→Vision HTTP→LLMRuntime/Guard→기존 BLE ACK 및 DB/MQTT 연동 코드 작성. 환경·흔들기·산책 복귀는 별도 플래그로 추가.
- [x] 가상 Nano/HTTP를 이용한 신규 20건, 기존 pytest 39건, AI bridge 17건, Vision 입력 4건 및 Guard 자체 검증 통과.
- [ ] 실제 Jetson 이미지 빌드 및 GPU 추론, 카메라, BLE 장치/효과 매핑과 지연 검증. 기존 런타임 검증은 현재 제작 환경의 bleak 미설치로 전체 실행 불가.
- [x] [웹 자연어 명령 큐](jetson-ai-web-pending.md) 및 [정기 점검](../completed/jetson-satiety-tick.md) 연동.

실행 및 검증 절차: [Nano AI 실행 가이드](../../NANO_AI_RUNBOOK.md).
