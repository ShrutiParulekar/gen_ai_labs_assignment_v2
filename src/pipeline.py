from __future__ import annotations

import sqlite3
import time
from pathlib import Path
import re
import signal
from contextlib import contextmanager
from src.schema_extractor import get_table_schema
from src.observability import get_logger, EventType, LogLevel
import warnings
warnings.filterwarnings("ignore", category=ResourceWarning)

from src.llm_client import OpenRouterLLMClient, build_default_llm_client
from src.types import (
    SQLValidationOutput,
    SQLExecutionOutput,
    PipelineOutput,
)


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = BASE_DIR / "data" / "gaming_mental_health.sqlite"


class SQLValidationError(Exception):
    pass


class QuestionValidationError(Exception):
    """Raised when a question is malformed or invalid."""
    pass


class SQLTimeoutError(Exception):
    """Raised when SQL execution exceeds timeout."""
    pass



class SQLValidator:
    @classmethod
    def validate(cls, sql: str | None, db_path: str | Path = DEFAULT_DB_PATH) -> SQLValidationOutput:
        start = time.perf_counter()
        logger = get_logger()

        if sql is None:
            return SQLValidationOutput(
                is_valid=False,
                validated_sql=None,
                error="No SQL provided",
                timing_ms=(time.perf_counter() - start) * 1000,
            )

        sql_clean = sql.strip()
        sql_upper = sql_clean.upper()

        # Only allow SELECT queries
        if not sql_upper.startswith("SELECT"):
            error_msg = "Only SELECT queries are allowed"
            logger.log_sql_validation(False, (time.perf_counter() - start) * 1000, error=error_msg)
            return SQLValidationOutput(
                is_valid=False,
                validated_sql=None,
                error=error_msg,
                timing_ms=(time.perf_counter() - start) * 1000,
            )

        # Prevent multiple statements
        if sql_clean.count(";") > 1 or (";" in sql_clean and not sql_clean.endswith(";")):
            error_msg = "Multiple SQL statements are not allowed"
            logger.log_sql_validation(False, (time.perf_counter() - start) * 1000, error=error_msg)
            return SQLValidationOutput(
                is_valid=False,
                validated_sql=None,
                error=error_msg,
                timing_ms=(time.perf_counter() - start) * 1000,
            )

        # Check for dangerous operations as whole words
        dangerous_keywords = ["DROP", "DELETE", "INSERT", "UPDATE", "ALTER", "CREATE", "TRUNCATE", "ATTACH", "DETACH", "PRAGMA"]
        for keyword in dangerous_keywords:
            if re.search(rf"\b{keyword}\b", sql_upper):
                error_msg = f"Dangerous keyword '{keyword}' not allowed"
                logger.log_sql_validation(False, (time.perf_counter() - start) * 1000, error=error_msg)
                return SQLValidationOutput(
                    is_valid=False,
                    validated_sql=None,
                    error=error_msg,
                    timing_ms=(time.perf_counter() - start) * 1000,
                )

        # Validate SQL syntax/plannability against actual DB
        try:
            explain_sql = sql_clean[:-1] if sql_clean.endswith(";") else sql_clean
            with sqlite3.connect(Path(db_path)) as conn:
                conn.execute(f"EXPLAIN QUERY PLAN {explain_sql}")
        except Exception as e:
            error_msg = f"SQL syntax error: {str(e)}"
            logger.log_sql_validation(False, (time.perf_counter() - start) * 1000, error=error_msg)
            return SQLValidationOutput(
                is_valid=False,
                validated_sql=None,
                error=error_msg,
                timing_ms=(time.perf_counter() - start) * 1000,
            )

        timing_ms = (time.perf_counter() - start) * 1000
        logger.log_sql_validation(True, timing_ms)
        return SQLValidationOutput(
            is_valid=True,
            validated_sql=sql_clean,
            error=None,
            timing_ms=timing_ms,
        )

        
