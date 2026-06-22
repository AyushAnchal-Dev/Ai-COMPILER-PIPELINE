# AI Application Compiler Pipeline (Self-Healing Code Generation)

A production-ready, compiler-style application generation pipeline that translates natural language prompts into fully executable application schemas (covering UI layouts, Database tables, API endpoints, access roles, permissions, and business rules). 

The system operates like a traditional compiler, translating natural language representation into a validated, simulated, and self-healed intermediate schema representation.

---

## 🏗️ Pipeline Architecture & Flow

The compiler pipeline executes through **six deterministic and isolated stages**:

```mermaid
graph TD
    A[Natural Language Prompt] --> B[1. Intent Extractor]
    B -->|Structured Intent & Conflicts resolved| C[2. System Designer]
    B -->|Vague Prompt| Clarify[Clarification Object Response]
    C -->|Architectural Blueprint| D[3. Schema Generator]
    D -->|Postprocessed Master Schema| E[4. Validation Engine]
    E -->|Validation Errors| F[5. Targeted Repair Loop]
    F -->|Regenerate component & retry| E
    E -->|Valid Master Schema| G[6. Runtime Simulator]
    G -->|SQLite Compilation Errors| F
    G -->|Successful Simulation| H[Final Executable Schema JSON]
```

### The 6 Compilation Stages

1. **Intent Extraction (`intent_extractor.py`)**: Parses the prompt into features, roles, and domain. Detects vague prompts and returns structured clarification questions. Runs local and LLM-based conflict resolutions.
2. **System Design (`system_designer.py`)**: Maps intent to architectural blueprints containing database entities, relationship types (one_to_many, etc.), step-by-step user flows, and role permissions.
3. **Schema Generation (`schema_generator.py`)**: Generates UI page mockups, SQL database columns, API paths, and business rules. Postprocesses schemas to inject UNIQUE constraints, cascading rules, login pages/auth APIs, and complete CRUD endpoints.
4. **Validation Engine (`validator.py`)**: Checks constraints and cross-layer consistency (e.g. mapping page components to declared APIs, verifying response fields match database columns, checking that page roles overlap with API roles).
5. **Targeted Repair Loop (`repair_engine.py`)**: Self-healing system that isolates only the failing component (e.g., UI or APIs), feeds the exact validation/simulation error logs back to the LLM, and patches the schema in-place.
6. **Runtime Simulation (`runtime_simulator.py`)**: Creates an in-memory SQLite database, compiles the generated schemas to DDL, runs `CREATE TABLE` statements (testing FK and CASCADE compilation), registers API routes, validates parameters, and verifies routing permissions.

---

## 🔍 Solved Audit Findings & Features

We successfully solved the following gaps and requirements:

### 1. Conflict Detection & Resolution
* **ConflictResolver**: Added a static/regex-based and LLM-assisted class checking user prompts for logical contradictions (e.g., conflicting delete permissions, private data without auth, or circular dependency structures).
* **Logical Resolution**: Bypasses contradictions (e.g., enforcing ownership-based rules: users delete own files, admins delete all) and logs details in the top-level `conflictReport` field. Bails and requests clarification if conflicts are unresolvable.

### 2. Runtime Failure Handling
* **No False Passes**: The runtime simulator checks for unsupported column or parameter types (e.g., `binary` or `blob`), and captures SQLite compilation syntax/foreign key errors.
* **Self-Healing Integration**: If the simulator returns `valid: false`, the Repair Engine catches the failure, isolates the database or API sub-schema, performs a targeted regeneration (e.g. changing `binary` to `string`), and retries.

### 3. Detailed Reports & Metadata
The final master schema contains top-level audit keys to track generation metrics:
* `validationReport`: Details UI-API bindings, API-DB schema checks, and role consistency parameters.
* `repairReport`: Tracks repair attempts, regenerated components, and a list of specific errors fixed.
* `assumptions`: Dynamically documents assumptions made (e.g., JWT-based auth, local session tokens for private files when auth is omitted, SQLite primary key formats).
* `schemaVersion`: Hardcoded to `"1.0"`.
* `confidenceScore`: Dynamically calculated based on initial errors and repair attempts (minimum `0.5`, perfect run yields `1.0`).

### 4. Low Stock Alert Business Logic
* Enforced a strict instruction in `RULE_GENERATION_PROMPT` requiring any inventory/stock systems to include the validation rule:
  * `condition`: `inventory.quantity <= product.threshold_limit`
  * `action`: `create alert`

### 5. Enforced Auth & Login Pages
* If "login" or authentication features are requested, a schema postprocessor automatically injects:
  * **UI Page**: `/login` with a credential submission form.
  * **API Endpoints**: `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`.
  * **Role Matrix**: `permissions` mapping roles (admin, staff, user) to resource actions (create, read, update, delete).

### 6. Database Constraints & Complete CRUD
* **Database Cascades**: Injected `ON DELETE CASCADE` and `ON UPDATE CASCADE` to all table foreign keys.
* **Unique Constraints**: Automatically sets `UNIQUE` keys on columns like `username`, `sku`, and `email`.
* **Dynamic CRUD**: Ensures all core database tables have full API CRUD support (`POST`, `GET` list, `GET` detail, `PUT`, `DELETE`).

### 7. Structured Clarification Objects
* Vague prompts or unresolvable contradictions return a structured clarification object in both standard JSON and Server-Sent Event streams:
  ```json
  {
    "needed": true,
    "questions": [
      "What is the primary purpose?",
      "Who are the users?"
    ]
  }
  ```

---

## 🛠️ How Traces & Logs Work

For transparency and debugging, the system maintains detailed traces of execution:
1. **Cache Lookups**: All LLM calls are hashed based on prompt and system instruction. Successful generations are cached locally in `llm_cache.json` under their original model names.
2. **Targeted Repairs**: During generation, the server console prints real-time logs of validation failures and targeted repair instructions.
3. **SSE Progress Stream**: The frontend dashboard reads real-time stages, percentage bars, and repair logs directly from the `/api/generate/stream` Server-Sent Events endpoint.
4. **Simulator Output**: The simulator returns a detailed JSON object listing database tables compiled, API paths successfully registered, and any DDL execution trace logs.

---

## 🚀 Running & Verifying the Pipeline

### 1. Setup Environment
Add your Google Gemini API key to a `.env` file in the root directory:
```bash
GEMINI_API_KEY=AIzaSy...
GEMINI_MODEL=gemini-2.5-flash
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Run Test Suite
Run Pytest to check validation and database compilation units:
```bash
python -m pytest tests/ -v
```

### 4. Run Evaluation Metrics
Run the evaluation suite of 20 prompts (10 normal, 10 edge cases) to test self-healing success rates:
```bash
$env:PYTHONPATH="."
python src/evaluation/metrics.py
```
*Expected: 100% success rate on the evaluation dataset.*

### 5. Start Server
Run the FastAPI backend:
```bash
python main.py
```
Visit [http://127.0.0.1:8000](http://127.0.0.1:8000) to access the interactive compiler dashboard.

Live: https://ai-compiler-pipeline-lqxo.onrender.com
