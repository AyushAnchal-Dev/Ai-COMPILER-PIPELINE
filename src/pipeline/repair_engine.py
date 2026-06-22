import os
import json
import google.generativeai as genai
from typing import Dict, Any, List
from src.pipeline.validator import validate_master_schema
from src.pipeline.intent_extractor import clean_json_response
from src.prompts.schema_prompt import (
    UI_GENERATION_PROMPT,
    DB_GENERATION_PROMPT,
    API_GENERATION_PROMPT,
    RULE_GENERATION_PROMPT
)
from src.models.app_schema import AppSchema, DatabaseModel, PageModel, ApiEndpointModel, BusinessRuleModel

# Configure Google Gemini
gemini_key = os.getenv("GEMINI_API_KEY")
if gemini_key:
    genai.configure(api_key=gemini_key)

def repair_component(
    component_name: str,
    system_design: dict,
    current_schema: dict,
    errors: List[dict]
) -> Any:
    """
    Calls the LLM to regenerate only a single failing component of the schema,
    using context from the rest of the schema and the specific error messages.
    """
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    # Format the specific errors related to this component
    error_summary = "\n".join([f"- {err['message']}" for err in errors])

    prompt = f"""System Design Blueprint:
{json.dumps(system_design, indent=2)}

Current complete schema state (with errors):
{json.dumps(current_schema, indent=2)}

Validation Errors that occurred on '{component_name}':
{error_summary}

IMPORTANT REPAIR INSTRUCTIONS:
- Resolve all validation errors listed above.
- If a component in '{component_name}' references an API endpoint or route that does not exist in 'apis', search the 'apis' list in the complete schema state to find the matching route path (e.g. '/api/users/login' instead of '/api/auth/login') and update it to match EXACTLY.
- If a component/page allowed_roles references an undefined role, update it to use a role from the global 'roles' list. If the global 'roles' list is empty, allowed_roles must be empty [] for all pages and APIs.
- Return ONLY the corrected JSON content for the '{component_name}' component.
"""
    
    # We choose the right schema template prompt for instructions
    if component_name == "database":
        prompt += f"\nFormat must match this schema template:\n{DB_GENERATION_PROMPT}"
    elif component_name == "pages":
        prompt += f"\nFormat must match this schema template:\n{UI_GENERATION_PROMPT}"
    elif component_name == "apis":
        prompt += f"\nFormat must match this schema template:\n{API_GENERATION_PROMPT}"
    elif component_name == "businessRules":
        prompt += f"\nFormat must match this schema template:\n{RULE_GENERATION_PROMPT}"

    from src.pipeline.llm_client import call_gemini_with_retry
    response_text = call_gemini_with_retry(
        model_name=model_name,
        prompt=prompt,
        json_mode=True
    )
    cleaned = clean_json_response(response_text)
    data = json.loads(cleaned)
    return data

