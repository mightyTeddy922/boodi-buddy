"""한 번의 엔진 실행에서 반복되는 GPU 커널의 시간과 실행 구성을 비교한다."""
from collections import Counter
from math import isfinite
from statistics import mean, median

from common import stats


def summarize(kernels: list[dict], samples: list[dict], coverage: dict) -> dict:
    """첫 구간을 포함한 전체를 보존하고, 첫 구간을 제외한 값도 따로 남긴다."""
    n = len(kernels)
    if not n or coverage["rows"] != len(samples) or len(samples) % n or len(samples) < 2*n:
        raise ValueError("불완전한 커널 계측 자료")
    if coverage.get("raw_rows", len(samples)) != len(samples) + coverage.get("discarded", 0):
        raise ValueError("원본·제외·집계 건수 불일치")
    if any(int(k["slot"]) != i or min(int(k[j]) for j in ("grid", "block", "sms")) <= 0
           for i, k in enumerate(kernels)):
        raise ValueError("커널 순번 또는 grid, block, SM 개수 확인 필요")
    if any(not isfinite(float(k["waves"])) or float(k["waves"]) < 0 for k in kernels):
        raise ValueError("유효하지 않은 waves 값")
    if len({k["sms"] for k in kernels}) != 1:
        raise ValueError("서로 다른 SM 구성")
    for index, s in enumerate(samples):
        if (int(s["run"]), int(s["slot"])) != (index//n+1, index % n):
            raise ValueError("실행 순번 중복 또는 누락")
        if int(s["ns"]) <= 0 or int(s["passes"]) <= 0 or not 0 < float(s["sm_mhz"]) < 1e5:
            raise ValueError("비정상 시간 또는 클럭")
    times = [int(s["ns"]) for s in samples]
    runs_ns = [sum(times[i:i+n]) for i in range(0, len(samples), n)]
    slot_ns = [sum(times[i::n]) for i in range(n)]
    total = sum(runs_ns)

    l2 = None
    if any("l2_sectors" in s for s in samples):
        # NVIDIA의 L2 지표는 요청한 32바이트 섹터 수다. 캐시 적중도 포함한다.
        l2 = [int(s["l2_sectors"]) for s in samples]
        if min(l2) < 0 or sum(l2) <= 0:
            raise ValueError("L2 요청량 확인 필요")

    def subset(slots):
        ids = list(slots)
        duration = sum(slot_ns[i] for i in ids)
        values = dict(count=len(ids), mean_ms=round(duration/len(runs_ns)/1e6, 4),
                      share_pct=round(duration*100/total, 3))
        if l2 is not None:
            sectors = sum(sum(l2[i::n]) for i in ids)
            values.update(l2_mib=round(sectors*32/len(runs_ns)/2**20, 4),
                          l2_pct=round(sectors*100/sum(l2), 3))
        return values

    families = {label: subset(i for i, k in enumerate(kernels) if k["family"] == label)
                for label in sorted({k["family"] for k in kernels})}
    sm_count = int(kernels[0]["sms"])
    blocks = subset(i for i, k in enumerate(kernels) if int(k["grid"]) < sm_count)
    low_waves = subset(i for i, k in enumerate(kernels) if float(k["waves"]) < 1)
    summary = dict(
        launches=len(samples), sequences=len(runs_ns), kernels_per_sequence=n,
        sm_count=sm_count, replay_passes=dict(sorted(Counter(str(s["passes"]) for s in samples).items())),
        sm_mhz=stats(float(s["sm_mhz"]) for s in samples),
        sequence_ms=[round(t/1e6, 5) for t in runs_ns],
        mean_ms=round(mean(runs_ns)/1e6, 5), median_ms=round(median(runs_ns)/1e6, 5),
        after_first_ms=round(mean(runs_ns[1:])/1e6, 5),
        families=families, fewer_blocks_than_sms=blocks, waves_below_one=low_waves,
        top_ten=subset(sorted(range(n), key=lambda i: -slot_ns[i])[:10]),
        dram_numeric_rows=coverage["numeric_rows"],
    )
    if l2 is not None:
        sectors = [sum(l2[i:i+n]) for i in range(0, len(l2), n)]
        summary["l2"] = dict(sector_bytes=32, sequence_sectors=sectors,
                             sequence_mib=[round(s*32/2**20, 5) for s in sectors],
                             mean_mib=round(mean(sectors)*32/2**20, 5))
    return summary
