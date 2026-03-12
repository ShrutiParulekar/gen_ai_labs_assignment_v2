from pathlib import Path
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt
from langgraph.graph.state import CompiledStateGraph
from langchain.tools import tool
from langchain_openai import ChatOpenAI

from os import getenv
from dotenv import load_dotenv

from langchain_core.tools.base import BaseTool
from langchain_core.messages import BaseMessage, ToolMessage, message_to_dict, SystemMessage
from langchain_core.messages.tool import ToolCall

from typing import AsyncGenerator, Any

import json  
import logging  
import asyncio 
import sqlite3  

from fastmcp import FastMCP
from src.pipeline import AnalyticsPipeline, SQLValidator, DEFAULT_DB_PATH
from src.schema_extractor import get_table_schema
from src.observability import get_logger, set_log_level, set_format, LogLevel


load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)
import uuid

# Initialize FastMCP server (kept for potential future use, but tools will use LangChain decorators)
mcp = FastMCP("analytics-chat-agent")


# Initialize pipeline and logger
pipeline = AnalyticsPipeline(db_path=DEFAULT_DB_PATH)
obs_logger = get_logger("ChatAgent")

# Statistics tracking
_pipeline_stats = {
    "total_queries": 0,
    "successful_queries": 0,
    "failed_queries": 0,
    "total_latency_ms": 0.0,
    "total_tokens": 0,
}


@tool
def generate_sql_from_question(question: str) -> str:
    """Generate SQL from a natural language question without executing it.
    
    Useful for previewing the SQL that would be generated.
    
    Args:
        question: Natural language question to convert to SQL
    """
    if not question or not question.strip():
        return json.dumps({"error": "'question' parameter is required and cannot be empty"})
    
    # Generate SQL
    sql_output = pipeline.llm.generate_sql(question.strip(), pipeline.schema)
    
    response = {
        "sql": sql_output.sql,
        "timing_ms": sql_output.timing_ms,
        "llm_stats": sql_output.llm_stats,
        "error": sql_output.error,
    }
    
    return json.dumps(response, indent=2)


@tool
def validate_sql(sql: str) -> str:
    """Validate a SQL query against the database schema.
    
    Checks for syntax errors, dangerous operations, and schema compatibility.
    
    Args:
        sql: SQL query to validate
    """
    if not sql or not sql.strip():
        return json.dumps({"error": "'sql' parameter is required and cannot be empty"})
    
    # Validate
    validation_output = SQLValidator.validate(sql.strip(), pipeline.db_path)
    
    response = {
        "is_valid": validation_output.is_valid,
        "validated_sql": validation_output.validated_sql,
        "error": validation_output.error,
        "timing_ms": validation_output.timing_ms,
    }
    
    return json.dumps(response, indent=2)


@tool
def execute_sql(sql: str) -> str:
    """Execute a validated SQL query against the database.
    
    Returns rows and execution metadata. Must be a SELECT query.
    
    Args:
        sql: SQL query to execute (must be a SELECT query)
    """
    if not sql or not sql.strip():
        return json.dumps({"error": "'sql' parameter is required and cannot be empty"})
    
    # Validate first
    validation_output = SQLValidator.validate(sql.strip(), pipeline.db_path)
    
    if not validation_output.is_valid:
        return json.dumps({
            "error": f"SQL validation failed: {validation_output.error}",
            "is_valid": False
        })
    
    # Execute
    execution_output = pipeline.executor.run(sql.strip())
    
    response = {
        "rows": execution_output.rows[:100],  # Limit to 100 rows for safety
        "row_count": execution_output.row_count,
        "timing_ms": execution_output.timing_ms,
        "error": execution_output.error,
        "truncated": execution_output.row_count > 100,
    }
    
    return json.dumps(response, indent=2)


@tool
def get_database_schema() -> str:
    """Retrieve the complete schema of the gaming_mental_health database.
    
    Returns table structure with column names, types, and constraints.
    """
    schema = get_table_schema(pipeline.db_path)
    
    # Format schema nicely
    response = {
        "table_name": schema.get("table_name", "unknown"),
        "columns": schema.get("columns", []),
        "column_count": len(schema.get("columns", [])),
    }
    
    return json.dumps(response, indent=2)


