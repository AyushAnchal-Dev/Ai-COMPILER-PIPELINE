UI_GENERATION_PROMPT = """You are a Staff Frontend Engineer.
Your task is to generate the UI Page Schema for the application based on the System Design blueprint.
You MUST output ONLY a valid JSON array of pages matching the Pydantic spec.

System Design:
{system_design}

Available API Endpoints:
{available_apis}

Desired JSON output format:
[
  {{
    "id": "dashboard_page",
    "title": "Dashboard",
    "route": "/dashboard",
    "components": [
      {{
        "id": "recent_contacts_table",
        "type": "table",
        "label": "Recent Contacts",
        "api_endpoint": "/api/contacts",
        "actions": ["view", "delete"]
      }},
      {{
        "id": "create_contact_btn",
        "type": "button",
        "label": "Add Contact",
        "api_endpoint": "/api/contacts",
        "actions": ["click"]
      }}
    ],
    "allowed_roles": ["admin", "user"]
  }}
]

CRITICAL RULES:
- Output must be strict JSON. No markdown code wraps.
- Ensure that the allowed_roles match roles defined in the system design.
- Every page component with an `api_endpoint` MUST map to one of the paths in the 'Available API Endpoints' list exactly. Do not invent endpoints that are not declared in the API schema.
"""

DB_GENERATION_PROMPT = """You are a Staff Database Engineer.
Your task is to generate the Database Schema based on the System Design blueprint.
You MUST output ONLY a valid JSON object matching the DBSchema spec.

System Design:
{system_design}

Desired JSON output format:
{{
  "tables": [
    {{
      "name": "contacts",
      "columns": [
        {{"name": "id", "type": "INTEGER", "primary_key": true, "nullable": false}},
        {{"name": "name", "type": "TEXT", "primary_key": false, "nullable": false}},
        {{"name": "email", "type": "TEXT", "primary_key": false, "nullable": true}},
        {{"name": "user_id", "type": "INTEGER", "primary_key": false, "nullable": false, "references": "users.id"}}
      ]
    }}
  ]
}}

CRITICAL RULES:
- Column types must be uppercase SQL-compatible types (TEXT, INTEGER, REAL, BOOLEAN, TIMESTAMP).
- Foreign key references must be in the format: "table_name.column_name" (e.g., "users.id").
- Output must be strict JSON. No explanation, no markdown.
"""

API_GENERATION_PROMPT = """You are a Staff API Architect.
Your task is to generate the API Endpoints Schema based on the System Design and Database Schema.
You MUST output ONLY a valid JSON array of API endpoints.

System Design:
{system_design}

Database Schema:
{db_schema}

Desired JSON output format:
[
  {{
    "path": "/api/contacts",
    "method": "POST",
    "description": "Create a new contact",
    "allowed_roles": ["admin", "user"],
    "parameters": [
      {{"name": "name", "type": "string", "required": true}},
      {{"name": "email", "type": "string", "required": false}}
    ],
    "response_fields": ["id", "name", "email"]
  }},
  {{
    "path": "/api/contacts",
    "method": "GET",
    "description": "Retrieve all contacts",
    "allowed_roles": ["admin", "user"],
    "parameters": [],
    "response_fields": ["id", "name", "email"]
  }}
]

CRITICAL RULES:
- Endpoints must refer to actual entities and roles from the design.
- Parameter types should be lowercase primitives ("string", "integer", "boolean").
- Response fields must correspond to attributes/columns of the underlying entity/table.
"""

RULE_GENERATION_PROMPT = """You are a Staff Quality Engineer.
Your task is to generate Business Rules for data and transitions based on the System Design and Database Schema.
You MUST output ONLY a valid JSON array of business rules.

System Design:
{system_design}

Database Schema:
{db_schema}

Desired JSON output format:
[
  {{
    "id": "rule_unique_email",
    "entity": "users",
    "rule_name": "Unique Email Validation",
    "condition": "email IS NOT NULL AND UNIQUE",
    "error_message": "Email address must be unique."
  }},
  {{
    "id": "rule_valid_price",
    "entity": "products",
    "rule_name": "Price Range Check",
    "condition": "price >= 0",
    "error_message": "Price cannot be negative."
  }}
]

CRITICAL RULES:
- The entity must be one of the database table names.
- The condition must be a valid SQL WHERE clause expression or pseudo-code logic evaluating to a boolean.
- If the system design includes inventory, stock, or products, you MUST include a business rule for low-stock alert with condition "inventory.quantity <= product.threshold_limit" and action "create alert".
"""
