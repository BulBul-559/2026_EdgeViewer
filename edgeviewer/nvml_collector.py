from __future__ import annotations

import os
import pwd
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, field

import pynvml

from edgeviewer.schemas import GpuProcessSummary, GpuStatus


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
            process_stats = self._process_stats(handle)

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
                    running_process_count=process_stats.running_count,
                    compute_process_count=process_stats.compute_count,
                    graphics_process_count=process_stats.graphics_count,
                    processes=process_stats.summaries,
                )
            )
        return gpus

    def _process_stats(self, handle: object) -> "GpuProcessStats":
        processes: dict[int, ProcessReading] = {}
        for process_type, getter_name in (
            ("compute", "nvmlDeviceGetComputeRunningProcesses"),
            ("graphics", "nvmlDeviceGetGraphicsRunningProcesses"),
        ):
            getter = getattr(pynvml, getter_name, None)
            if getter is None:
                continue
            with suppress(Exception):
                for process in getter(handle):
                    pid = int(process.pid)
                    reading = processes.setdefault(
                        pid,
                        ProcessReading(
                            pid=pid,
                            user=_process_user(pid),
                        ),
                    )
                    reading.process_types.add(process_type)
                    reading.memory_used_mb = max(reading.memory_used_mb, _memory_mb(getattr(process, "usedGpuMemory", 0)))

        util_by_pid = self._process_utilization(handle)
        for pid, utilization in util_by_pid.items():
            if pid in processes:
                processes[pid].gpu_utilization_percent = utilization

        return _summarize_processes(processes.values())

    @staticmethod
    def _process_utilization(handle: object) -> dict[int, int]:
        samples: list[object] = []
        with suppress(Exception):
            samples = pynvml.nvmlDeviceGetProcessesUtilizationInfo(handle, 0)
        if not samples:
            with suppress(Exception):
                samples = pynvml.nvmlDeviceGetProcessUtilization(handle, 0)
        return {
            int(sample.pid): max(0, min(100, int(getattr(sample, "smUtil", 0))))
            for sample in samples
            if hasattr(sample, "pid")
        }


@dataclass(slots=True)
class ProcessReading:
    pid: int
    user: str
    memory_used_mb: int = 0
    gpu_utilization_percent: int | None = None
    process_types: set[str] = field(default_factory=set)


@dataclass(slots=True)
class GpuProcessStats:
    running_count: int
    compute_count: int
    graphics_count: int
    summaries: list[GpuProcessSummary]


def _summarize_processes(processes: Iterable[ProcessReading]) -> GpuProcessStats:
    readings = list(processes)
    by_user: dict[str, dict[str, int | None]] = {}
    for process in readings:
        summary = by_user.setdefault(process.user, {"memory_used_mb": 0, "gpu_utilization_percent": None})
        summary["memory_used_mb"] = int(summary["memory_used_mb"] or 0) + process.memory_used_mb
        if process.gpu_utilization_percent is not None:
            current = summary["gpu_utilization_percent"]
            summary["gpu_utilization_percent"] = min(100, int(current or 0) + process.gpu_utilization_percent)

    return GpuProcessStats(
        running_count=len({process.pid for process in readings}),
        compute_count=sum(1 for process in readings if "compute" in process.process_types),
        graphics_count=sum(1 for process in readings if "graphics" in process.process_types),
        summaries=[
            GpuProcessSummary(
                user=user,
                memory_used_mb=int(values["memory_used_mb"] or 0),
                gpu_utilization_percent=(
                    int(values["gpu_utilization_percent"])
                    if values["gpu_utilization_percent"] is not None
                    else None
                ),
            )
            for user, values in sorted(by_user.items())
        ],
    )


def _memory_mb(value: int | None) -> int:
    if value is None or value < 0:
        return 0
    return int(value // 1024 // 1024)


def _process_user(pid: int) -> str:
    with suppress(Exception):
        stat = os.stat(f"/proc/{pid}")
        return pwd.getpwuid(stat.st_uid).pw_name
    return "unknown"
