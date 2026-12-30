"""Sample only the designated test GPU. Commands on stdin are begin or end."""

import json
import select
import sys
import time

import pynvml as nv


def stamp():
    return time.time_ns() // 1000


def main():
    nv.nvmlInit()
    h = nv.nvmlDeviceGetHandleByIndex(int(sys.argv[1]))

    def owners():
        return {p.pid for p in nv.nvmlDeviceGetComputeRunningProcesses(h)}

    baseline = owners()
    if len(baseline) != 1:
        raise RuntimeError("Need exactly one compute process")
    print(json.dumps(dict(ready=True)), flush=True)
    while True:
        line = sys.stdin.readline()
        if not line:
            return
        if line.strip() != "begin":
            raise ValueError("Expected begin")
        if owners() != baseline:
            raise RuntimeError("GPU tenancy changed")
        start = stamp()
        initial = nv.nvmlDeviceGetTotalEnergyConsumption(h)
        print(json.dumps(dict(started=True)), flush=True)
        samples = []
        cursor = start
        while True:
            ready, _, _ = select.select([sys.stdin], [], [], 1)
            if ready:
                end = stamp()
                energy = nv.nvmlDeviceGetTotalEnergyConsumption(h) - initial
                if sys.stdin.readline().strip() != "end":
                    return
                # Include the utilization interval straddling the trailing boundary.
                time.sleep(0.27)
            if owners() != baseline:
                raise RuntimeError("GPU tenancy changed")
            _, readings = nv.nvmlDeviceGetSamples(
                h, nv.NVML_GPU_UTILIZATION_SAMPLES, cursor
            )
            for s in readings:
                if s.timeStamp <= cursor:
                    continue
                cursor = s.timeStamp
                samples.append((cursor - start, s.sampleValue.uiVal))
            if ready:
                print(
                    json.dumps(
                        dict(duration_us=end - start, energy_mj=energy, samples=samples)
                    ),
                    flush=True,
                )
                break


if __name__ == "__main__":
    try:
        main()
    finally:
        nv.nvmlShutdown()
