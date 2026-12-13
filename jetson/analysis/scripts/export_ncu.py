"""Nsight Compute의 배포 엔진 실행에서 식별자를 제외한 커널 표를 만든다."""
import argparse
import csv
import hashlib
import math
from decimal import Decimal
from pathlib import Path

from common import read, table, write
from models import digest

PLAN = "104cf59eaed248e67159935cf19a1c290942b1af28ba1f80eaef095d1e724a88"
DRAM = ("dram__bytes_read.sum", "dram__bytes_write.sum", "dram__bytes.sum")
DURATION = "gpu__time_duration.sum"
CLOCK = "sm__cycles_elapsed.avg.per_second"
L2 = "lts__t_sectors.sum"
NS = {"ns": 1, "us": 1_000, "ms": 1_000_000}
HERTZ = {"hz": 1, "khz": 1_000, "mhz": 1_000_000, "ghz": 1_000_000_000}


def family(symbol: str) -> str:
    """이름에 명시된 연산만 분류한다. 융합 커널을 여러 그룹에 중복 집계하지 않는다."""
    if any(x in symbol for x in ("_fprop_", "_convolution_depthwise", "_gemm_", "h16816gemm")):
        return "conv_gemm"
    if any(x in symbol for x in ("permutationKernel", "genericReformat::", "nchwTonhwc", "nhwcTonchw")):
        return "layout"
    if "generatedNativePointwise" in symbol:
        return "pointwise"
    return "other"


def numeric(text: str) -> float:
    value = float(text.replace(",", ""))
    if not math.isfinite(value) or value < 0:
        raise ValueError("음수 또는 비정상 카운터")
    return value


def parse(path: Path, *, recover: bool = False) -> tuple[list[dict], dict]:
    """원본 열 이름과 단위를 확인한다. 지원되지 않는 바이트 수는 0으로 간주하지 않는다."""
    batch = []
    with path.open(encoding="utf-8-sig") as f:
        data = csv.reader(line for line in f if line.startswith('"'))
        header, units = next(data), next(data)
        scales = dict(zip(header, units, strict=True))
        if len(scales) != len(header) or scales.get(DURATION) not in NS or scales.get(CLOCK, "").lower() not in HERTZ:
            raise ValueError("중복된 헤더 또는 시간·클럭 단위 확인 필요")
        dt, hz = NS[scales[DURATION]], HERTZ[scales[CLOCK].lower()]
        if L2 in scales and scales[L2] != "sector":
            raise ValueError("L2 섹터 단위 확인 필요")
        counters = {key: 0 for key in DRAM}
        missing = 0
        for i, raw in enumerate(data):
            row = dict(zip(header, raw, strict=True))
            if int(row["ID"]) != i:
                raise ValueError("커널 ID 중복 또는 누락")
            for key in counters:
                if row.get(key, "").lower() not in ("", "n/a", "na", "nan", "-"):
                    numeric(row[key])
                    counters[key] += 1
            # 개인 경로·장치명·주소 등은 기록하지 않는다.
            name = row["Kernel Name"]
            fingerprint = "\n".join([name, row["Block Size"], row["Grid Size"]])
            ns = Decimal(row[DURATION].replace(",", "")) * dt
            if recover and ns.is_nan() and row[CLOCK].lower() == "nan":
                missing += 1
                continue
            if missing or not name or not ns.is_finite() or ns <= 0 or ns != int(ns):
                raise ValueError("커널 이름 또는 시간 확인 필요")
            metrics = {}
            if L2 in row:
                sectors = int(row[L2].replace(",", ""))
                if sectors < 0:
                    raise ValueError("유효하지 않은 L2 섹터 수")
                metrics["l2_sectors"] = sectors
            batch.append(dict(
                signature=hashlib.sha256(fingerprint.encode()).hexdigest()[:20],
                family=family(name),
                grid=int(row["launch__grid_size"].replace(",", "")),
                block=int(row["launch__block_size"].replace(",", "")),
                sms=int(row["launch__sm_count"]),
                waves=numeric(row["launch__waves_per_multiprocessor"]),
                ns=int(ns), sm_mhz=round(numeric(row[CLOCK])*hz/1e6, 4),
                passes=int(row["profiler__replayer_passes"]), **metrics,
            ))
    if not batch:
        raise ValueError("계측 행 없음")
    return batch, dict(rows=len(batch), raw_rows=len(batch)+missing, missing_time=missing,
                       dram_columns=[k for k in DRAM if k in header], numeric_rows=counters)


