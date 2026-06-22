import sqlite3
from typing import Dict, Any, List

def simulate_runtime(schema: Dict[str, Any]) -> Dict[str, Any]:
    """
    Executes the generated configuration by building an in-memory SQLite database,
    registering routes and pages, and testing permissions.
    """
    errors = []
    database_tables_count = 0
    routes_registered_count = 0
    pages_registered_count = 0

    # 1. Database Simulation
    db_conn = sqlite3.connect(":memory:")
    db_cursor = db_conn.cursor()
    db_cursor.execute("PRAGMA foreign_keys = ON;")

    # First, let's create the tables
    tables = schema.get("database", {}).get("tables", [])
    created_tables = set()

    # Sort tables to create referenced tables first if possible, or just attempt and handle references
    # To handle circular or complex references, we do multiple passes or compile them
    for pass_num in range(3): # up to 3 passes to resolve order-of-creation dependencies
        for table in tables:
            t_name = table["name"]
            if t_name in created_tables:
                continue

            sql_cols = []
            can_create = True
            for col in table["columns"]:
                # Check for unsupported database types (e.g. binary, blob)
                col_type = col["type"].upper()
                SUPPORTED_DB_TYPES = {"TEXT", "INTEGER", "REAL", "BOOLEAN", "TIMESTAMP", "VARCHAR", "DATE", "DATETIME", "NUMERIC"}
                is_supported = any(t in col_type for t in SUPPORTED_DB_TYPES)
                if "BINARY" in col_type or "BLOB" in col_type or not is_supported:
                    errors.append(f"Database Table '{t_name}' column '{col['name']}' uses unsupported type '{col['type']}'. Only standard SQL types are supported.")
                    can_create = False
                    break

                col_def = f'"{col["name"]}" {col["type"]}'
                if col.get("primary_key", False):
                    col_def += " PRIMARY KEY"
                if not col.get("nullable", True):
                    col_def += " NOT NULL"
                if col.get("unique", False):
                    col_def += " UNIQUE"
                if col.get("references"):
                    ref_table = col["references"].split(".")[0]
                    # Check if referenced table exists in the database schema
                    all_schema_tables = {t["name"] for t in tables}
                    if ref_table not in all_schema_tables:
                        errors.append(f"Foreign Key Error: Column '{col['name']}' in table '{t_name}' references table '{ref_table}' which does not exist in the schema.")
                        can_create = False
                        break
                    # If reference table exists in schema but hasn't been created yet, try in a later pass
                    if ref_table not in created_tables and pass_num < 2:
                        can_create = False
                        break
                    ref_col = col["references"].split(".")[1]
                    col_def += f' REFERENCES "{ref_table}"("{ref_col}")'
                    
                    # On delete / update cascade constraints
                    on_del = col.get("on_delete", "CASCADE").upper()
                    on_upd = col.get("on_update", "CASCADE").upper()
                    col_def += f" ON DELETE {on_del} ON UPDATE {on_upd}"

                sql_cols.append(col_def)

            if not can_create:
                continue

            create_sql = f'CREATE TABLE "{t_name}" (\n  ' + ",\n  ".join(sql_cols) + "\n);"
            try:
                db_cursor.execute(create_sql)
                created_tables.add(t_name)
                database_tables_count += 1
            except sqlite3.OperationalError as ex:
                errors.append(f"SQL Compilation Error for table '{t_name}': {ex}\nSQL Statement:\n{create_sql}")

    # Report any tables that could not be created at all due to circular or missing references
    for table in tables:
        t_name = table["name"]
        if t_name not in created_tables:
            errors.append(f"Database Table Creation Failed: Table '{t_name}' could not be created due to unresolved relations.")

    # 2. API Routes Simulation & Contracts
    apis = schema.get("apis", [])
    registered_apis = {}
    for api in apis:
        path = api["path"].lower()
        method = api["method"].upper()
        route_key = (path, method)

        if route_key in registered_apis:
            errors.append(f"Route Collision Error: API route '{method} {path}' is registered multiple times.")
        else:
            registered_apis[route_key] = api
            routes_registered_count += 1

        # Simulate parameter validation contract
        params = api.get("parameters", [])
        for param in params:
            p_name = param.get("name")
            p_type = param.get("type")
            if p_type not in ["string", "integer", "boolean", "number"]:
                errors.append(f"API Route '{method} {path}' parameter '{p_name}' uses unsupported type '{p_type}'.")

    # 3. Pages Simulation & Role Permission Access Check
    pages = schema.get("pages", [])
    registered_pages = {}
    roles = set(schema.get("roles", []))

    for page in pages:
        route = page["route"].lower()
        if route in registered_pages:
            errors.append(f"Page Route Collision Error: Page route '{route}' registered on multiple pages: '{page['id']}' and '{registered_pages[route]}'.")
        else:
            registered_pages[route] = page["id"]
            pages_registered_count += 1

        # Verify page allowed roles map to global app roles
        allowed = page.get("allowed_roles", [])
        for role in allowed:
            if role not in roles:
                errors.append(f"Security Configuration Error: Page '{page['id']}' references undefined role '{role}'.")

        # Simulate rendering components and checking their API bindings
        for comp in page.get("components", []):
            if comp.get("api_endpoint"):
                api_path = comp["api_endpoint"].lower()
                # Find if there is at least one GET/POST API route matching this path
                found = False
                for (path, method) in registered_apis:
                    if path == api_path:
                        found = True
                        break
                if not found:
                    errors.append(f"Component Binding Error: Component '{comp['id']}' on page '{page['id']}' binds to missing API path '{api_path}'.")

    db_conn.close()

    return {
        "pagesGenerated": pages_registered_count,
        "routesGenerated": routes_registered_count,
        "databaseTables": database_tables_count,
        "errors": errors,
        "valid": len(errors) == 0
    }
