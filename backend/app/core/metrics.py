"""Lightweight in-process Prometheus-compatible operational metrics registry."""

import threading
from collections import defaultdict


class MetricsRegistry:
    """Thread-safe counters and latency totals exported in Prometheus text format."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.http_requests_total: dict[tuple[str, str, int], int] = defaultdict(int)
        self.http_errors_total: int = 0
        self.http_latency_ms_sum: float = 0.0
        self.http_latency_ms_count: int = 0
        self.llm_errors_total: int = 0

    def record_http(self, *, method: str, path: str, status_code: int, duration_ms: float) -> None:
        # Collapse UUIDs/numeric path segments to avoid unbounded label cardinality
        parts = []
        for seg in path.split("/"):
            if len(seg) >= 32 and "-" in seg:
                parts.append(":id")
            elif seg.isdigit():
                parts.append(":num")
            else:
                parts.append(seg)
        norm_path = "/".join(parts) or "/"
        with self._lock:
            self.http_requests_total[(method.upper(), norm_path, status_code)] += 1
            if status_code >= 500:
                self.http_errors_total += 1
            self.http_latency_ms_sum += duration_ms
            self.http_latency_ms_count += 1

    def render_prometheus(self, *, db_ok: bool, redis_ok: bool) -> str:
        lines = [
            "# HELP careeros_http_requests_total Total HTTP requests handled.",
            "# TYPE careeros_http_requests_total counter",
        ]
        with self._lock:
            for (method, path, code), count in sorted(self.http_requests_total.items()):
                lines.append(
                    f'careeros_http_requests_total{{method="{method}",path="{path}",status="{code}"}} {count}'
                )
            lines.extend([
                "# HELP careeros_http_errors_total Total HTTP 5xx responses.",
                "# TYPE careeros_http_errors_total counter",
                f"careeros_http_errors_total {self.http_errors_total}",
                "# HELP careeros_http_request_duration_ms_sum Cumulative HTTP request duration in ms.",
                "# TYPE careeros_http_request_duration_ms_sum counter",
                f"careeros_http_request_duration_ms_sum {self.http_latency_ms_sum:.2f}",
                "# HELP careeros_http_request_duration_ms_count Total timed HTTP requests.",
                "# TYPE careeros_http_request_duration_ms_count counter",
                f"careeros_http_request_duration_ms_count {self.http_latency_ms_count}",
                "# HELP careeros_dependency_up Dependency connectivity (1=up, 0=down).",
                "# TYPE careeros_dependency_up gauge",
                f'careeros_dependency_up{{dependency="postgresql"}} {1 if db_ok else 0}',
                f'careeros_dependency_up{{dependency="redis"}} {1 if redis_ok else 0}',
            ])
        return "\n".join(lines) + "\n"


metrics_registry = MetricsRegistry()