def split(batch: list[dict]) -> tuple[list[dict], list[dict]]:
    """커널 이름과 grid·block 차원으로 완전히 동일한 연속 구간만 반복으로 인정한다."""
    key = ("signature", "family", "grid", "block", "sms", "waves")
    signatures = [{k: row[k] for k in key} for row in batch]
    n = len(signatures)
    for length in range(1, n // 2 + 1):
        if n % length == 0 and signatures == signatures[:length] * (n // length):
            break
    else:
        raise ValueError("완전한 반복 구간이 아니거나 서로 다른 커널 실행 순서")
    kernels = [dict(slot=i, **sig) for i, sig in enumerate(signatures[:length])]
    times = [dict(run=i//length+1, slot=i%length, ns=r["ns"], sm_mhz=r["sm_mhz"], passes=r["passes"],
                  **({"l2_sectors": r["l2_sectors"]} if "l2_sectors" in r else {}))
             for i, r in enumerate(batch)]
    return kernels, times


def recover_prefix(batch: list[dict]) -> list[dict]:
    """시간을 비교하지 않고 서명으로 반복 단위를 확인해, 중단된 마지막 구간 전체를 제외한다."""
    ids = [r["signature"] for r in batch]
    for n in range(1, len(batch)//2+1):
        if ids[n] == ids[0] and all(x == ids[i % n] for i, x in enumerate(ids)):
            return batch[:len(batch)//n*n]
    raise ValueError("완전히 반복된 구간 두 개 이상 필요")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="engine.plan, trtexec.log 및 ncu.log 폴더")
    parser.add_argument("output", type=Path)
    parser.add_argument("--recover-complete", action="store_true", help="LaunchFailed 시 완전한 앞 구간만 사용")
    parser.add_argument("--recheck", type=Path, help="별도 일반 추론의 trtexec --exportTimes JSON")
    args = parser.parse_args()
    if digest(args.source / "engine.plan") != PLAN:
        parser.error("검증한 배포 엔진과 다름")
    ncu = args.source / "ncu.log"
    complete = "PASSED TensorRT.trtexec" in (args.source / "trtexec.log").read_text()
    if not complete and not (args.recover_complete and "==ERROR== LaunchFailed" in ncu.read_text()):
        parser.error("TensorRT 실행 완료 확인 필요")
    batch, info = parse(ncu, recover=not complete)
    if not complete:
        batch = recover_prefix(batch)
        if not batch or set(r["passes"] for r in batch) != {4}:
            parser.error("복원할 구간에 4회 계측이 완료되지 않은 호출이 있습니다.")
    kernels, times = split(batch)
    info.update(rows=len(times), discarded=info["raw_rows"]-len(times),
                profiler_status="complete" if complete else "LaunchFailed",
                plan_sha256=PLAN)
    if complete and (len(times) != 382 or len(kernels) != 191 or "l2_sectors" not in times[0]):
        parser.error("선정 엔진의 191개 호출 2회와 L2 측정값 필요")
    args.output.mkdir(parents=True, exist_ok=True)
    kernel_path = args.output / "kernels.csv"
    if complete:
        table(kernel_path, kernels)
    else:
        # 불완전한 이전 실행은 정상 실행의 모든 커널 순번과 일치할 때만 비교한다.
        with (args.output.parent / "kernels.csv").open(encoding="utf-8-sig") as f:
            reference = list(csv.DictReader(f))
        if reference != [{k: str(v) for k, v in row.items()} for row in kernels]:
            parser.error("정상 실행과 커널 순서 불일치")
    table(args.output / "launches.csv", times)
    write(args.output / "coverage.json", info)
    if args.recheck:
        table(args.output / "recheck.csv", [dict(compute_ms=numeric(str(r["computeMs"])))
                                            for r in read(args.recheck)])


if __name__ == "__main__":
    main()
