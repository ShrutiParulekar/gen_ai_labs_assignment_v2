"""
Agent Observability Module

Provides structured logging, metrics collection, and request tracing
for the analytics pipeline.
"""

from __future__ import annotations

import json
import logging
import sys
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Generator
from pathlib import Path


class LogLevel(Enum):
    """Log levels for observability."""
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class EventType(Enum):
    """Event types for pipeline stages."""
    PIPELINE_START = "pipeline.start"
    PIPELINE_END = "pipeline.end"
    SQL_GENERATION_START = "sql_generation.start"
    SQL_GENERATION_END = "sql_generation.end"
    SQL_VALIDATION_START = "sql_validation.start"
    SQL_VALIDATION_END = "sql_validation.end"
    SQL_EXECUTION_START = "sql_execution.start"
    SQL_EXECUTION_END = "sql_execution.end"
    ANSWER_GENERATION_START = "answer_generation.start"
    ANSWER_GENERATION_END = "answer_generation.end"
    LLM_CALL_START = "llm.call.start"
    LLM_CALL_END = "llm.call.end"
    ERROR = "error"


@dataclass
class TraceContext:
    """Context for a single request trace."""
    trace_id: str
    request_id: str | None
    question: str
    start_time: float
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def elapsed_ms(self) -> float:
        """Get elapsed time in milliseconds."""
        return (time.perf_counter() - self.start_time) * 1000


@dataclass
class ObservabilityEvent:
    """Structured event for logging and metrics."""
    timestamp: str
    trace_id: str
    event_type: str
    level: str
    message: str
    duration_ms: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    stack_trace: str | None = None
    
    def to_json(self) -> str:
        """Convert event to JSON string."""
        return json.dumps(asdict(self), ensure_ascii=False)


