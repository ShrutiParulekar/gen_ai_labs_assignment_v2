# Execution Guide

This guide provides step-by-step instructions for running all components of the Gaming Mental Health Analytics project.

## Prerequisites

- Python 3.13+
- Node.js 16+ (for frontend)
- OpenRouter API key

## Initial Setup

### 1. Clone and Navigate to Project

```bash
cd /Users/shrutiparulekar/Documents/GitHub/assignment
```

### 2. Set Up Python Environment

```bash
# Create virtual environment
python3 -m venv .venv

# Activate virtual environment
source .venv/bin/activate  # On macOS/Linux
# OR
.venv\Scripts\activate  # On Windows
```

### 3. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

```bash
# Create .env file
cp .env.example .env  # If .env.example exists
# OR create manually:
echo "OPENROUTER_API_KEY=your_key_here" > .env
echo "OPENROUTER_MODEL=google/gemini-2.5-flash" >> .env
```

### 5. Set Up Database

```bash
# Download the dataset from Kaggle (if not already present)
# Place gaming_mental_health_10M_40features.csv in data/ folder

# Convert CSV to SQLite database
python3 scripts/gaming_csv_to_db.py
```

---

## Running the Core Pipeline

### Option 1: Direct Pipeline Usage (Python)

```bash
# Activate virtual environment if not already active
source .venv/bin/activate

# Run a single query
python3 -c "
from src.pipeline import AnalyticsPipeline

pipeline = AnalyticsPipeline()
result = pipeline.run('What is the average age of respondents?')
print(f'Status: {result.status}')
print(f'Answer: {result.answer.answer}')
print(f'Latency: {result.total_latency_ms:.2f}ms')
print(f'Tokens: {result.total_tokens}')
"
```

### Option 2: Interactive Chat Agent (Terminal)

```bash
# Run the chat agent in terminal
python3 chat_agent.py

# Follow the prompts:
# 1. Enter thread ID (or press Enter for new conversation)
# 2. Enter your question
# 3. See the response with SQL execution steps
# 4. Continue conversation or exit
```

---

## Running Tests

### Public Tests (Required)

```bash
# Make sure virtual environment is active
source .venv/bin/activate

# Run all public tests
python3 -m unittest discover -s tests -p "test_public.py"

# Run with verbose output
python3 -m unittest discover -s tests -p "test_public.py" -v

# Run specific test
python3 -m unittest tests.test_public.TestPublicPrompts.test_answerable_prompt_returns_sql_and_answer
```

Expected output:
```
..
----------------------------------------------------------------------
Ran 2 tests in X.XXXs

OK
```

### Edge Case Tests (Optional)

```bash
# If you have edge case tests
python3 -m unittest discover -s tests -p "test_edge*.py"
```

---

## Running Benchmarks

### Basic Benchmark

```bash
# Run benchmark with 3 iterations (default)
python3 scripts/benchmark.py --runs 3

# Run with more iterations for better accuracy
python3 scripts/benchmark.py --runs 5

# Run with fewer iterations for quick check
python3 scripts/benchmark.py --runs 1
```

Expected output:
```
=== Benchmark Results ===
Average latency: 1681.14 ms
p50 latency: 1528.87 ms
p95 latency: 2285.81 ms
Success rate: 100.0 %
Average tokens: 581.0
Average LLM calls: 2.0
```

### Custom Benchmark Metrics

```bash
# To get detailed metrics per question
python3 -c "
from scripts.benchmark import run_benchmark
results = run_benchmark(runs=1)
for r in results:
    print(f'{r[\"question\"]}: {r[\"latency_ms\"]:.0f}ms, {r[\"tokens\"]} tokens')
"
```

---

## Running the FastAPI Backend

### Option 1: Direct Execution

```bash
# Activate virtual environment
source .venv/bin/activate

# Run the FastAPI backend
python3 main.py

# Server will start on http://localhost:8000
```

### Option 2: Using Uvicorn

```bash
# For development (with auto-reload)
uvicorn main:app --reload --host 0.0.0.0 --port 8000

# For production
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Test the Backend

```bash
# In a new terminal, test the API

# Health check
curl http://localhost:8000/health

# Chat endpoint
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What is the average age of respondents?"
  }'

# Chat with thread_id (for conversation continuity)
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What about males specifically?",
    "thread_id": "your-thread-id-here"
  }'

