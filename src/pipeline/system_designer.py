import os
import json
import google.generativeai as genai
from dotenv import load_dotenv
from src.prompts.design_prompt import DESIGN_SYSTEM_PROMPT
from src.models.app_schema import SystemDesignModel
from src.pipeline.intent_extractor import clean_json_response

load_dotenv()

# Configure Google Gemini
gemini_key = os.getenv("GEMINI_API_KEY")
if gemini_key:
    genai.configure(api_key=gemini_key)

def design_system(intent: dict) -> dict:
    """
    Translates intent into system design blueprint.
    """
    if not gemini_key:
        raise ValueError("GEMINI_API_KEY is not set.")

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    prompt = f"Intent Blueprint:\n{json.dumps(intent, indent=2)}\n\nGenerate the complete architectural blueprint JSON."
    
    from src.pipeline.llm_client import call_gemini_with_retry
    response_text = call_gemini_with_retry(
        model_name=model_name,
        prompt=prompt,
        system_instruction=DESIGN_SYSTEM_PROMPT
    )
    
    cleaned_text = clean_json_response(response_text)
    try:
        data = json.loads(cleaned_text)
        # Validate against Pydantic schema
        validated = SystemDesignModel(**data)
        return validated.model_dump(by_alias=True)
    except Exception as e:
        raise ValueError(f"Failed to design system: {cleaned_text}") from e
