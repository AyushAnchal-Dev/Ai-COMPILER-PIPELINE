import os
import time
import hashlib
import json
import google.generativeai as genai
from dotenv import load_dotenv
from google.api_core.exceptions import ResourceExhausted, GoogleAPICallError

load_dotenv()

# Configure GenAI globally
gemini_key = os.getenv("GEMINI_API_KEY")
if gemini_key:
    genai.configure(api_key=gemini_key)

CACHE_FILE = "llm_cache.json"
EXHAUSTED_MODELS = set()

def get_cache_key(model_name: str, prompt: str, system_instruction: str = None) -> str:
    hash_obj = hashlib.sha256()
    hash_obj.update(model_name.encode('utf-8'))
    hash_obj.update(prompt.encode('utf-8'))
    if system_instruction:
        hash_obj.update(system_instruction.encode('utf-8'))
    return hash_obj.hexdigest()

def read_cache() -> dict:
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def write_cache(cache: dict):
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2)
    except Exception:
        pass

def call_gemini_with_retry(
    model_name: str,
    prompt: str,
    system_instruction: str = None,
    json_mode: bool = False
) -> str:
    """
    Calls Gemini model with file caching and automatic model rotation on 429/quota errors.
    """
    # 1. Check local file cache
    cache_key = get_cache_key(model_name, prompt, system_instruction)
    cache = read_cache()
    if cache_key in cache:
        return cache[cache_key]

    # Models list for rotation fallback
    fallback_models = [
        model_name,
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash-lite",
        "gemini-3-flash-preview",
    ]
    # Remove duplicates but keep order
    seen = set()
    models_to_try = []
    for m in fallback_models:
        if m not in seen:
            seen.add(m)
            models_to_try.append(m)

    # Filter out known exhausted models, unless all of them are exhausted
    active_models = [m for m in models_to_try if m not in EXHAUSTED_MODELS]
    if active_models:
        models_to_try = active_models
    else:
        # If all are marked exhausted, clear the set and try again
        EXHAUSTED_MODELS.clear()

    last_exception = None
    for attempt_model in models_to_try:
        max_retries = 3
        backoff = 2.0
        
        for attempt in range(max_retries):
            try:
                model = genai.GenerativeModel(
                    model_name=attempt_model,
                    system_instruction=system_instruction
                )
                
                generation_config = {}
                if json_mode:
                    generation_config["response_mime_type"] = "application/json"

                response = model.generate_content(
                    prompt,
                    generation_config=generation_config
                )
                
                response_text = response.text
                
                # Save successful response to cache under the ORIGINAL model_name so future lookups hit the cache
                cache = read_cache()
                cache[cache_key] = response_text
                write_cache(cache)
                
                return response_text

            except Exception as e:
                err_str = str(e).lower()
                is_rate_limit = "429" in err_str or "quota" in err_str or "exhausted" in err_str
                
                if is_rate_limit:
                    if attempt < max_retries - 1:
                        sleep_time = backoff * (1.5 ** attempt)
                        print(f"    [Rate Limited (429) on {attempt_model}] Retrying in {sleep_time:.1f}s...")
                        time.sleep(sleep_time)
                    else:
                        print(f"    [Quota Exhausted on {attempt_model}] Moving to next fallback model...")
                        EXHAUSTED_MODELS.add(attempt_model)
                        last_exception = e
                        break # Try next model
                else:
                    raise e
    
    # If all models failed, raise the last exception
    if last_exception:
        raise last_exception
    raise ValueError("All Gemini API models failed to generate content.")