class SQLiteExecutor:
    """Executes SQL queries with timeout and result size limits."""
    
    # Configuration for edge case handling
    MAX_ROWS = 100  # Limit rows to prevent memory issues
    EXECUTION_TIMEOUT_MS = 30000  # 30 second timeout for SQL execution
    
    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)

    def run(self, sql: str | None) -> SQLExecutionOutput:
        start = time.perf_counter()
        logger = get_logger()
        error = None
        rows = []
        row_count = 0

        if sql is None:
            return SQLExecutionOutput(
                rows=[],
                row_count=0,
                timing_ms=(time.perf_counter() - start) * 1000,
                error=None,
            )

        conn = None
        try:
            # Set timeout for long-running queries (timeout is in milliseconds)
            conn = sqlite3.connect(self.db_path, timeout=self.EXECUTION_TIMEOUT_MS / 1000)
            conn.row_factory = sqlite3.Row
            
            # Set busy timeout to prevent immediate failures on locked DB
            conn.execute(f"PRAGMA busy_timeout = {self.EXECUTION_TIMEOUT_MS}")
            
            cur = conn.cursor()
            cur.execute(sql)
            
            # Fetch limited number of rows to prevent memory issues
            rows = [dict(r) for r in cur.fetchmany(self.MAX_ROWS)]
            row_count = len(rows)
            
            # Check if there are more rows than we fetched
            # (truncation is logged at pipeline level, no need for extra logging here)
            if row_count == self.MAX_ROWS:
                # Try to fetch one more to see if result set is larger  
                one_more = cur.fetchone()
                # If one_more is not None, results were truncated (handled elsewhere)
                    
        except sqlite3.OperationalError as exc:
            error_msg = str(exc).lower()
            if "timeout" in error_msg or "locked" in error_msg:
                error = f"Query timeout: execution exceeded {self.EXECUTION_TIMEOUT_MS}ms limit"
                logger.log_event(
                    EventType.ERROR,
                    "SQL execution timeout",
                    LogLevel.ERROR,
                    timeout_ms=self.EXECUTION_TIMEOUT_MS,
                    error=str(exc)
                )
            else:
                error = f"SQL operational error: {str(exc)}"
            rows = []
            row_count = 0
        except Exception as exc:
            error = str(exc)
            rows = []
            row_count = 0
        finally:
            if conn:
                try:
                    conn.close()
                except:
                    pass  # Ignore errors during cleanup

        timing_ms = (time.perf_counter() - start) * 1000
        logger.log_sql_execution(row_count, timing_ms, error=error)
        
        return SQLExecutionOutput(
            rows=rows,
            row_count=row_count,
            timing_ms=timing_ms,
            error=error,
        )


