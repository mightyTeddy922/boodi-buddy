# MQTT 브로커 실행

Pi와 Simulator는 인증 및 ACL 설정을 공유하고 각자의 데이터와 비밀번호 파일을 사용한다. 두 계정은 `boodi_jetson`(발행)과 `boodi_web`(구독)이다. 환경마다 서로 다른 비밀번호를 설정한다.

`raspberry-pi/`에서 `.env.example`을 `.env`로 복사하고 `MQTT_BIND_IP`를 Pi의 팀 전용 LAN 주소로 설정한다. 다음 명령은 Linux에서 운영용 저장소를 처음 준비하는 예다. 기존 비밀번호 파일이 있으면 최초 생성 명령을 건너뛴다. `mosquitto_passwd`가 각 비밀번호를 대화형으로 입력받는다.

```bash
mkdir -p secrets/production data/production/mosquitto
docker run --rm -it --user "$(id -u):$(id -g)" \
    --mount type=bind,source="$PWD/secrets/production",target=/setup \
    --entrypoint mosquitto_passwd eclipse-mosquitto:2.0.23 \
    -c /setup/boodibuddy.passwd boodi_jetson
docker run --rm -it --user "$(id -u):$(id -g)" \
    --mount type=bind,source="$PWD/secrets/production",target=/setup \
    --entrypoint mosquitto_passwd eclipse-mosquitto:2.0.23 \
    /setup/boodibuddy.passwd boodi_web
sudo chown 1883:1883 secrets/production/boodibuddy.passwd data/production/mosquitto
sudo chmod 600 secrets/production/boodibuddy.passwd
sudo chmod 700 data/production/mosquitto

docker compose -p boodi-pi-production config --quiet
docker compose -p boodi-pi-production up -d
docker compose -p boodi-pi-production ps
docker compose -p boodi-pi-production logs --tail 100
```

`MQTT_BIND_IP`는 Pi 자신에게 할당된 팀 전용 LAN 주소다. Compose는 이 주소에 호스트 TCP 1883·9001을 열고 각각 같은 번호의 컨테이너 포트로 전달한다. 변수가 비어 있으면 `config` 단계에서 오류가 발생한다. Jetson은 Pi의 LAN IP와 TCP 포트 1883을 사용한다. 브라우저는 `ws://<Pi IP>:9001/mqtt`에 연결한다. 종료하려면 같은 프로젝트 이름으로 `docker compose -p boodi-pi-production down`을 실행한다.

브로커를 정상 종료한 뒤 환경별 데이터 디렉터리의 `mosquitto.db`를 백업한다. 복원은 별도 환경 디렉터리에 파일을 복사하고 UID/GID 1883에 읽기·쓰기 권한을 준 뒤, 해당 환경의 자격 증명으로 기동해 retained 메시지를 확인한다.
