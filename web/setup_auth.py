from getpass import getpass
from pathlib import Path

from auth import write_account


if __name__ == "__main__":
    try:
        username = input("웹 사용자명: ").strip()
        password = getpass("웹 비밀번호: ")
        if not 1 <= len(username) <= 64 or not 8 <= len(password) <= 128:
            raise ValueError("사용자명은 1~64자, 비밀번호는 8~128자로 설정하세요.")
        if password != getpass("웹 비밀번호 확인: "):
            raise ValueError("비밀번호가 일치하지 않습니다.")
        mqtt_url = input("읽기 전용 MQTT WebSocket 주소(선택): ").strip()
        mqtt_password = getpass("boodi_web MQTT 비밀번호: ") if mqtt_url else ""
        write_account(Path("/setup/account.json"), username, password, mqtt_url, mqtt_password)
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(str(error)) from error