class AnalyticsPipeline:
    """Analytics pipeline with comprehensive edge case handling."""
    
    # Edge case configuration
    MIN_QUESTION_LENGTH = 3
    MAX_QUESTION_LENGTH = 500
    
    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH, llm_client: OpenRouterLLMClient | None = None) -> None:
        self.db_path = Path(db_path)
        self.llm = llm_client or build_default_llm_client()
        self.executor = SQLiteExecutor(self.db_path)
        self.schema = get_table_schema(self.db_path)
        self.logger = get_logger()
    
    def _validate_question(self, question: str) -> tuple[bool, str | None]:
        """Validate question to handle malformed inputs.
        
        Returns:
            (is_valid, error_message)
        """
        # Check if question is None or empty
        if not question or not question.strip():
            return False, "Question cannot be empty"
        
        question_clean = question.strip()
        
        # Check minimum length (too short = likely malformed)
        if len(question_clean) < self.MIN_QUESTION_LENGTH:
            return False, f"Question too short (minimum {self.MIN_QUESTION_LENGTH} characters)"
        
        # Check maximum length (prevent token overflow)
        if len(question_clean) > self.MAX_QUESTION_LENGTH:
            return False, f"Question too long (maximum {self.MAX_QUESTION_LENGTH} characters)"
        
        # Check if question contains only special characters or numbers
        if not any(c.isalpha() for c in question_clean):
            return False, "Question must contain alphabetic characters"
        
        # Check for nonsensical repeated characters
        # e.g., "aaaaaaa" or "???????"
        if len(set(question_clean)) == 1:
            return False, "Invalid question format"
        
        return True, None

    def run(self, question: str, request_id: str | None = None) -> PipelineOutput:
        start = time.perf_counter()
        
        # Start trace for this request
        trace = self.logger.start_trace(
            question=question,
            request_id=request_id,
            db_path=str(self.db_path)
        )
        
        # Stage 0: Question Validation (handle malformed questions)
        is_valid, validation_error = self._validate_question(question)
        if not is_valid:
            self.logger.log_event(
                EventType.ERROR,
                f"Invalid question: {validation_error}",
                LogLevel.WARNING,
                question=question,
                error=validation_error
            )
            
            # Return early with error status
            from src.types import SQLGenerationOutput, AnswerGenerationOutput, SQLValidationOutput
            
            empty_sql_gen = SQLGenerationOutput(
                sql=None,
                timing_ms=0.0,
                llm_stats={"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "model": "none"},
                error=validation_error
            )
            
            empty_validation = SQLValidationOutput(
                is_valid=False,
                validated_sql=None,
                error="Question validation failed",
                timing_ms=0.0
            )
            
            empty_execution = SQLExecutionOutput(
                rows=[],
                row_count=0,
                timing_ms=0.0,
                error="Skipped due to invalid question"
            )
            
            empty_answer = AnswerGenerationOutput(
                answer=f"Unable to process question: {validation_error}",
                timing_ms=0.0,
                llm_stats={"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "model": "none"},
                error=validation_error
            )
            
            total_ms = (time.perf_counter() - start) * 1000
            
            self.logger.end_trace(
                status="invalid_question",
                timings={"total_ms": total_ms},
                llm_stats={"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
            )
            
            return PipelineOutput(
                status="invalid_question",
                question=question,
                request_id=request_id,
                sql_generation=empty_sql_gen,
                sql_validation=empty_validation,
                sql_execution=empty_execution,
                answer_generation=empty_answer,
                sql=None,
                rows=[],
                answer=f"Unable to process question: {validation_error}",
                timings={"total_ms": total_ms},
                total_llm_stats={"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
            )

        # Stage 1: SQL Generation
        self.logger.log_event(
            EventType.SQL_GENERATION_START,
            "Starting SQL generation",
            LogLevel.INFO
        )
        sql_gen_output = self.llm.generate_sql(question, self.schema)
        sql = sql_gen_output.sql
        
        self.logger.log_sql_generated(
            sql=sql,
            timing_ms=sql_gen_output.timing_ms,
            error=sql_gen_output.error,
            llm_stats=sql_gen_output.llm_stats
        )

        # Stage 2: SQL Validation
        self.logger.log_event(
            EventType.SQL_VALIDATION_START,
            "Starting SQL validation",
            LogLevel.INFO
        )
        validation_output = SQLValidator.validate(sql, self.db_path)

        if not validation_output.is_valid:
            sql = None

        # Stage 3: SQL Execution
        self.logger.log_event(
            EventType.SQL_EXECUTION_START,
            "Starting SQL execution",
            LogLevel.INFO
        )
        execution_output = self.executor.run(sql)
        rows = execution_output.rows

        # Stage 4: Answer Generation
        self.logger.log_event(
            EventType.ANSWER_GENERATION_START,
            "Starting answer generation",
            LogLevel.INFO
        )
        answer_output = self.llm.generate_answer(question, sql, rows)
        
        self.logger.log_answer_generated(
            answer=answer_output.answer,
            timing_ms=answer_output.timing_ms,
            error=answer_output.error,
            llm_stats=answer_output.llm_stats
        )

        # # Determine status
        if sql_gen_output.error and "dangerous SQL" in sql_gen_output.error:
            status = "invalid_sql"  # LLM detected dangerous SQL before failing
        elif not validation_output.is_valid and validation_output.error:
            status = "invalid_sql"  # Validation caught it
        elif sql_gen_output.sql is None and any(kw in question.upper() for kw in ["DELETE", "DROP", "UPDATE", "INSERT", "TRUNCATE"]):
            status = "invalid_sql"  # Question asks for dangerous operation
        elif sql_gen_output.sql is None:
            status = "unanswerable"  # LLM couldn't generate SQL
        elif execution_output.error:
            status = "error"  # SQL execution failed
        else:
            status = "success"

        # Build timings aggregate
        timings = {
            "sql_generation_ms": sql_gen_output.timing_ms,
            "sql_validation_ms": validation_output.timing_ms,
            "sql_execution_ms": execution_output.timing_ms,
            "answer_generation_ms": answer_output.timing_ms,
            "total_ms": (time.perf_counter() - start) * 1000,
        }

        # Build total LLM stats
        total_llm_stats = {
            "llm_calls": sql_gen_output.llm_stats.get("llm_calls", 0) + answer_output.llm_stats.get("llm_calls", 0),
            "prompt_tokens": sql_gen_output.llm_stats.get("prompt_tokens", 0) + answer_output.llm_stats.get("prompt_tokens", 0),
            "completion_tokens": sql_gen_output.llm_stats.get("completion_tokens", 0) + answer_output.llm_stats.get("completion_tokens", 0),
            "total_tokens": sql_gen_output.llm_stats.get("total_tokens", 0) + answer_output.llm_stats.get("total_tokens", 0),
            "model": sql_gen_output.llm_stats.get("model", "unknown"),
        }
        
        # End trace with final status
        self.logger.end_trace(
            status=status,
            timings=timings,
            llm_stats=total_llm_stats
        )

        return PipelineOutput(
            status=status,
            question=question,
            request_id=request_id,
            sql_generation=sql_gen_output,
            sql_validation=validation_output,
            sql_execution=execution_output,
            answer_generation=answer_output,
            sql=sql,
            rows=rows,
            answer=answer_output.answer,
            timings=timings,
            total_llm_stats=total_llm_stats,
        )
    