class ObservabilityLogger:
    """
    Structured logger for agent observability.
    
    Features:
    - JSON-formatted structured logging
    - Request tracing with trace IDs
    - Automatic timing and metrics
    - Error tracking with context
    - Integration-ready for observability platforms
    """
    
    def __init__(
        self,
        name: str = "analytics_pipeline",
        level: LogLevel = LogLevel.INFO,
        output_file: Path | None = None,
        human_readable: bool = True,
    ) -> None:
        self.name = name
        self.level = level
        self.output_file = output_file
        self.human_readable = human_readable
        self._current_trace: TraceContext | None = None
        
        # Configure Python logger
        self.logger = logging.getLogger(name)
        self.logger.setLevel(getattr(logging, level.value))
        self.logger.handlers.clear()
        
        # Console handler with JSON formatting
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(self._get_formatter())
        self.logger.addHandler(console_handler)
        
        # Optional file handler
        if output_file:
            file_handler = logging.FileHandler(output_file)
            file_handler.setFormatter(self._get_formatter())
            self.logger.addHandler(file_handler)
    
    def _get_formatter(self) -> logging.Formatter:
        """Get JSON formatter for structured logging."""
        return logging.Formatter('%(message)s')
    
    def _format_human_readable(self, event: ObservabilityEvent) -> str:
        """Format event in human-readable format."""
        time_str = event.timestamp.split("T")[1].replace("Z", "")
        
        # Extract key info from metadata
        meta = event.metadata.get("metadata", {})
        
        # Special formatting for specific events
        if event.event_type == "sql_generation.end":
            sql = meta.get("sql_generated")
            sql_text = meta.get("sql", "")
            tokens = meta.get("llm_stats", {}).get("total_tokens", 0)
            if sql and sql_text:
                duration = f"({event.duration_ms:.0f}ms, " if event.duration_ms is not None else "("
                return f"[{time_str}] 🔍 SQL Generated {duration}{tokens} tokens):\n    {sql_text}"
            else:
                return f"[{time_str}] ⚠️  SQL Generation Failed: {event.error or 'No SQL generated'}"
        
        elif event.event_type == "sql_validation.end":
            is_valid = meta.get("is_valid")
            if is_valid:
                duration = f"({event.duration_ms:.0f}ms)" if event.duration_ms is not None else ""
                return f"[{time_str}] ✅ SQL Validated {duration}".strip()
            else:
                return f"[{time_str}] ❌ SQL Validation Failed: {event.error}"
        
        elif event.event_type == "sql_execution.end":
            rows = meta.get("row_count", 0)
            if event.error:
                return f"[{time_str}] ❌ SQL Execution Failed: {event.error}"
            else:
                duration = f"({event.duration_ms:.0f}ms)" if event.duration_ms is not None else ""
                return f"[{time_str}] 📊 SQL Executed: {rows} rows returned {duration}".strip()
        
        elif event.event_type == "answer_generation.end":
            answer = meta.get("answer", "")
            tokens = meta.get("llm_stats", {}).get("total_tokens", 0)
            if answer:
                duration = f"({event.duration_ms:.0f}ms, " if event.duration_ms is not None else "("
                return f"[{time_str}] 💬 Answer Generated {duration}{tokens} tokens):\n    {answer}"
            else:
                return f"[{time_str}] ⚠️  Answer Generation Failed: {event.error}"
        
        elif event.event_type == "pipeline.start":
            question = self._current_trace.question if self._current_trace else "?"
            return f"\n{'='*80}\n[{time_str}] 🚀 PIPELINE START\n    Question: {question}\n{'='*80}"
        
        elif event.event_type == "pipeline.end":
            status = meta.get("status", "unknown")
            total_ms = meta.get("total_duration_ms", 0)
            llm_stats = meta.get("llm_stats", {})
            status_icon = "✅" if status == "success" else "❌" if status == "error" else "⚠️"
            return f"[{time_str}] {status_icon} PIPELINE END: {status.upper()} (Total: {total_ms:.0f}ms, Tokens: {llm_stats.get('total_tokens', 0)})\n{'='*80}\n"
        
        elif event.event_type == "error":
            return f"[{time_str}] ❌ ERROR: {event.message}\n    {event.error}"
        
        # Default format for other events
        elif event.level in ["WARNING", "ERROR", "CRITICAL"]:
            return f"[{time_str}] ⚠️  {event.message}"
        
        # Skip verbose logging events in human-readable mode
        elif event.event_type in ["llm.call.start", "llm.call.end", "sql_generation.start", 
                                   "sql_validation.start", "sql_execution.start", "answer_generation.start"]:
            return ""  # Suppress these to reduce noise
        
        return f"[{time_str}] {event.message}"
    
    def start_trace(
        self,
        question: str,
        request_id: str | None = None,
        **metadata: Any
    ) -> TraceContext:
        """
        Start a new request trace.
        
        Args:
            question: The user's question
            request_id: Optional request ID from external system
            **metadata: Additional metadata to attach to the trace
            
        Returns:
            TraceContext for this request
        """
        trace_id = str(uuid.uuid4())
        self._current_trace = TraceContext(
            trace_id=trace_id,
            request_id=request_id,
            question=question,
            start_time=time.perf_counter(),
            metadata=metadata,
        )
        
        self.log_event(
            EventType.PIPELINE_START,
            f"Starting pipeline for question: {question[:100]}...",
            LogLevel.INFO,
            metadata={
                "question_length": len(question),
                **metadata,
            }
        )
        
        return self._current_trace
    
    def end_trace(
        self,
        status: str,
        **metadata: Any
    ) -> None:
        """
        End the current trace.
        
        Args:
            status: Final status (success, error, invalid_sql, etc.)
            **metadata: Additional metadata (timings, stats, etc.)
        """
        if not self._current_trace:
            self.log_event(
                EventType.ERROR,
                "end_trace called without active trace",
                LogLevel.WARNING
            )
            return
        
        duration_ms = self._current_trace.elapsed_ms()
        
        self.log_event(
            EventType.PIPELINE_END,
            f"Pipeline completed with status: {status}",
            LogLevel.INFO,
            duration_ms=duration_ms,
            metadata={
                "status": status,
                "total_duration_ms": duration_ms,
                **metadata,
            }
        )
        
        self._current_trace = None
    
    def log_event(
        self,
        event_type: EventType,
        message: str,
        level: LogLevel = LogLevel.INFO,
        duration_ms: float | None = None,
        error: str | None = None,
        stack_trace: str | None = None,
        **metadata: Any
    ) -> None:
        """
        Log a structured event.
        
        Args:
            event_type: Type of event
            message: Human-readable message
            level: Log level
            duration_ms: Optional duration in milliseconds
            error: Optional error message
            stack_trace: Optional stack trace
            **metadata: Additional metadata to include
        """
        trace_id = self._current_trace.trace_id if self._current_trace else "no-trace"
        
        event = ObservabilityEvent(
            timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            trace_id=trace_id,
            event_type=event_type.value,
            level=level.value,
            message=message,
            duration_ms=duration_ms,
            metadata=metadata,
            error=error,
            stack_trace=stack_trace,
        )
        
        # Log to Python logger
        log_method = getattr(self.logger, level.value.lower())
        
        if self.human_readable:
            formatted = self._format_human_readable(event)
            if formatted:  # Only log non-empty messages
                log_method(formatted)
        else:
            log_method(event.to_json())
    
    @contextmanager
    def track_stage(
        self,
        stage_name: str,
        start_event: EventType,
        end_event: EventType,
        **metadata: Any
    ) -> Generator[dict[str, Any], None, None]:
        """
        Context manager to automatically track a pipeline stage.
        
        Usage:
            with logger.track_stage("SQL Generation", EventType.SQL_GENERATION_START, EventType.SQL_GENERATION_END):
                # ... do work ...
                pass
        
        Args:
            stage_name: Name of the stage
            start_event: Event type for stage start
            end_event: Event type for stage end
            **metadata: Additional metadata
            
        Yields:
            Dictionary to store stage results
        """
        start_time = time.perf_counter()
        stage_data: dict[str, Any] = {}
        
        self.log_event(
            start_event,
            f"{stage_name} started",
            LogLevel.INFO,
            **metadata
        )
        
        try:
            yield stage_data
        except Exception as exc:
            duration_ms = (time.perf_counter() - start_time) * 1000
            self.log_event(
                EventType.ERROR,
                f"{stage_name} failed: {str(exc)}",
                LogLevel.ERROR,
                duration_ms=duration_ms,
                error=str(exc),
                **metadata
            )
            raise
        else:
            duration_ms = (time.perf_counter() - start_time) * 1000
            self.log_event(
                end_event,
                f"{stage_name} completed",
                LogLevel.INFO,
                duration_ms=duration_ms,
                metadata=stage_data,
            )
    
    def log_llm_call(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        duration_ms: float,
        **metadata: Any
    ) -> None:
        """
        Log an LLM API call.
        
        Args:
            model: Model name
            prompt_tokens: Number of prompt tokens
            completion_tokens: Number of completion tokens
            duration_ms: Call duration in milliseconds
            **metadata: Additional metadata
        """
        self.log_event(
            EventType.LLM_CALL_END,
            f"LLM call to {model} completed",
            LogLevel.INFO,
            duration_ms=duration_ms,
            metadata={
                "model": model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
                **metadata,
            }
        )
    
    def log_sql_generated(
        self,
        sql: str | None,
        timing_ms: float,
        error: str | None = None,
        **metadata: Any
    ) -> None:
        """Log SQL generation result."""
        self.log_event(
            EventType.SQL_GENERATION_END,
            "SQL generated" if sql else "SQL generation failed",
            LogLevel.INFO if sql else LogLevel.WARNING,
            duration_ms=timing_ms,
            error=error,
            metadata={
                "sql_length": len(sql) if sql else 0,
                "sql_generated": sql is not None,
                "sql": sql,  # Include actual SQL
                **metadata,
            }
        )
    
    def log_sql_validation(
        self,
        is_valid: bool,
        timing_ms: float,
        error: str | None = None,
        **metadata: Any
    ) -> None:
        """Log SQL validation result."""
        self.log_event(
            EventType.SQL_VALIDATION_END,
            "SQL validated successfully" if is_valid else f"SQL validation failed: {error}",
            LogLevel.INFO if is_valid else LogLevel.WARNING,
            duration_ms=timing_ms,
            error=error,
            metadata={
                "is_valid": is_valid,
                **metadata,
            }
        )
    
    def log_sql_execution(
        self,
        row_count: int,
        timing_ms: float,
        error: str | None = None,
        **metadata: Any
    ) -> None:
        """Log SQL execution result."""
        self.log_event(
            EventType.SQL_EXECUTION_END,
            f"SQL executed, returned {row_count} rows" if not error else f"SQL execution failed: {error}",
            LogLevel.INFO if not error else LogLevel.ERROR,
            duration_ms=timing_ms,
            error=error,
            metadata={
                "row_count": row_count,
                **metadata,
            }
        )
    
    def log_answer_generated(
        self,
        answer: str,
        timing_ms: float,
        error: str | None = None,
        **metadata: Any
    ) -> None:
        """Log answer generation result."""
        self.log_event(
            EventType.ANSWER_GENERATION_END,
            "Answer generated" if answer else "Answer generation failed",
            LogLevel.INFO if answer else LogLevel.WARNING,
            duration_ms=timing_ms,
            error=error,
            metadata={
                "answer_length": len(answer) if answer else 0,
                "answer": answer,  # Include actual answer
                **metadata,
            }
        )
    
    def log_error(
        self,
        error: Exception | str,
        context: str,
        **metadata: Any
    ) -> None:
        """
        Log an error with full context.
        
        Args:
            error: Exception or error message
            context: Context where error occurred
            **metadata: Additional context
        """
        import traceback
        
        error_msg = str(error)
        stack_trace = None
        
        if isinstance(error, Exception):
            stack_trace = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        
        self.log_event(
            EventType.ERROR,
            f"Error in {context}: {error_msg}",
            LogLevel.ERROR,
            error=error_msg,
            stack_trace=stack_trace,
            **metadata
        )


# Global logger instance
_global_logger: ObservabilityLogger | None = None


def get_logger(
    name: str = "analytics_pipeline",
    level: LogLevel = LogLevel.INFO,
    output_file: Path | None = None,
    human_readable: bool = True,
) -> ObservabilityLogger:
    """
    Get or create the global observability logger.
    
    Args:
        name: Logger name
        level: Log level
        output_file: Optional file to write logs to
        human_readable: If True, use human-readable format; if False, use JSON
        
    Returns:
        ObservabilityLogger instance
    """
    global _global_logger
    
    if _global_logger is None:
        _global_logger = ObservabilityLogger(name, level, output_file, human_readable)
    
    return _global_logger


def set_log_level(level: LogLevel) -> None:
    """Set the global log level."""
    if _global_logger:
        _global_logger.level = level
        _global_logger.logger.setLevel(getattr(logging, level.value))


def set_format(human_readable: bool) -> None:
    """
    Set the log format.
    
    Args:
        human_readable: True for human-readable format, False for JSON
    """
    if _global_logger:
        _global_logger.human_readable = human_readable
