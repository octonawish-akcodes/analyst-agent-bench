"""OpenTelemetry setup. With OTEL_EXPORTER_OTLP_ENDPOINT set (SigNoz, Jaeger,
Honeycomb, Grafana...), spans go there over OTLP/HTTP. Otherwise they are
written as JSON lines next to the run, so nothing is lost without a backend."""
from __future__ import annotations

import json
import os
from pathlib import Path

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter, SpanExportResult


class JsonlExporter(SpanExporter):
    def __init__(self, path: Path):
        self.path = Path(path)

    def export(self, spans):
        with self.path.open("a") as f:
            for s in spans:
                f.write(json.dumps({
                    "trace_id": f"{s.context.trace_id:032x}", "span_id": f"{s.context.span_id:016x}",
                    "parent_id": f"{s.parent.span_id:016x}" if s.parent else None, "name": s.name,
                    "start_ns": s.start_time, "end_ns": s.end_time, "status": s.status.status_code.name,
                    "attributes": dict(s.attributes or {}),
                }, default=str) + "\n")
        return SpanExportResult.SUCCESS


_configured = False


def setup(spans_file: Path | None = None) -> str:
    global _configured
    if _configured:
        return "already configured"
    provider = TracerProvider(resource=Resource.create({"service.name": "analyst-agent-bench"}))
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        where = "OTLP " + os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"]
    elif spans_file:
        provider.add_span_processor(SimpleSpanProcessor(JsonlExporter(spans_file)))
        where = str(spans_file)
    else:
        where = "off"
    trace.set_tracer_provider(provider)
    _configured = True
    return where


def shutdown() -> None:
    p = trace.get_tracer_provider()
    if hasattr(p, "shutdown"):
        p.shutdown()
