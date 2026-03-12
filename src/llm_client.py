from __future__ import annotations

import json
import os
import time
from typing import Any

from src.types import SQLGenerationOutput, AnswerGenerationOutput
from src.observability import get_logger, EventType, LogLevel

DEFAULT_MODEL = "google/gemini-2.5-flash"


class OpenRouterLLMClient:
    """LLM client using the OpenRouter SDK for chat completions."""

    provider_name = "openrouter"

    def __init__(self, api_key: str, model: str | None = None) -> None:
        try:
            from openrouter import OpenRouter
        except ModuleNotFoundError as exc:
            raise RuntimeError("Missing dependency: install 'openrouter'.") from exc
        # Check env vars: OPENROUTER_MODEL > DEFAULT_MODEL > fall back to constant
        self.model = model or os.getenv("OPENROUTER_MODEL") or os.getenv("DEFAULT_MODEL") or DEFAULT_MODEL
        self._client = OpenRouter(api_key=api_key)
        self._stats = {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        self.logger = get_logger()

    def _chat(self, messages: list[dict[str, str]], temperature: float, max_tokens: int) -> str:
        import time as time_module
        
        max_retries = 2  # Reduced from 3 to improve latency
        call_start = time_module.perf_counter()
        
        self.logger.log_event(
            EventType.LLM_CALL_START,
            f"Starting LLM call to {self.model}",
            LogLevel.DEBUG,
            model=self.model,
            temperature=temperature,
            max_tokens=max_tokens
        )
        
        for attempt in range(max_retries):
            try:
                res = self._client.chat.send(
                    messages=messages,
                    model=self.model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    stream=False,
                )

                self._stats["llm_calls"] += 1

                usage = getattr(res, "usage", None)
                if usage:
                    self._stats["prompt_tokens"] += int(getattr(usage, "prompt_tokens", 0))
                    self._stats["completion_tokens"] += int(getattr(usage, "completion_tokens", 0))
                    self._stats["total_tokens"] += int(getattr(usage, "total_tokens", 0))

                choices = getattr(res, "choices", None) or []
                if not choices:
                    if attempt < max_retries - 1:
                        time_module.sleep(0.5)
                        continue
                    raise RuntimeError("OpenRouter response contained no choices.")
                
                # Extract message content
                message = getattr(choices[0], "message", None)
                if message is None:
                    if attempt < max_retries - 1:
                        time_module.sleep(0.5)
                        continue
                    raise RuntimeError("OpenRouter response choice has no message.")
                
                content = getattr(message, "content", None)
                
                # Handle reasoning models (like o1-preview, etc.) that put output in "reasoning" field
                if content is None:
                    reasoning = getattr(message, "reasoning", None)
                    if reasoning:
                        content = reasoning
                    else:
                        # Debug: Log the actual response structure
                        self.logger.log_event(
                            EventType.LLM_CALL_END,
                            f"DEBUG: None content and no reasoning. Response has {len(choices)} choice(s)",
                            LogLevel.ERROR
                        )
                        if attempt < max_retries - 1:
                            time_module.sleep(1)
                            continue
                        raise RuntimeError("OpenRouter returned None content - API may be unavailable or model error")
                
                # Handle non-string content types
                if not isinstance(content, str):
                    # Try to convert to string if it's a list or other type
                    if isinstance(content, list) and content:
                        if isinstance(content[0], dict) and "text" in content[0]:
                            content = content[0]["text"]
                        elif isinstance(content[0], str):
                            content = content[0]
                        else:
                            content = str(content[0])
                    elif content is not None:
                        content = str(content)
                    
                    # Check again after conversion
                    if not isinstance(content, str) or not content.strip():
                        if attempt < max_retries - 1:
                            time_module.sleep(0.5)
                            continue
                        raise RuntimeError(f"OpenRouter response content is not text. Type: {type(content)}")
                
                # Log successful LLM call
                call_duration = (time_module.perf_counter() - call_start) * 1000
                self.logger.log_llm_call(
                    model=self.model,
                    prompt_tokens=self._stats.get("prompt_tokens", 0),
                    completion_tokens=self._stats.get("completion_tokens", 0),
                    duration_ms=call_duration,
                    attempt=attempt + 1,
                    max_retries=max_retries
                )
                
                return content.strip()
                
            except Exception as e:
                error_msg = str(e)
                
                self.logger.log_event(
                    EventType.ERROR,
                    f"LLM call attempt {attempt + 1}/{max_retries} failed: {error_msg}",
                    LogLevel.WARNING if attempt < max_retries - 1 else LogLevel.ERROR,
                    error=error_msg,
                    attempt=attempt + 1,
                    max_retries=max_retries
                )
                
                if attempt < max_retries - 1:
                    time_module.sleep(1)
                    continue
                    
                raise RuntimeError(f"OpenRouter API call failed after {max_retries} attempts: {error_msg}") from e
            
    @staticmethod
    def _extract_sql(text: str) -> str | None:
        import re
        
        maybe_json = text.strip()
        if maybe_json.startswith("{") and maybe_json.endswith("}"):
            try:
                parsed = json.loads(maybe_json)
                sql = parsed.get("sql")
                if isinstance(sql, str) and sql.strip():
                    return sql.strip()
                return None
            except json.JSONDecodeError:
                pass
        
        # Check for markdown code blocks first
        code_block_match = re.search(r'```(?:sql)?\s*(SELECT.*?)```', text, re.IGNORECASE | re.DOTALL)
        if code_block_match:
            sql_text = code_block_match.group(1).strip()
            # Clean up the extracted SQL
            sql_text = sql_text.rstrip('.')
            if ';' in sql_text:
                sql_text = sql_text[:sql_text.index(';') + 1]
            return sql_text
        
        lower = text.lower()
        idx = lower.find("select ")
        if idx >= 0:
            # Extract from SELECT onwards
            sql_text = text[idx:].strip()
            
            # For reasoning models: stop at natural language markers
            # Common patterns: ". But", ". Wait", ". Note", ". The", ". Since", ". If"
            stop_patterns = [
                r'```',  # markdown code fence
                r'\.\s+(But|Wait|Note|The|Since|If|However|So|I|Actually|Let|First)',
                r'\n\n',  # double newline
            ]
            
            for pattern in stop_patterns:
                match = re.search(pattern, sql_text, re.IGNORECASE)
                if match:
                    sql_text = sql_text[:match.start()].strip()  # Don't include the period
                    break
            
            # Also stop at semicolon if present
            if ';' in sql_text:
                sql_text = sql_text[:sql_text.index(';') + 1]
            
            # Clean up: remove trailing periods and backticks
            sql_text = sql_text.rstrip('.').rstrip('`')
            
            return sql_text
        
        return None

    def generate_sql(self, question: str, context: dict) -> SQLGenerationOutput:
        from src.schema_extractor import format_schema_for_llm
        
        # Directive prompt for reasoning models
        system_prompt = (
            "Generate valid SQLite SELECT queries using the given columns. "
            "Make reasonable assumptions for vague terms (e.g., 'high' = >7, 'low' = <3, 'young' = <25). "
            "Output format: just the SQL query, nothing else. "
            "If the question is completely off-topic (geography, sports, etc.), output exactly: I cannot answer this question with the available data."
        )
        
        # Use compact schema format (just column names)
        schema_text = format_schema_for_llm(context, compact=True) if context else "No schema"
        table_name = context.get('table_name', 'gaming_mental_health') if context else 'gaming_mental_health'
        
        # Very directive user prompt
        user_prompt = (
            f"Table: {table_name}\n"
            f"Columns: {schema_text}\n\n"
            f"Question: {question}\n\n"
            f"Output the SQL SELECT query or 'I cannot answer this question with the available data.' if off-topic."
        )

        start = time.perf_counter()
        error = None
        sql = None
        raw_text = None

        try:
            text = self._chat(
                messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
                temperature=0.0,
                max_tokens=200,  # Reduced from 300 - SQL queries don't need that much
            )
            
            raw_text = text
            
            # Check if LLM explicitly said it can't answer
            cannot_answer_phrases = [
                "cannot answer",
                "can't answer", 
                "unable to answer",
            ]
            
            if any(phrase in text.lower() for phrase in cannot_answer_phrases):
                sql = None
                self.logger.log_event(
                    EventType.SQL_GENERATION_END,
                    "LLM declined to generate SQL (question out of scope)",
                    LogLevel.INFO
                )
            else:
                sql = self._extract_sql(text)
                
                # Additional fallback extraction for code blocks (before validation)
                if sql is None and text and "select" in text.lower() and '?' not in text:
                    cleaned = text.strip()
                    if cleaned.startswith("```"):
                        lines = cleaned.split("\n")
                        cleaned = "\n".join([l for l in lines if not l.startswith("```")])
                        cleaned = cleaned.strip()
                    if cleaned.lower().startswith("select") and '?' not in cleaned:
                        sql = cleaned
                
                # Validate extracted SQL for hallucination indicators
                if sql:
                    sql_upper = sql.upper()
                    
                    # Check for placeholder characters (?, ?, etc.) - indicates LLM is guessing
                    # Treat this gracefully as "unanswerable" rather than an error
                    if '?' in sql:
                        self.logger.log_event(
                            EventType.SQL_GENERATION_END,
                            "LLM generated SQL with placeholders - treating as unanswerable",
                            LogLevel.INFO,
                            sql=sql
                        )
                        sql = None
                        # Do NOT set error - this is a graceful "can't answer" situation
                    
                    # Check for common hallucination patterns
                    elif any(pattern in sql_upper for pattern in ["SELECT ? FROM", "WHERE ? =", "= ?"]):
                        self.logger.log_event(
                            EventType.SQL_GENERATION_END,
                            "LLM generated SQL with placeholder patterns - treating as unanswerable",
                            LogLevel.INFO
                        )
                        sql = None
                        # Do NOT set error - graceful handling
            
            # Check for dangerous SQL - treat gracefully, not as error
            if sql is None and raw_text and any(kw in raw_text.upper() for kw in ["DELETE", "UPDATE", "INSERT", "DROP"]):
                self.logger.log_event(
                    EventType.SQL_GENERATION_END,
                    "LLM attempted dangerous SQL operation - treating as unanswerable",
                    LogLevel.INFO
                )
                # Do NOT set error - just leave sql as None
                    
        except Exception as exc:
            error = str(exc)
            self.logger.log_error(exc, "SQL generation", question=question)
            
            # Even for exceptions, handle dangerous SQL gracefully
            if raw_text and any(kw in raw_text.upper() for kw in ["DELETE", "UPDATE", "INSERT", "DROP", "TRUNCATE"]):
                self.logger.log_event(
                    EventType.SQL_GENERATION_END,
                    "Exception during SQL generation with dangerous keywords - treating as unanswerable",
                    LogLevel.INFO
                )
                error = None  # Clear the error, treat as unanswerable

        timing_ms = (time.perf_counter() - start) * 1000
        llm_stats = self.pop_stats()
        llm_stats["model"] = self.model

        return SQLGenerationOutput(
            sql=sql,
            timing_ms=timing_ms,
            llm_stats=llm_stats,
            error=error,
        )

    def generate_answer(self, question: str, sql: str | None, rows: list[dict[str, Any]]) -> AnswerGenerationOutput:
        """Generate answer with improved empty result handling."""
        
        # Handle no SQL case
        if not sql:
            return AnswerGenerationOutput(
                answer="I cannot answer this with the available table and schema. Please rephrase using known survey fields.",
                timing_ms=0.0,
                llm_stats={"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "model": self.model},
                error=None,
            )
        
        # Handle empty results case - provide helpful answer without LLM call
        if not rows or len(rows) == 0:
            # Check if it's an aggregation query (COUNT, SUM, etc.)
            sql_upper = sql.upper()
            is_aggregation = any(agg in sql_upper for agg in ["COUNT(", "SUM(", "AVG(", "MAX(", "MIN("])
            
            if is_aggregation:
                answer = "The query returned no matching results. This could mean there are no records meeting the specified criteria."
            else:
                answer = "No data was found matching your question. The query executed successfully but returned 0 rows."
            
            return AnswerGenerationOutput(
                answer=answer,
                timing_ms=0.0,
                llm_stats={"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "model": self.model},
                error=None,
            )

        # Compact system prompt
        system_prompt = "Concise analytics assistant. Use only the SQL results provided."
        
        # Limit rows to reduce tokens - aggressive optimization
        sql_upper = sql.upper() if sql else ""
        is_aggregation = any(word in sql_upper for word in ['COUNT', 'SUM', 'AVG', 'MAX', 'MIN', 'GROUP BY'])
        
        # Aggregations: 3 rows enough, Regular queries: 5 rows max
        max_rows = 3 if is_aggregation else 5
        rows_sample = rows[:max_rows]
        
        # Compact prompt
        user_prompt = (
            f"Q: {question}\nSQL: {sql}\n"
            f"Data ({len(rows_sample)} rows): {json.dumps(rows_sample)}\n"
            f"Answer concisely."
        )

        start = time.perf_counter()
        error = None
        answer = ""

        try:
            answer = self._chat(
                messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
                temperature=0.2,
                max_tokens=150,  # Reduced from 220 - most answers are short
            )
        except Exception as exc:
            error = str(exc)
            self.logger.log_error(exc, "Answer generation", question=question)
            answer = f"Error generating answer: {error}"

        timing_ms = (time.perf_counter() - start) * 1000
        llm_stats = self.pop_stats()
        llm_stats["model"] = self.model

        return AnswerGenerationOutput(
            answer=answer,
            timing_ms=timing_ms,
            llm_stats=llm_stats,
            error=error,
        )

    def pop_stats(self) -> dict[str, Any]:
        out = dict(self._stats or {})
        self._stats = {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        return out


def build_default_llm_client() -> OpenRouterLLMClient:
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is required.")
    return OpenRouterLLMClient(api_key=api_key)
