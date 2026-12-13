"""Install the selected engine on this board only. Keep the original FP16 engine intact."""
import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

from common import read
from models import digest
from vision_compare import compare_run
from yolo import WORK, SOURCE


def install(verified: Path, expected: str, destination: Path) -> None:
    content = verified.read_bytes()
    with NamedTemporaryFile(dir=destination.parent, delete=False) as output:
        tmp = Path(output.name)
        try:
            output.write(content)
            output.flush()
            if digest(tmp) != expected:
                raise ValueError("실험한 모델과 해시가 다릅니다. 설치 중단")
            tmp.replace(destination)
        finally:
            tmp.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    winner = compare_run(args.run)
    if winner == "PT":
        raise SystemExit("선정한 PyTorch 모델은 --engine 경로로 직접 지정하세요.")
    path = WORK / f"yolo26n_{winner.lower()}.engine"
    target = SOURCE / "yolo26n_selected.engine"
    expected = read(args.run / "selection.json")["sha256"]
    install(path, expected, target)
    print(winner, target, expected)
    print("다음 Vision 서비스 시작 시 적용됩니다.")


if __name__ == "__main__":
    main()
