from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import sys
import os
from pathlib import Path

# Add parent directory to path to import chat_agent
sys.path.append(str(Path(__file__).parent.parent))

from chat_agent import ChatAgent
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langchain_core.messages import HumanMessage
from dotenv import load_dotenv
import uuid
import json

load_dotenv()

app = FastAPI(title="Gaming Mental Health Chat API")

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize ChatAgent
checkpointer = InMemorySaver()
llm = ChatOpenAI(
    api_key=os.getenv("OPENROUTER_API_KEY"),
    base_url="https://openrouter.ai/api/v1",
    model="openai/gpt-4o",
)

chat_agent = ChatAgent(llm, checkpointer)
compiled_graph = chat_agent.compile_graph()

# Request/Response models
class ChatMessage(BaseModel):
    message: str
    thread_id: Optional[str] = None

class ChatResponse(BaseModel):
    response: str
    thread_id: str
    execution_steps: List[Dict[str, Any]]
    status: str

class HealthCheck(BaseModel):
    status: str
    message: str

@app.get("/", response_model=HealthCheck)
async def root():
    return {"status": "ok", "message": "Gaming Mental Health API is running"}

@app.post("/chat", response_model=ChatResponse)
async def chat_endpoint(chat_message: ChatMessage):
    try:
        # Generate or use existing thread_id
        thread_id = chat_message.thread_id or str(uuid.uuid4())
        
        config = {"configurable": {"thread_id": thread_id}}
        
        execution_steps = []
        response_text = ""
        all_messages = []
        
        # Invoke the graph with the user message (use ASYNC version)
        input_state = {"messages": [HumanMessage(content=chat_message.message)]}
        
        # Use astream instead of stream for async
        events = compiled_graph.astream(input_state, config, stream_mode="values")
        
        async for event in events:
            if "messages" in event:
                all_messages = event["messages"]
                
                # Track execution steps from tool calls
                for msg in all_messages:
                    if hasattr(msg, 'tool_calls') and msg.tool_calls:
                        for tool_call in msg.tool_calls:
                            execution_steps.append({
                                "step": len(execution_steps) + 1,
                                "action": f"Tool: {tool_call.get('name', 'unknown')}",
                                "status": "completed",
                                "details": str(tool_call.get('args', {}))[:100]
                            })
        
        # Get the last AI message as the response
        if all_messages:
            for msg in reversed(all_messages):
                if hasattr(msg, 'type') and msg.type == 'ai' and hasattr(msg, 'content'):
                    content = msg.content
                    # Try to parse JSON response
                    if content and content.startswith('{'):
                        try:
                            result = json.loads(content)
                            response_text = result.get('answer', content)
                            break
                        except json.JSONDecodeError:
                            pass
                    if content:
                        response_text = content
                        break
        
        # Fallback response
        if not response_text:
            response_text = "I've processed your request. The execution steps show the details."
        
        return {
            "response": response_text,
            "thread_id": thread_id,
            "execution_steps": execution_steps if execution_steps else [
                {"step": 1, "action": "Message processed", "status": "completed", "details": ""}
            ],
            "status": "success"
        }
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "chat_agent"}

@app.get("/threads/{thread_id}")
async def get_thread_history(thread_id: str):
    """Get conversation history for a thread"""
    try:
        config = {"configurable": {"thread_id": thread_id}}
        state = await compiled_graph.aget_state(config)
        messages = state.values.get("messages", [])
        
        return {
            "thread_id": thread_id,
            "message_count": len(messages),
            "messages": [
                {
                    "role": getattr(msg, "type", "unknown"),
                    "content": str(getattr(msg, "content", ""))[:200]
                }
                for msg in messages
            ]
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Thread not found: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)