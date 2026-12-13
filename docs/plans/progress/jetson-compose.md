# Jetson Compose

- 목적과 범위는 Jetson의 Flask·Game Engine·Web 실행 환경과 SQLite 영속 저장소를 Compose로 구성하는 것이다. 근거는 [Jetson](../../components/jetson.md), [Web](../../components/web.md), [Docker](../../guidelines/docker.md), [SQLite](../../guidelines/sqlite.md), [보안](../../guidelines/security.md)이다.
- [x] Flask 배포 확인용 진입점, 의존성 및 Gunicorn 실행 명령을 구성한다.
- [ ] 실제 JetPack/L4T, 컨테이너 런타임 및 GPU·BlueZ·카메라 접근 방식을 확인한다. 추론 서비스의 이미지·모델·배치 계약을 확정한다.
- [x] Compose에서 Flask 실행, 테스트·운영 SQLite 초기화와 재생성 이후 데이터 보존을 검증한다.
- [ ] 실기에서 장치 및 모델 연동을 검증하고 환경 버전과 결과를 기록한다.
- 착수 범위는 일반 ARM64 Python 3.10 컨테이너에서 Flask 배포와 SQLite 초기화를 검증하는 것이다. [Web 배포 계획](../completed/web-compose-deployment.md)과 함께 진행한다. Simulator의 가상 앱 서비스는 어댑터 계약 확정 이후 연결한다.

## 검증 결과

로컬 ARM64 Docker에서 Python 3.10.20 기반 이미지 빌드와 5000 포트의 Flask 응답을 확인했다. 테스트 DB에는 펫 한 건과 산책 두 건, 운영 DB에는 스키마만 적용됐다. 기존 DB에 초기화 명령을 다시 실행하면 오류가 발생하며, 컨테이너 삭제 후 재기동해도 DB 파일의 내용은 동일했다. Jetson 실기·장비 연동과 운영 데이터 백업·복원은 후속 검증이다. [실행 절차](../../../jetson/README.md).

Flask와 인증의 소스 및 Compose는 [Web으로 이전](../completed/web-flask-relocation.md)했다. Jetson Compose는 SQLite 초기화를 담당하며 게임 런타임과 실물 연결은 이 계획에서 계속 관리한다.
