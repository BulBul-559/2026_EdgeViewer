from __future__ import annotations

from contextlib import suppress

import pynvml

from edgeviewer.schemas import GpuStatus


def _decode(value: str | bytes) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


class NvmlCollector:
    def __init__(self) -> None:
        self._initialized = False

    def init(self) -> None:
        if not self._initialized:
            pynvml.nvmlInit()
            self._initialized = True

    def shutdown(self) -> None:
        if self._initialized:
            with suppress(Exception):
                pynvml.nvmlShutdown()
            self._initialized = False

    def collect(self) -> list[GpuStatus]:
        self.init()
        count = pynvml.nvmlDeviceGetCount()
        gpus: list[GpuStatus] = []
        for index in range(count):
            handle = pynvml.nvmlDeviceGetHandleByIndex(index)
            memory = pynvml.nvmlDeviceGetMemoryInfo(handle)
            utilization_gpu_percent: int | None = None
            temperature_c: int | None = None
            power_w: float | None = None

            with suppress(Exception):
                utilization_gpu_percent = int(pynvml.nvmlDeviceGetUtilizationRates(handle).gpu)
            with suppress(Exception):
                temperature_c = int(pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU))
            with suppress(Exception):
                power_w = round(float(pynvml.nvmlDeviceGetPowerUsage(handle)) / 1000.0, 2)

            gpus.append(
                GpuStatus(
                    index=index,
                    uuid=_decode(pynvml.nvmlDeviceGetUUID(handle)),
                    name=_decode(pynvml.nvmlDeviceGetName(handle)),
                    utilization_gpu_percent=utilization_gpu_percent,
                    memory_used_mb=int(memory.used // 1024 // 1024),
                    memory_total_mb=int(memory.total // 1024 // 1024),
                    temperature_c=temperature_c,
                    power_w=power_w,
                    running_process_count=self._running_process_count(handle),
                )
            )
        return gpus

    @staticmethod
    def _running_process_count(handle: object) -> int:
        pids: set[int] = set()
        for getter_name in ("nvmlDeviceGetComputeRunningProcesses", "nvmlDeviceGetGraphicsRunningProcesses"):
            getter = getattr(pynvml, getter_name, None)
            if getter is None:
                continue
            with suppress(Exception):
                for process in getter(handle):
                    pids.add(int(process.pid))
        return len(pids)
