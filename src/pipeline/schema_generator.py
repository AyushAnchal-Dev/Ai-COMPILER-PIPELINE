import os
import json
import google.generativeai as genai
from dotenv import load_dotenv
from src.prompts.schema_prompt import (
    UI_GENERATION_PROMPT,
    DB_GENERATION_PROMPT,
    API_GENERATION_PROMPT,
    RULE_GENERATION_PROMPT
)
from src.models.app_schema import AppSchema, DatabaseModel, PageModel, ApiEndpointModel, BusinessRuleModel
from src.pipeline.intent_extractor import clean_json_response

load_dotenv()

# Configure Google Gemini
gemini_key = os.getenv("GEMINI_API_KEY")
if gemini_key:
    genai.configure(api_key=gemini_key)

def generate_ui_schema(design: dict, apis: list) -> list:
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    prompt = "Generate UI Page Schema JSON."
    sys_inst = UI_GENERATION_PROMPT.format(
        system_design=json.dumps(design, indent=2),
        available_apis=json.dumps(apis, indent=2)
    )
    from src.pipeline.llm_client import call_gemini_with_retry
    response_text = call_gemini_with_retry(
        model_name=model_name,
        prompt=prompt,
        system_instruction=sys_inst,
        json_mode=True
    )
    cleaned = clean_json_response(response_text)
    data = json.loads(cleaned)
    return data

def generate_db_schema(design: dict) -> dict:
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    prompt = "Generate Database Schema JSON."
    sys_inst = DB_GENERATION_PROMPT.format(
        system_design=json.dumps(design, indent=2)
    )
    from src.pipeline.llm_client import call_gemini_with_retry
    response_text = call_gemini_with_retry(
        model_name=model_name,
        prompt=prompt,
        system_instruction=sys_inst,
        json_mode=True
    )
    cleaned = clean_json_response(response_text)
    data = json.loads(cleaned)
    return data

def generate_api_schema(design: dict, db_schema: dict) -> list:
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    prompt = "Generate API Schema JSON."
    sys_inst = API_GENERATION_PROMPT.format(
        system_design=json.dumps(design, indent=2),
        db_schema=json.dumps(db_schema, indent=2)
    )
    from src.pipeline.llm_client import call_gemini_with_retry
    response_text = call_gemini_with_retry(
        model_name=model_name,
        prompt=prompt,
        system_instruction=sys_inst,
        json_mode=True
    )
    cleaned = clean_json_response(response_text)
    data = json.loads(cleaned)
    return data

def generate_rules_schema(design: dict, db_schema: dict) -> list:
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    prompt = "Generate Business Rules Schema JSON."
    sys_inst = RULE_GENERATION_PROMPT.format(
        system_design=json.dumps(design, indent=2),
        db_schema=json.dumps(db_schema, indent=2)
    )
    from src.pipeline.llm_client import call_gemini_with_retry
    response_text = call_gemini_with_retry(
        model_name=model_name,
        prompt=prompt,
        system_instruction=sys_inst,
        json_mode=True
    )
    cleaned = clean_json_response(response_text)
    data = json.loads(cleaned)
    return data