@tool
def list_available_tables() -> str:
    """
    List all available tables in the database.
    
    """
    try:
        conn = sqlite3.connect(pipeline.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        tables = [row[0] for row in cursor.fetchall()]
        conn.close()
        
        response = {
            "tables": tables,
            "table_count": len(tables),
        }
        
        return json.dumps(response, indent=2)
    except Exception as e:
        logger.log_error(e, "list_available_tables")
        return json.dumps({"error": f"Error listing tables: {str(e)}"})


@tool
def set_logging_level(level: str) -> str:
    """
    Change the logging verbosity level.
    
    Args:
        level: Log level to set (DEBUG, INFO, WARNING, ERROR, CRITICAL)
    """
    level_str = level.upper()
    
    try:
        log_level = LogLevel[level_str]
        set_log_level(log_level)
        
        return json.dumps({
            "success": True,
            "message": f"Logging level set to {level_str}"
        })
    except KeyError:
        return json.dumps({
            "success": False,
            "error": f"Invalid log level '{level_str}'. Valid levels: DEBUG, INFO, WARNING, ERROR, CRITICAL"
        })



@tool
def set_log_format(format: str) -> str:
    """
    Switch between human-readable and JSON logging formats.
    
    Args:
        format: Log format - 'human' for readable or 'json' for structured
    """
    format_str = format.lower()
    
    if format_str not in ["human", "json"]:
        return json.dumps({
            "success": False,
            "error": "format must be 'human' or 'json'"
        })
    
    human_readable = (format_str == "human")
    set_format(human_readable)
    
    return json.dumps({
        "success": True,
        "message": f"Log format set to {format_str}"
    })
    
  

@tool
def get_pipeline_stats() -> str:
    """
    Get aggregate statistics about pipeline performance.
    
    Returns metrics like total queries, success rate, average latency, and token usage.
    """
    total = _pipeline_stats["total_queries"]
    success_rate = (_pipeline_stats["successful_queries"] / total * 100) if total > 0 else 0.0
    avg_latency = (_pipeline_stats["total_latency_ms"] / total) if total > 0 else 0.0
    avg_tokens = (_pipeline_stats["total_tokens"] / total) if total > 0 else 0.0
    
    response = {
        "total_queries": total,
        "successful_queries": _pipeline_stats["successful_queries"],
        "failed_queries": _pipeline_stats["failed_queries"],
        "success_rate_percent": round(success_rate, 2),
        "average_latency_ms": round(avg_latency, 2),
        "average_tokens_per_query": round(avg_tokens, 2),
        "total_tokens_used": _pipeline_stats["total_tokens"],
    }
    
    return json.dumps(response, indent=2)

tools = [ generate_sql_from_question, validate_sql, execute_sql, get_database_schema, list_available_tables, set_logging_level, set_log_format, get_pipeline_stats]

class ChatAgent:
    def __init__(self, llm: ChatOpenAI, checkpointer: InMemorySaver, tools: list[BaseTool] = tools):
        self.llm = llm.bind_tools(tools)  # Bind the tools to the LLM
        self.checkpointer = checkpointer
        self.tools = tools

    async def chatbot_node(self, state: MessagesState) -> MessagesState:
        """Node that generates a response from the LLM based on the conversation history."""
        responses = []
        messages = state["messages"]
        
        # Enhanced system message with multi-step workflow guidance
        system_msg = SystemMessage(content="""You are a helpful assistant for gaming mental health analytics. 

To answer questions about the data, follow this workflow:
1. First, get the database schema or list tables if you need context
2. Generate SQL using generate_sql_from_question
3. Validate the SQL using validate_sql
4. Execute the SQL using execute_sql
5. Interpret the results from execute_sql and provide a clear, natural language answer to the user

Remember: You have access to conversation history, so you can refer to previous queries and results.
Always provide clear, conversational answers based on the data. If any step fails, explain the error to the user.""")
        
        while True:
            response = await self.llm.ainvoke([system_msg] + messages + responses)
            responses.append(response)
            
            # Check if the response includes a tool call
            if response.tool_calls:
                for tool_call in response.tool_calls:
                    tool_name = tool_call.get("name")
                    tool_args = tool_call.get("args", {})
                    
                    # Find the tool by name - LangChain tools have a 'name' attribute
                    tool = next((t for t in self.tools if t.name == tool_name), None)
                    
                    if tool:
                        logger.info(f"Invoking tool: {tool_name} with args: {tool_args}")
                        
                        try:
                            # Use LangChain's tool invocation method
                            tool_result = tool.invoke(tool_args)
                            
                            # Create ToolMessage with the result
                            tool_message = ToolMessage(
                                content=str(tool_result),
                                tool_call_id=tool_call.get("id"),
                                name=tool_name
                            )
                            responses.append(tool_message)
                            logger.info(f"Tool '{tool_name}' returned: {str(tool_result)[:200]}...")
                        except Exception as e:
                            logger.error(f"Error invoking tool '{tool_name}': {str(e)}")
                            error_message = ToolMessage(
                                content=json.dumps({"error": f"Tool execution failed: {str(e)}"}),
                                tool_call_id=tool_call.get("id"),
                                name=tool_name
                            )
                            responses.append(error_message)
                    else:
                        logger.warning(f"No tool found for tool call: {tool_name}")
            else:
                break  # No more tool calls, exit the loop

        logger.info("Chatbot node completed")
        return {"messages": responses}
           


    def compile_graph(self) -> CompiledStateGraph:
        graph = StateGraph(MessagesState)
        
        graph.add_node("chatbot", self.chatbot_node)
        
        graph.add_edge(START, "chatbot")
        graph.add_edge("chatbot", END)

        self.compiled_graph = graph.compile(checkpointer=self.checkpointer)
        logger.info("Graph compiled successfully.")
        return self.compiled_graph
    
    async def stream_graph_updates(self, user_input: str, thread_id: str) -> AsyncGenerator[Any, None]:
        logger.info(f"Starting graph invocation with user input: '{user_input}' and thread ID: {thread_id}")
        async for event in self.compiled_graph.astream({"messages" : [{"role": "user", "content": user_input}]}, config={"thread_id": thread_id}):
            logger.info(f"Graph event: {event}")
            yield event
    
if __name__ == "__main__":
    checkpointer = InMemorySaver()

    llm = ChatOpenAI(
        api_key=getenv("OPENROUTER_API_KEY"),
        base_url="https://openrouter.ai/api/v1",
        model="openai/gpt-5.4",
    )

    agent = ChatAgent(llm, checkpointer)
    compiled_graph = agent.compile_graph()

    while True:
        thread_id = input("Enter a thread ID (or press Enter to generate a new one): ")
        if not thread_id:
            thread_id = str(uuid.uuid4())
            logger.info(f"Generated new thread ID: {thread_id}")
        else:
            logger.info(f"Using provided thread ID: {thread_id}")

        
        user_input = input("Enter your query: ")
        logger.info(f"Invoking graph with user input: '{user_input}' and thread ID: {thread_id}")

        print(f"\n{'='*60}")
        print(f"Thread ID: {thread_id}")
        print(f"{'='*60}\n")
        
        import asyncio
        async def main():
            async for event in agent.stream_graph_updates(user_input, thread_id):
                for value in event.values():
                    if "messages" in value:
                        for msg in value["messages"]:
                            if hasattr(msg, 'content') and msg.content:
                                # Check if it's a tool response (JSON format)
                                if msg.content.startswith('{'):
                                    try:
                                        result = json.loads(msg.content)
                                        # If it's from generate_answer_from_results, show only the answer
                                        if 'answer' in result and result.get('answer'):
                                            print(f"\nAssistant: {result['answer']}")
                                        # Otherwise skip tool responses (they're intermediate steps)
                                    except json.JSONDecodeError:
                                        # Not JSON, show as is
                                        print(f"\nAssistant: {msg.content}")
                                else:
                                    # Regular message, show as is
                                    print(f"\nAssistant: {msg.content}")
            
            # Show thread ID again at the end
            print(f"\n{'='*60}")
            print(f"Conversation saved under Thread ID: {thread_id}")
            print(f"{'='*60}")

        asyncio.run(main())

        if input("Do you want to continue? (y/n): ").lower() != 'y':
            break

    