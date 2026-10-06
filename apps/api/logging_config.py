"""
Structured JSON logging and operational metrics for TenderWatch API.
"""
import logging
import json
import time
from typing import Dict, Any

class JSONFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects."""
    def format(self, record: logging.LogRecord) -> str:
        log_obj = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "module": record.module,
            "message": record.getMessage(),
            "process": record.process,
            "thread": record.threadName
        }
        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_obj)

class PipelineMetrics:
    """In-memory operational metrics counters as defined in Section 29."""
    def __init__(self):
        self._counts: Dict[str, int] = {
            "tenders_ingested": 0,
            "imagery_queries": 0,
            "imagery_download_failures": 0,
            "verification_jobs": 0,
            "verification_failures": 0,
            "geocoding_queries": 0,
            "geocoding_failures": 0
        }

    def inc(self, metric_name: str, value: int = 1):
        if metric_name in self._counts:
            self._counts[metric_name] += value
        else:
            self._counts[metric_name] = value

    def get_all(self) -> Dict[str, int]:
        return dict(self._counts)

metrics = PipelineMetrics()

def setup_logging(level=logging.INFO):
    handler = logging.StreamHandler()
    handler.setFormatter(JSONFormatter())
    root = logging.getLogger()
    # avoid duplicate handlers
    root.handlers = [handler]
    root.setLevel(level)
