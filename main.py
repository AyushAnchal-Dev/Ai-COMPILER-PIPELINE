import os
import json
import time
from fastapi import FastAPI, Query
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

from src.pipeline.intent_extractor import extract_intent
from src.pipeline.system_designer import design_system
from src.pipeline.schema_generator import generate_master_schema
from src.pipeline.validator import validate_master_schema
from src.pipeline.repair_engine import run_repair_pipeline
from src.pipeline.runtime_simulator import simulate_runtime

app = FastAPI(title="AI Compiler Generation Pipeline")

# Enable CORS for local testing
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class PromptRequest(BaseModel):
    prompt: str

@app.post("/api/generate")
def generate_app(req: PromptRequest):
    """
    Standard synchronous execution endpoint. Runs the full compiler pipeline.
    """
    start_time = time.time()
    
    # 1. Intent Extraction
    intent = extract_intent(req.prompt)
    if intent.get("needsClarification"):
        return {
            "success": False,
            "needsClarification": True,
            "clarification": {
                "needed": True,
                "questions": intent["questions"]
            },
            "metrics": {"latency": time.time() - start_time}
        }
    
    # 2. System Design
    design = design_system(intent)
    
    # 3. Schema Generation
    initial_schema = generate_master_schema(intent, design)
    
    # 4 & 5. Validation & Targeted Repair Loop
    repair_result = run_repair_pipeline(intent, design, initial_schema)
    
    if not repair_result["valid"]:
        return {
            "success": False,
            "needsClarification": True,
            "clarification": {
                "needed": True,
                "questions": repair_result["questions"]
            },
            "errors": repair_result["errors"],
            "metrics": {
                "latency": time.time() - start_time,
                "retryCount": repair_result["retryCount"]
            }
        }
    
    final_schema = repair_result["schema"]
    
    # 6. Runtime Simulation
    simulator_res = simulate_runtime(final_schema)
    
    latency = time.time() - start_time
    
    return {
        "success": True,
        "needsClarification": False,
        "schema": final_schema,
        "simulation": simulator_res,
        "metrics": {
            "latency": latency,
            "retryCount": repair_result["retryCount"],
            "validJson": True,
            "crossLayerConsistency": simulator_res["valid"]
        }
    }

@app.get("/api/generate/stream")
def generate_app_stream(prompt: str = Query(...)):
    """
    Streams progress updates and logs using Server-Sent Events (SSE).
    """
    def event_stream():
        start_time = time.time()
        
        try:
            # Step 1: Intent
            yield f"data: {json.dumps({'stage': 'Intent Extracted', 'percentage': 15, 'message': 'Parsing prompt and inferring intent...', 'tip': 'Mapping user features and access roles...'})}\n\n"
            intent = extract_intent(prompt)
            if intent.get("needsClarification"):
                yield f"data: {json.dumps({'stage': 'Clarification Needed', 'percentage': 100, 'needsClarification': True, 'clarification': {'needed': True, 'questions': intent['questions']}})}\n\n"
                return

            # Step 2: System Design
            yield f"data: {json.dumps({'stage': 'System Designed', 'percentage': 35, 'message': 'Generating architectural blueprint and permissions...', 'tip': 'Structuring entities, flows, and relationships...'})}\n\n"
            design = design_system(intent)

            # Step 3: Schema Generation
            yield f"data: {json.dumps({'stage': 'Schemas Generated', 'percentage': 55, 'message': 'Generating UI, DB, API, and business rules schemas...', 'tip': 'Creating isolated components...'})}\n\n"
            initial_schema = generate_master_schema(intent, design)

            # Step 4 & 5: Validation & Repair
            yield f"data: {json.dumps({'stage': 'Validation & Repair', 'percentage': 75, 'message': 'Running cross-layer verification and repair...', 'tip': 'Reconciling UI, API and database constraints...'})}\n\n"
            repair_result = run_repair_pipeline(intent, design, initial_schema)
            
            if not repair_result["valid"]:
                yield f"data: {json.dumps({'stage': 'Failed', 'percentage': 100, 'needsClarification': True, 'clarification': {'needed': True, 'questions': repair_result['questions']}, 'errors': repair_result['errors']})}\n\n"
                return

            final_schema = repair_result["schema"]

            # Step 6: Runtime Simulation
            yield f"data: {json.dumps({'stage': 'Runtime Passed', 'percentage': 90, 'message': 'Compiling database and simulating route middleware in SQLite...', 'tip': 'Verifying schemas compile to actual SQL...'})}\n\n"
            simulator_res = simulate_runtime(final_schema)

            latency = time.time() - start_time
            
            yield f"data: {json.dumps({
                'stage': 'Completed',
                'percentage': 100,
                'schema': final_schema,
                'simulation': simulator_res,
                'metrics': {
                    'latency': latency,
                    'retryCount': repair_result['retryCount'],
                    'validJson': True,
                    'crossLayerConsistency': simulator_res['valid']
                }
            })}\n\n"
            
        except Exception as e:
            yield f"data: {json.dumps({'stage': 'Error', 'percentage': 100, 'message': f'Exception occurred: {str(e)}'})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")

@app.get("/api/metrics")
def get_metrics():
    """
    Returns metrics calculated from previous evaluation runs if stored.
    """
    metrics_file = "evaluation_results.json"
    if os.path.exists(metrics_file):
        with open(metrics_file, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "successRate": 0.0,
        "averageLatency": 0.0,
        "averageRetries": 0,
        "validJson": 0,
        "totalCases": 0,
        "error": "No evaluation has been run yet. Please run evaluation script first."
    }

# Mount static files at root (placed at the end to avoid capturing API routes)
app.mount("/", StaticFiles(directory="src/frontend", html=True), name="frontend")

# Create static directories
os.makedirs("src/frontend", exist_ok=True)

if __name__ == "__main__":
    import uvicorn
    import os
    port = int(os.getenv("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