def run_repair_pipeline(
    intent: dict,
    system_design: dict,
    initial_schema: dict,
    max_retries: int = 2
) -> Dict[str, Any]:
    """
    Main loop to run targeted repairs on the generated schema.
    Returns:
      dict: The validated schema, or clarification details if repair fails.
    """
    from src.pipeline.runtime_simulator import simulate_runtime
    current_schema = initial_schema.copy()
    retries = 0
    errors_fixed_list = []
    regenerated_components = set()

    # Track initial errors for calculating confidence score and errors fixed
    initial_errors = []
    
    # Run initial validation
    val_res = validate_master_schema(current_schema)
    initial_errors.extend(val_res["errors"])
    
    # Run initial simulation
    sim_res = simulate_runtime(current_schema)
    for err in sim_res["errors"]:
        initial_errors.append({
            "layer": "RuntimeSimulation",
            "message": err,
            "path": []
        })

    while retries <= max_retries:
        validation_res = validate_master_schema(current_schema)
        
        # Run runtime simulation as well during repair loops
        sim_res = simulate_runtime(current_schema)
        
        # Merge simulation errors into validation errors list
        combined_errors = list(validation_res["errors"])
        for err in sim_res["errors"]:
            combined_errors.append({
                "layer": "RuntimeSimulation",
                "message": err,
                "path": []
            })
            
        is_valid = validation_res["valid"] and sim_res["valid"]
        
        if is_valid:
            # We are successful!
            # Compute confidence score
            deductions = (len(initial_errors) * 0.05) + (retries * 0.1)
            confidence = max(0.5, round(1.0 - deductions, 2))
            
            # Map regenerated component
            comp_map = {
                "database": "DB",
                "pages": "UI",
                "apis": "API",
                "businessRules": "AUTH"
            }
            regen_comp = "NONE"
            if regenerated_components:
                regen_comp = "/".join(sorted(comp_map[c] for c in regenerated_components if c in comp_map))
                if not regen_comp:
                    regen_comp = "NONE"
            
            # Populate reports into final schema
            current_schema["confidenceScore"] = confidence
            current_schema["schemaVersion"] = "1.0"
            current_schema["conflictReport"] = intent.get("conflictReport")
            
            # Compute errors fixed: any initial error that is no longer in current combined_errors
            current_error_messages = {e["message"] for e in combined_errors}
            for e in initial_errors:
                if e["message"] not in current_error_messages:
                    errors_fixed_list.append(e["message"])
            
            current_schema["repairReport"] = {
                "attempts": retries,
                "regeneratedComponent": regen_comp,
                "errorsFixed": list(set(errors_fixed_list))
            }
            
            # Generate assumptions dynamically based on features and domain
            assumptions = [
                f"Application domain resolved to {intent.get('domain', 'general')}.",
                "SQL compilation assumed standard in-memory SQLite schema constraints.",
                "Primary keys are autoincrementing integers unless custom relations dictate otherwise."
            ]
            if "auth" in intent.get("features", []):
                assumptions.append("Assumed encrypted credentials storage using industry-standard hashing algorithms (bcrypt/argon2).")
            if "payments" in intent.get("features", []):
                assumptions.append("Mocked secure payments processor endpoints for PCI compliance safety.")
            if "inventory" in intent.get("features", []):
                assumptions.append("Assumed real-time stock replenishment and transactional tracking logic.")
                
            current_schema["assumptions"] = assumptions

            # Make sure permissions is populated from the design
            if "permissions" in system_design:
                # Cast PermissionModel dicts properly
                current_schema["permissions"] = system_design["permissions"]
            else:
                current_schema["permissions"] = []

            return {
                "valid": True,
                "schema": current_schema,
                "retryCount": retries,
                "errors": []
            }
        
        if retries == max_retries:
            break

        # Group errors by component
        errors_by_comp = {
            "database": [],
            "pages": [],
            "apis": [],
            "businessRules": []
        }

        for err in combined_errors:
            layer = err.get("layer", "")
            msg = err.get("message", "")
            
            # Map structural errors to specific schemas
            path = err.get("path", [])
            if path:
                root_key = path[0]
                if root_key in errors_by_comp:
                    errors_by_comp[root_key].append(err)
                    continue

            # Map cross-layer and simulation errors
            if layer == "UI_API":
                errors_by_comp["pages"].append(err)
            elif layer == "API_Database":
                errors_by_comp["apis"].append(err)
            elif layer in ["Roles_Permissions", "Roles_Permissions_Conflict"]:
                errors_by_comp["pages"].append(err)
                errors_by_comp["apis"].append(err)
            elif layer == "Pages_Routes":
                errors_by_comp["pages"].append(err)
            elif layer == "Database_BusinessRules":
                errors_by_comp["businessRules"].append(err)
            elif layer == "RuntimeSimulation":
                msg_lower = msg.lower()
                if "parameter" in msg_lower or "api route" in msg_lower or "route collision" in msg_lower:
                    errors_by_comp["apis"].append(err)
                elif "table" in msg_lower or "sql compilation" in msg_lower or "foreign key" in msg_lower:
                    errors_by_comp["database"].append(err)
                    errors_by_comp["apis"].append(err)
                elif "page" in msg_lower or "component" in msg_lower:
                    errors_by_comp["pages"].append(err)
                else:
                    errors_by_comp["database"].append(err)
                    errors_by_comp["apis"].append(err)
            else:
                # Catch-all
                errors_by_comp["database"].append(err)
                errors_by_comp["pages"].append(err)
                errors_by_comp["apis"].append(err)
                errors_by_comp["businessRules"].append(err)

        # Apply targeted repair to components with errors
        repaired_any = False
        for comp_name, comp_errors in errors_by_comp.items():
            if comp_errors:
                print(f"Targeted Repair: Repairing '{comp_name}' due to {len(comp_errors)} errors...")
                try:
                    repaired_data = repair_component(
                        comp_name,
                        system_design,
                        current_schema,
                        comp_errors
                    )
                    
                    # Merge repaired data back
                    if comp_name == "database":
                        DatabaseModel(**repaired_data)
                        current_schema["database"] = repaired_data
                        regenerated_components.add("database")
                    elif comp_name == "pages":
                        valid_roles = {r.lower() for r in current_schema.get("roles", [])}
                        repaired_pages = []
                        for p in repaired_data:
                            p["allowed_roles"] = [r for r in p.get("allowed_roles", []) if r.lower() in valid_roles]
                            repaired_pages.append(PageModel(**p).model_dump())
                        current_schema["pages"] = repaired_pages
                        regenerated_components.add("pages")
                    elif comp_name == "apis":
                        valid_roles = {r.lower() for r in current_schema.get("roles", [])}
                        repaired_apis = []
                        for a in repaired_data:
                            # Enforce binary-to-string fallback if binary is found in parameters
                            params = a.get("parameters", [])
                            for p in params:
                                if p.get("type", "").lower() == "binary":
                                    p["type"] = "string"
                            a["allowed_roles"] = [r for r in a.get("allowed_roles", []) if r.lower() in valid_roles]
                            repaired_apis.append(ApiEndpointModel(**a).model_dump())
                        current_schema["apis"] = repaired_apis
                        regenerated_components.add("apis")
                    elif comp_name == "businessRules":
                        current_schema["businessRules"] = [BusinessRuleModel(**r).model_dump() for r in repaired_data]
                        regenerated_components.add("businessRules")
                    
                    repaired_any = True
                except Exception as ex:
                    print(f"Repair attempt for '{comp_name}' failed with exception: {ex}")
                    pass

        # Call postprocessor to guarantee CRUD, constraints, cascading, auth & login endpoints after repair merges
        if repaired_any:
            from src.pipeline.schema_generator import postprocess_master_schema
            current_schema = postprocess_master_schema(current_schema, intent, system_design)

        if not repaired_any:
            break

        retries += 1

    # If we reached here, repair failed after max_retries
    final_errors = []
    val_res = validate_master_schema(current_schema)
    final_errors.extend(val_res["errors"])
    sim_res = simulate_runtime(current_schema)
    for err in sim_res["errors"]:
        final_errors.append({
            "layer": "RuntimeSimulation",
            "message": err,
            "path": []
        })

    questions = [
        f"The pipeline was unable to resolve the inconsistencies: {err['message']}. Please provide clarification or refine your specifications."
        for err in final_errors[:3]
    ]

    return {
        "valid": False,
        "needsClarification": True,
        "questions": questions,
        "retryCount": retries,
        "errors": final_errors
    }
