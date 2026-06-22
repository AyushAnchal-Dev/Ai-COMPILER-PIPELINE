import os
import json
import re
import google.generativeai as genai
from dotenv import load_dotenv
from src.prompts.intent_prompt import INTENT_SYSTEM_PROMPT
from src.models.app_schema import IntentModel

load_dotenv()

# Configure Google Gemini
gemini_key = os.getenv("GEMINI_API_KEY")
if gemini_key:
    genai.configure(api_key=gemini_key)

def clean_json_response(text: str) -> str:
    # Remove markdown formatting
    match = re.search(r"```json\s*(.*?)\s*```", text, re.DOTALL)
    if match:
        text = match.group(1).strip()
    else:
        match_any = re.search(r"```\s*(.*?)\s*```", text, re.DOTALL)
        if match_any:
            text = match_any.group(1).strip()
    
    # Strip any text outside the first and last brace/bracket
    first_brace = text.find('{')
    first_bracket = text.find('[')
    
    start_idx = -1
    end_char = ''
    if first_brace != -1 and (first_bracket == -1 or first_brace < first_bracket):
        start_idx = first_brace
        end_char = '}'
    elif first_bracket != -1:
        start_idx = first_bracket
        end_char = ']'
        
    if start_idx != -1:
        end_idx = text.rfind(end_char)
        if end_idx != -1 and end_idx > start_idx:
            text = text[start_idx:end_idx + 1]
            
    return text.strip()

class ConflictResolver:
    @staticmethod
    def detect_conflicts(prompt: str) -> dict:
        prompt_lower = prompt.lower()
        conflicts = []
        resolution = None
        should_clarify = False

        # 1. Contradictory delete privileges
        if "delete" in prompt_lower:
            if "only admin" in prompt_lower and ("guest" in prompt_lower or "everyone" in prompt_lower or "all users" in prompt_lower or "any user" in prompt_lower):
                conflicts.append("Contradictory delete privileges: Only admins can delete but guest/everyone has delete access.")
                resolution = "Resolved permission conflict: Restricted delete actions to admins only, but allowed users to delete their own created entries."
            elif "user" in prompt_lower and "admin" in prompt_lower and "delete" in prompt_lower and "only" in prompt_lower:
                conflicts.append("Contradictory authorization: Conflicting delete role requirements.")
                resolution = "Resolved by enforcing ownership-based access control: regular users can delete their own files; admins have full delete privileges."

        # 2. Privacy vs auth omitting
        if "private" in prompt_lower or "secure" in prompt_lower:
            if "no login" in prompt_lower or "omit" in prompt_lower or "without login" in prompt_lower or "everyone is a guest" in prompt_lower:
                conflicts.append("Authentication contradiction: App requires private/secure notes, but login and authentication are omitted.")
                resolution = "Resolved privacy/authentication conflict: Since login is omitted and everyone is a guest, private data will be stored in local session storage and identified by a unique client-side token instead of server-side accounts."

        # 3. Circular dependency
        if "cannot exist without" in prompt_lower or "circular" in prompt_lower:
            conflicts.append("Circular dependency: Entities require each other during creation.")
            resolution = "Resolved circular dependency: Allowed nullable foreign keys during initial creation; database constraints will be checked transactionally."

        has_conflict = len(conflicts) > 0
        return {
            "has_conflict": has_conflict,
            "conflicts": conflicts,
            "resolution": resolution,
            "should_clarify": should_clarify
        }

def extract_intent(user_prompt: str) -> dict:
    """
    Parses user prompt into an intent dict.
    Returns:
      dict: { "needsClarification": bool, "questions": [...], "clarification": {...}, ... }
    """
    if not gemini_key:
        raise ValueError("GEMINI_API_KEY environment variable is not set.")

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    prompt = f"Extract intent for user prompt: '{user_prompt}'\nReturn ONLY the JSON structure."
    
    from src.pipeline.llm_client import call_gemini_with_retry
    response_text = call_gemini_with_retry(
        model_name=model_name,
        prompt=prompt,
        system_instruction=INTENT_SYSTEM_PROMPT
    )
    
    cleaned_text = clean_json_response(response_text)
    try:
        data = json.loads(cleaned_text)
    except json.JSONDecodeError as e:
        # Fallback repair or re-throw
        raise ValueError(f"Failed to parse JSON response from LLM: {cleaned_text}") from e

    # Validate schema if not needsClarification
    if not data.get("needsClarification", False):
        # Validate structure matches IntentModel
        validated = IntentModel(**data)
        
        # Run local conflict resolver
        local_conflict = ConflictResolver.detect_conflicts(user_prompt)
        resolved_report = data.get("conflictReport") or local_conflict.get("resolution")
        
        return {
            "needsClarification": False,
            "clarification": {
                "needed": False,
                "questions": []
            },
            "domain": validated.domain,
            "features": validated.features,
            "roles": validated.roles,
            "conflictReport": resolved_report
        }
    else:
        questions = data.get("questions", ["Could you provide more details about the app?"])
        return {
            "needsClarification": True,
            "clarification": {
                "needed": True,
                "questions": questions
            },
            "questions": questions
        }
