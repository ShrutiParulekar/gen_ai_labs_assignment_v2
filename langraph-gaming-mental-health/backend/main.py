import sys
from pathlib import Path

# Add parent directory to path to import chat_agent
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uuid
import json
from os import getenv
from dotenv import load_dotenv

from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from chat_agent import ChatAgent

load_dotenv()

app = FastAPI()

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize chat agent
checkpointer = InMemorySaver()
llm = ChatOpenAI(
    api_key=getenv("OPENROUTER_API_KEY"),
    base_url="https://openrouter.ai/api/v1",
    model="openai/gpt-4o",
)
agent = ChatAgent(llm, checkpointer)
compiled_graph = agent.compile_graph()

class ChatMessage(BaseModel):
    message: str
    thread_id: str = None

@app.post("/chat")
async def chat(chat_message: ChatMessage):
    """
    Chat endpoint that uses the actual LangGraph agent with conversation memory
    """
    # Generate thread_id if not provided
    thread_id = chat_message.thread_id or str(uuid.uuid4())
    
    # Collect execution steps and response
    execution_steps = []
    response_text = ""
    
    try:
        step_count = 0
        # Stream events from the agent
        async for event in agent.stream_graph_updates(chat_message.message, thread_id):
            step_count += 1
            for value in event.values():
                if "messages" in value:
                    for msg in value["messages"]:
                        if hasattr(msg, 'content') and msg.content:
                            # Track tool calls as execution steps
                            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                                for tool_call in msg.tool_calls:
                                    execution_steps.append({
                                        "step": step_count,
                                        "action": f"Calling tool: {tool_call.get('name', 'unknown')}",
                                        "status": "completed"
                                    })
                            # Extract response text
                            elif msg.content.startswith('{'):
                                # It's a JSON response from a tool
                                try:
                                    result = json.loads(msg.content)
                                    if 'answer' in result:
                                        response_text = result['answer']
                                except json.JSONDecodeError:
                                    pass
                            else:
                                # Regular text response from assistant
                                if hasattr(msg, 'type') and msg.type != 'tool':
                                    response_text = msg.content
        
        if not response_text:
            response_text = "I processed your request. How else can I help you?"
            
    except Exception as e:
        response_text = f"I encountered an error: {str(e)}. Please try rephrasing your question."
        execution_steps.append({
            "step": len(execution_steps) + 1,
            "action": "Error occurred",
            "status": "failed"
        })
    
    return {
        "response": response_text,
        "thread_id": thread_id,
        "execution_steps": execution_steps if execution_steps else [
            {"step": 1, "action": "Processing request", "status": "completed"}
        ]
    }

@app.get("/execution")
async def get_execution():
    """Get execution data"""
    return {
        "steps": [
            {"step": 1, "action": "Initialize", "status": "completed"},
            {"step": 2, "action": "Process", "status": "completed"}
        ]
    }

@app.get("/health")
async def get_health():
    """Get health metrics"""
    return [
        {"name": "Session Count", "value": "42"},
        {"name": "Average Play Time", "value": "2.5 hours"},
        {"name": "Wellness Score", "value": "85/100"},
        {"name": "Break Frequency", "value": "Good"}
    ]

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
