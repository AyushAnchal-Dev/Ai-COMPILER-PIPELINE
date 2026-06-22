from typing import Dict, Any, List
from src.models.app_schema import AppSchema

class ValidationError(Exception):
    def __init__(self, errors: List[Dict[str, Any]]):
        self.errors = errors
        super().__init__(f"Validation failed with {len(errors)} errors.")

def validate_master_schema(schema_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validates structural validity using Pydantic, and performs cross-layer validation.
    Returns:
      dict: {"valid": bool, "errors": list}
    """
    errors = []

    # 1. Structural validation using Pydantic
    try:
        app = AppSchema(**schema_data)
    except Exception as e:
        # Convert Pydantic error into machine-readable format
        pydantic_errors = []
        if hasattr(e, "errors"):
            for err in e.errors():
                pydantic_errors.append({
                    "layer": "Structure",
                    "message": f"Field '{'.'.join(str(loc) for loc in err['loc'])}': {err['msg']}",
                    "path": list(err['loc'])
                })
        else:
            pydantic_errors.append({
                "layer": "Structure",
                "message": str(e),
                "path": []
            })
        return {"valid": False, "errors": pydantic_errors}

    # 2. Cross-Layer Verification

    # Prepare index of database tables
    db_tables = {table.name.lower(): table for table in app.database.tables}
    
    # Prepare index of API paths & methods
    # API endpoints are keyed by (path, method)
    api_endpoints = {(api.path.lower(), api.method.upper()): api for api in app.apis}

    # A helper to extract table name from api path
    # e.g., /api/contacts -> contacts, /api/users/login -> users
    def infer_table_from_path(path: str) -> str:
        ACTION_VERBS = {
            "generate", "submit", "cancel", "approve", "reject", "confirm", 
            "process", "validate", "login", "register", "logout", "search", 
            "import", "export", "upload", "download"
        }
        # Strip path parameters, action verbs, and 'api' prefix
        parts = [p for p in path.lower().split("/") if p and not (p.startswith("{") or p.startswith(":") or p.isdigit() or p in ACTION_VERBS or p == "api")]
        if not parts:
            return ""
            
        # Try right-to-left
        # Also try compound name: if parts are ['api', 'carts', 'items'], try 'cart_items' or 'carts_items'
        for i in range(len(parts) - 1, -1, -1):
            part = parts[i]
            
            # Helper to check a candidate name against db_tables (with singular/plural/prefix support)
            def check_candidate(name: str) -> str:
                name = name.replace("-", "_")
                if name in db_tables:
                    return name
                if f"{name}s" in db_tables:
                    return f"{name}s"
                if name.endswith("y") and f"{name[:-1]}ies" in db_tables:
                    return f"{name[:-1]}ies"
                if name.endswith("s") and name[:-1] in db_tables:
                    return name[:-1]
                if name.endswith("ies") and f"{name[:-3]}y" in db_tables:
                    return f"{name[:-3]}y"
                
                # Prefix matching (e.g. inventory -> inventory_item)
                for t in db_tables:
                    if t.startswith(f"{name}_"):
                        return t
                return ""
                
            # Check compound first: if there is a parent part, check parent_part + part
            if i > 0:
                parent = parts[i-1]
                # normalize parent to singular if it ends with 's' to make e.g. cart_items instead of carts_items
                parent_norm = parent[:-1] if parent.endswith("s") and not parent.endswith("ss") else parent
                compound = f"{parent_norm}_{part}"
                res = check_candidate(compound)
                if res:
                    return res
                # also try raw parent
                compound_raw = f"{parent}_{part}"
                res = check_candidate(compound_raw)
                if res:
                    return res

            # Check direct part
            res = check_candidate(part)
            if res == "auth" or part == "auth":
                if "users" in db_tables:
                    return "users"
                if "accounts" in db_tables:
                    return "accounts"
            if res == "payroll" or part == "payroll":
                if "salary_slip" in db_tables:
                    return "salary_slip"
                if "salary_slips" in db_tables:
                    return "salary_slips"
            if res:
                return res
                
        # Fallback to the last part if nothing matches
        return parts[-1]

    def normalize_path(path: str) -> str:
        p = path.lower().strip("/")
        segments = p.split("/")
        norm_segments = []
        for s in segments:
            if s.startswith("{") or s.startswith(":") or s.isdigit():
                norm_segments.append("*")
            else:
                norm_segments.append(s)
        return "/" + "/".join(norm_segments)

    def paths_match(ui_path: str, api_path: str) -> bool:
        ui_norm = normalize_path(ui_path).strip("/")
        api_norm = normalize_path(api_path).strip("/")
        
        if ui_norm == api_norm:
            return True
            
        ui_parts = ui_norm.split("/")
        api_parts = api_norm.split("/")
        if len(ui_parts) == len(api_parts):
            match = True
            for u, a in zip(ui_parts, api_parts):
                if u == a or u == "*" or a == "*":
                    continue
                u_norm = u[:-1] if u.endswith("s") and not u.endswith("ss") else u
                a_norm = a[:-1] if a.endswith("s") and not a.endswith("ss") else a
                if u_norm != a_norm:
                    match = False
                    break
            if match:
                return True
        return False

    # --- UI ↔️ API Verification ---
    for page in app.pages:
        for comp in page.components:
            if comp.api_endpoint:
                endpoint_path = comp.api_endpoint.lower()
                matching_apis = [api for (path, method), api in api_endpoints.items() if paths_match(path, endpoint_path)]
                if not matching_apis:
                    errors.append({
                        "layer": "UI_API",
                        "message": f"Page component '{comp.id}' on page '{page.id}' references API endpoint '{comp.api_endpoint}' which does not exist.",
                        "page": page.id,
                        "component": comp.id,
                        "api_endpoint": comp.api_endpoint
                    })

    # --- API ↔️ Database Verification ---
    for api in app.apis:
        if api.path.lower().startswith("/auth") or api.path.lower().startswith("/api/auth"):
            continue
        inferred_table = infer_table_from_path(api.path)
        if inferred_table not in db_tables:
            errors.append({
                "layer": "API_Database",
                "message": f"API endpoint '{api.method} {api.path}' references entity/table '{inferred_table}' which does not exist in the database.",
                "path": api.path,
                "method": api.method,
                "inferred_table": inferred_table
            })
        else:
            # Check response fields if they exist as columns
            table = db_tables[inferred_table]
            col_names = {col.name.lower() for col in table.columns}
            for field in api.response_fields:
                # ignore standard id field if not present but implied, or check strictly
                if field.lower() not in col_names and field.lower() != "id":
                    errors.append({
                        "layer": "API_Database",
                        "message": f"API endpoint '{api.method} {api.path}' response field '{field}' does not exist as a column in table '{table.name}'.",
                        "path": api.path,
                        "table": table.name,
                        "field": field
                    })

    # --- Roles ↔️ Permissions Verification ---
    app_roles_set = {role.lower() for role in app.roles}
    for page in app.pages:
        for role in page.allowed_roles:
            if role.lower() not in app_roles_set:
                errors.append({
                    "layer": "Roles_Permissions",
                    "message": f"Page '{page.id}' lists allowed role '{role}' which is not defined in the application roles list.",
                    "page": page.id,
                    "role": role
                })

    for api in app.apis:
        for role in api.allowed_roles:
            if role.lower() not in app_roles_set:
                errors.append({
                    "layer": "Roles_Permissions",
                    "message": f"API '{api.method} {api.path}' lists allowed role '{role}' which is not defined in the application roles list.",
                    "path": api.path,
                    "role": role
                })

    # --- Page Component API Roles Conflict Verification ---
    for page in app.pages:
        page_roles = {r.lower() for r in page.allowed_roles}
        for comp in page.components:
            if comp.api_endpoint:
                endpoint_path = comp.api_endpoint.lower()
                matching_apis = [a_api for (path, method), a_api in api_endpoints.items() if paths_match(path, endpoint_path)]
                if page_roles and matching_apis:
                    has_intersecting_api = False
                    for api in matching_apis:
                        api_roles = {r.lower() for r in api.allowed_roles}
                        if not api_roles or page_roles.intersection(api_roles):
                            has_intersecting_api = True
                            break
                    if not has_intersecting_api:
                        errors.append({
                            "layer": "Roles_Permissions_Conflict",
                            "message": f"Conflict: Page '{page.id}' allows roles {list(page.allowed_roles)}, but none of the matching APIs on '{comp.api_endpoint}' allow these roles.",
                            "page": page.id,
                            "component": comp.id,
                            "api_endpoint": comp.api_endpoint
                        })

    # --- Pages ↔️ Routes Verification ---
    routes_seen = {}
    for page in app.pages:
        if page.route in routes_seen:
            errors.append({
                "layer": "Pages_Routes",
                "message": f"Duplicate page route '{page.route}' found in pages '{page.id}' and '{routes_seen[page.route]}'.",
                "route": page.route,
                "pages": [page.id, routes_seen[page.route]]
            })
        else:
            routes_seen[page.route] = page.id

    # --- Database ↔️ Business Rules Verification ---
    for rule in app.businessRules:
        entity_name = rule.entity.lower()
        if entity_name not in db_tables:
            errors.append({
                "layer": "Database_BusinessRules",
                "message": f"Business rule '{rule.id}' references table '{rule.entity}' which does not exist in the database.",
                "rule_id": rule.id,
                "entity": rule.entity
            })

    # Populate validationReport
    uiApi_ok = not any(err.get("layer") in ["UI_API"] for err in errors)
    apiDb_ok = not any(err.get("layer") in ["API_Database"] for err in errors)
    authConsistency_ok = not any(err.get("layer") in ["Roles_Permissions", "Roles_Permissions_Conflict"] for err in errors)
    
    details = []
    if uiApi_ok:
        details.append("UI-to-API bindings checked successfully.")
    else:
        details.append("UI-to-API bindings contain mismatch errors.")
    if apiDb_ok:
        details.append("API-to-Database schema checks passed.")
    else:
        details.append("API-to-Database schema mismatches found.")
    if authConsistency_ok:
        details.append("Authorization role consistency verified.")
    else:
        details.append("Role configuration conflicts detected.")

    schema_data["validationReport"] = {
        "uiApi": uiApi_ok,
        "apiDb": apiDb_ok,
        "authConsistency": authConsistency_ok,
        "details": details
    }

    return {
        "valid": len(errors) == 0,
        "errors": errors
    }
