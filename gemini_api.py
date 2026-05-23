import google.generativeai as genai
import json
import os

# Initialize client
genai.configure(api_key=os.environ.get("GEMINI_API_KEY"))
model = genai.GenerativeModel('gemini-1.5-flash')

def categorize_emails_with_gemini(emails):
    """
    Categorize emails using Gemini AI.
    - General: Related to transport, ADP portal, townhall, or devcon.
    - Project: Related to project management, UI planning, core planning, bug reports, or production incidents.
    """
    if not emails:
        return {"General": [], "Project": []}

    prompt = f"""Categorize the following emails into 'General' or 'Project' categories.

Definitions:
- General: Emails related to transport, adp portal, townhall, or devcon.
- Project: Emails related to project management, UI planning, core planning, bug reports, or production incidents.

Emails:
{json.dumps([{'from': e.get('from'), 'subject': e.get('subject'), 'snippet': e.get('snippet')} for e in emails], indent=2)}

Return ONLY a JSON object with the following structure:
{{
  "General": [indices of general emails (0-indexed)],
  "Project": [indices of project emails (0-indexed)]
}}"""

    try:
        response = model.generate_content(prompt, generation_config={"response_mime_type": "application/json"})
        indices = json.loads(response.text)
        
        result = {"General": [], "Project": []}
        for category, idx_list in indices.items():
            for idx in idx_list:
                if 0 <= idx < len(emails):
                    result[category].append(emails[idx])
        return result
    except Exception as e:
        print(f"Categorization error: {e}")
        return {"General": [], "Project": []}

def summarize_email_with_gemini(email):
    """Summarize an email in 2 concise sentences."""
    prompt = f"""Summarize the following email in exactly 2 concise sentences.
From: {email.get('from')}
Subject: {email.get('subject')}
Snippet: {email.get('snippet')}"""
    
    try:
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as e:
        return f"Summary unavailable: {e}"
