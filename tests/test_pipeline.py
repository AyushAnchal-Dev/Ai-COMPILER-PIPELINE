import pytest
from src.models.app_schema import AppSchema, IntentModel, SystemDesignModel
from src.pipeline.validator import validate_master_schema
from src.pipeline.runtime_simulator import simulate_runtime
from src.pipeline.intent_extractor import clean_json_response

# 1. Unit Test: clean_json_response
def test_clean_json_response():
    raw_markdown = "```json\n{\n  \"appName\": \"Test\"\n}\n```"
    cleaned = clean_json_response(raw_markdown)
    assert cleaned == "{\n  \"appName\": \"Test\"\n}"

    raw_markdown_no_lang = "```\n{\n  \"appName\": \"Test\"\n}\n```"
    cleaned_no_lang = clean_json_response(raw_markdown_no_lang)
    assert cleaned_no_lang == "{\n  \"appName\": \"Test\"\n}"

    raw_clean = "{\"appName\": \"Test\"}"
    assert clean_json_response(raw_clean) == raw_clean

# 2. Unit Test: validator and Pydantic schema validation
def test_validator_structural_errors():
    # Intentionally missing required fields like roles, database, pages, apis
    invalid_data = {
        "appName": "Test Application",
    }
    res = validate_master_schema(invalid_data)
    assert res["valid"] is False
    assert len(res["errors"]) > 0
    assert any(err["layer"] == "Structure" for err in res["errors"])

# 3. Unit Test: Cross-Layer validation
def test_cross_layer_validation():
    valid_data = {
        "appName": "CRM App",
        "roles": ["admin", "user"],
        "pages": [
            {
                "id": "page_dashboard",
                "title": "Dashboard",
                "route": "/dashboard",
                "components": [
                    {
                        "id": "btn_add",
                        "type": "button",
                        "label": "Add Contact",
                        "api_endpoint": "/api/contacts"
                    }
                ],
                "allowed_roles": ["admin"]
            }
        ],
        "database": {
            "tables": [
                {
                    "name": "contacts",
                    "columns": [
                        {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                        {"name": "name", "type": "TEXT", "nullable": False}
                    ]
                }
            ]
        },
        "apis": [
            {
                "path": "/api/contacts",
                "method": "POST",
                "description": "Create contact",
                "allowed_roles": ["admin"],
                "parameters": [],
                "response_fields": ["id", "name"]
            }
        ],
        "businessRules": [
            {
                "id": "rule_name_req",
                "entity": "contacts",
                "rule_name": "Name Required",
                "condition": "name IS NOT NULL",
                "error_message": "Name is required"
            }
        ]
    }
    # Test valid schema
    res = validate_master_schema(valid_data)
    assert res["valid"] is True

    # Test mismatch: UI endpoint references nonexistent API
    mismatched_ui = valid_data.copy()
    mismatched_ui["pages"] = [
        {
            "id": "page_dashboard",
            "title": "Dashboard",
            "route": "/dashboard",
            "components": [
                {
                    "id": "btn_add",
                    "type": "button",
                    "label": "Add Contact",
                    "api_endpoint": "/api/nonexistent"  # Missing API!
                }
            ],
            "allowed_roles": ["admin"]
        }
    ]
    res_ui = validate_master_schema(mismatched_ui)
    assert res_ui["valid"] is False
    assert any("references API endpoint" in err["message"] for err in res_ui["errors"])

# 4. Unit Test: Runtime Simulator
def test_runtime_simulator_execution():
    valid_data = {
        "appName": "Test DB App",
        "roles": ["admin"],
        "pages": [],
        "database": {
            "tables": [
                {
                    "name": "users",
                    "columns": [
                        {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                        {"name": "email", "type": "TEXT", "nullable": False}
                    ]
                },
                {
                    "name": "posts",
                    "columns": [
                        {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                        {"name": "title", "type": "TEXT", "nullable": False},
                        {"name": "author_id", "type": "INTEGER", "nullable": False, "references": "users.id"}
                    ]
                }
            ]
        },
        "apis": [],
        "businessRules": []
    }
    
    # Run simulation
    sim = simulate_runtime(valid_data)
    assert sim["valid"] is True
    assert sim["databaseTables"] == 2
    assert len(sim["errors"]) == 0

    # Test SQL execution failure (e.g. referencing a non-existent table in SQLite foreign keys)
    invalid_relation_data = {
        "appName": "Test DB App",
        "roles": ["admin"],
        "pages": [],
        "database": {
            "tables": [
                {
                    "name": "posts",
                    "columns": [
                        {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                        {"name": "title", "type": "TEXT", "nullable": False},
                        {"name": "author_id", "type": "INTEGER", "nullable": False, "references": "nonexistent_table.id"}
                    ]
                }
            ]
        },
        "apis": [],
        "businessRules": []
    }
    sim_invalid = simulate_runtime(invalid_relation_data)
    assert sim_invalid["valid"] is False
    assert len(sim_invalid["errors"]) > 0