def postprocess_master_schema(master_data: dict, intent: dict, design: dict) -> dict:
    # 1. Enforce unique and cascade constraints on DB tables
    for table in master_data.get("database", {}).get("tables", []):
        t_name = table["name"].lower()
        for col in table.get("columns", []):
            c_name = col["name"].lower()
            # Set unique constraints
            if c_name in ["username", "sku", "email"]:
                col["unique"] = True
            # Set foreign key cascade rules
            if col.get("references"):
                if "on_delete" not in col or not col["on_delete"]:
                    col["on_delete"] = "CASCADE"
                if "on_update" not in col or not col["on_update"]:
                    col["on_update"] = "CASCADE"

    # 2. Dynamic CRUD generation
    apis = master_data.get("apis", [])
    existing_routes = {(api["path"].lower(), api["method"].upper()) for api in apis}
    roles = master_data.get("roles", ["admin", "user"])
    
    for table in master_data.get("database", {}).get("tables", []):
        t_name = table["name"].lower()
        if t_name in ["activities_log", "activity_logs", "audit_logs", "logs"]:
            continue
            
        routes_to_ensure = [
            (f"/api/{t_name}", "POST", f"Create a new {t_name}", [col["name"] for col in table["columns"]]),
            (f"/api/{t_name}", "GET", f"List all {t_name}", [col["name"] for col in table["columns"]]),
            (f"/api/{t_name}/{{id}}", "GET", f"Get a {t_name} by ID", [col["name"] for col in table["columns"]]),
            (f"/api/{t_name}/{{id}}", "PUT", f"Update a {t_name} by ID", [col["name"] for col in table["columns"]]),
            (f"/api/{t_name}/{{id}}", "DELETE", f"Delete a {t_name} by ID", ["id"])
        ]
        
        for path, method, desc, resp_fields in routes_to_ensure:
            route_key = (path.lower(), method.upper())
            norm_key = (path.replace("{id}", "*").replace(":id", "*").lower(), method.upper())
            
            has_matching = False
            for (ep_path, ep_method) in existing_routes:
                norm_ep = ep_path.replace("{id}", "*").replace(":id", "*").lower()
                if norm_ep == norm_key[0] and ep_method == norm_key[1]:
                    has_matching = True
                    break
                    
            if not has_matching:
                parameters = []
                if "{id}" in path or ":id" in path:
                    parameters.append({"name": "id", "type": "integer", "required": True})
                if method in ["POST", "PUT"]:
                    for col in table["columns"]:
                        if col["name"] != "id":
                            parameters.append({
                                "name": col["name"],
                                "type": "integer" if "INT" in col["type"].upper() else "boolean" if "BOOL" in col["type"].upper() else "string",
                                "required": not col.get("nullable", True)
                            })
                
                apis.append({
                    "path": path,
                    "method": method,
                    "description": desc,
                    "allowed_roles": roles.copy(),
                    "parameters": parameters,
                    "response_fields": resp_fields
                })
                existing_routes.add(route_key)

    # 3. Auth & Login endpoints and page injection
    features = [f.lower() for f in intent.get("features", [])]
    needs_auth = "auth" in features or "login" in features or any("login" in p.get("prompt", "").lower() for p in [intent]) or "auth" in [f.lower() for f in design.get("features", [])]
    
    if needs_auth:
        auth_routes = [
            ("/auth/login", "POST", "User login authentication", [{"name": "username", "type": "string", "required": True}, {"name": "password", "type": "string", "required": True}], ["token", "role", "username"]),
            ("/auth/logout", "POST", "User logout session destruction", [], ["message"]),
            ("/auth/me", "GET", "Get details of currently authenticated user", [], ["id", "username", "role"])
        ]
        for path, method, desc, params, resp in auth_routes:
            has_matching = False
            for ep in apis:
                if ep["path"].lower() == path and ep["method"].upper() == method:
                    has_matching = True
                    break
            if not has_matching:
                apis.append({
                    "path": path,
                    "method": method,
                    "description": desc,
                    "allowed_roles": roles.copy(),
                    "parameters": params,
                    "response_fields": resp
                })
                
        pages = master_data.get("pages", [])
        has_login_page = any(p["route"].lower() == "/login" for p in pages)
        if not has_login_page:
            pages.append({
                "id": "login_page",
                "title": "Login",
                "route": "/login",
                "components": [
                    {
                        "id": "login_form",
                        "type": "form",
                        "label": "Login Credentials Form",
                        "api_endpoint": "/auth/login",
                        "actions": ["submit"]
                    }
                ],
                "allowed_roles": []
            })

        permissions = master_data.get("permissions", [])
        if not permissions:
            for r in roles:
                for table in master_data.get("database", {}).get("tables", []):
                    t_name = table["name"].lower()
                    actions = ["read"]
                    if r.lower() == "admin":
                        actions = ["create", "read", "update", "delete"]
                    elif r.lower() in ["manager", "staff"]:
                        actions = ["create", "read", "update"]
                    permissions.append({
                        "role": r,
                        "resource": t_name,
                        "actions": actions
                    })
            master_data["permissions"] = permissions

    return master_data

def generate_master_schema(intent: dict, design: dict) -> dict:
    """
    Executes isolated generators and aggregates their output into the Master App Schema.
    """
    domain = intent.get("domain", "App")
    roles = intent.get("roles", ["admin", "user"])
    appName = f"{domain} Application"

    # 1. Database Schema
    database = generate_db_schema(design)

    # 2. API Schema
    apis = generate_api_schema(design, database)

    # 3. Business Rules
    businessRules = generate_rules_schema(design, database)

    # 4. UI Schema (binds to the generated APIs)
    pages = generate_ui_schema(design, apis)

    # Sanitize allowed_roles to only include defined global roles
    valid_roles_lower = {r.lower() for r in roles}
    for page in pages:
        page["allowed_roles"] = [r for r in page.get("allowed_roles", []) if r.lower() in valid_roles_lower]
    for api in apis:
        api["allowed_roles"] = [r for r in api.get("allowed_roles", []) if r.lower() in valid_roles_lower]

    master_data = {
        "appName": appName,
        "roles": roles,
        "pages": pages,
        "database": database,
        "apis": apis,
        "businessRules": businessRules
    }

    # Run postprocessor to guarantee CRUD, constraints, cascading, auth & login endpoints
    master_data = postprocess_master_schema(master_data, intent, design)

    return master_data