# Get thread history
curl http://localhost:8000/threads/your-thread-id-here
```

---

## Running the Frontend (React)

### Setup Frontend

```bash
# Navigate to frontend directory
cd langraph-gaming-mental-health

# Install Node dependencies
npm install
```

### Development Mode

```bash
# Make sure backend is running on port 8000
# In another terminal:
cd langraph-gaming-mental-health

# Start development server
npm start

# Frontend will open at http://localhost:3000
```

### Production Build

```bash
cd langraph-gaming-mental-health

# Build production bundle
npm run build

# Serve production build
npm install -g serve
serve -s build -l 3000
```

---

## Running Everything Together

### Terminal 1: Backend

```bash
cd /Users/shrutiparulekar/Documents/GitHub/assignment
source .venv/bin/activate
python3 main.py
```

### Terminal 2: Frontend

```bash
cd /Users/shrutiparulekar/Documents/GitHub/assignment/langraph-gaming-mental-health
npm start
```

### Terminal 3: Test/Interact

```bash
# Open browser to http://localhost:3000
# Or use curl commands to test API
```

---

## Observability and Debugging

### View Logs

```bash
# Run with verbose logging
PYTHONPATH=. python3 -c "
from src.observability import set_log_level, LogLevel
from src.pipeline import AnalyticsPipeline

set_log_level(LogLevel.DEBUG)
pipeline = AnalyticsPipeline()
result = pipeline.run('What is the average anxiety score?')
"
```

### Check Pipeline Stats

```bash
# From within chat_agent.py interaction
# Use the get_pipeline_stats() tool to see metrics
python3 chat_agent.py
# Then enter: "get pipeline stats"
```

### JSON Format Logging

```bash
python3 -c "
from src.observability import set_format
from src.pipeline import AnalyticsPipeline

set_format(human_readable=False)  # Enable JSON logging
pipeline = AnalyticsPipeline()
result = pipeline.run('Show me gaming hours distribution')
"
```

---

## Common Troubleshooting

### Issue: `ModuleNotFoundError`

```bash
# Make sure virtual environment is activated
source .venv/bin/activate

# Reinstall dependencies
pip install -r requirements.txt
```

### Issue: Database Not Found

```bash
# Regenerate the database
python3 scripts/gaming_csv_to_db.py

# Verify database exists
ls -lh data/gaming_mental_health.sqlite
```

### Issue: OpenRouter API Errors

```bash
# Check API key is set
cat .env | grep OPENROUTER_API_KEY

# Test API key
python3 -c "
import os
from dotenv import load_dotenv
load_dotenv()
print('API Key:', os.getenv('OPENROUTER_API_KEY')[:10] + '...')
"
```

### Issue: Frontend Cannot Connect to Backend

```bash
# Make sure backend is running
curl http://localhost:8000/health

# Check CORS settings in main.py
# Verify frontend is using correct API URL in src/services/api.ts
```

### Issue: Tests Failing

```bash
# Run with verbose output to see details
python3 -m unittest discover -s tests -p "test_public.py" -v

# Check if database is set up correctly
python3 -c "
import sqlite3
from pathlib import Path
db = Path('data/gaming_mental_health.sqlite')
print('DB exists:', db.exists())
if db.exists():
    conn = sqlite3.connect(db)
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM gaming_mental_health')
    print('Row count:', cursor.fetchone()[0])
"
```

---

## Quick Reference Commands

```bash
# Setup
source .venv/bin/activate                          # Activate environment
pip install -r requirements.txt                    # Install dependencies
python3 scripts/gaming_csv_to_db.py               # Setup database

# Testing
python3 -m unittest discover -s tests -p "test_public.py"  # Run tests
python3 scripts/benchmark.py --runs 3              # Run benchmark

# Running
python3 main.py                                    # Start FastAPI backend
python3 chat_agent.py                              # Start terminal chat
cd langraph-gaming-mental-health && npm start      # Start React frontend

# Pipeline Usage
python3 -c "from src.pipeline import AnalyticsPipeline; print(AnalyticsPipeline().run('your question'))"
```

---

## Performance Targets

Based on README.md and CHECKLIST.md:

- **Latency**: Target < 2900ms, Achieved: ~1681ms 
- **Tokens**: Target < 600, Achieved: ~581 
- **Success Rate**: Target: high, Achieved: 100% 

---

## Support

For issues:
1. Check this execution guide
2. Review CHECKLIST.md for implementation details
3. Review SOLUTION_NOTES.md for technical changes
4. Check logs with DEBUG level enabled
