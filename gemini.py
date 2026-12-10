
import os
import asyncio
from google import genai

key = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=key) if key else None

async def analyze_message(text):
    if not client:
        return "UNKNOWN"

    prompt = f"""
You are a Telegram security moderation classifier.

Classify the following message.
Return exactly one label:
SAFE
SPAM
ABUSE

SPAM means unsolicited advertising, scam or repetitive promotional content.
ABUSE means targeted harassment or severe insulting content.
SAFE means normal conversation.

Do not classify ordinary links or normal conversation as spam
without clear evidence.

Message:
{text[:2000]}
"""

    try:
        response = await asyncio.to_thread(
            client.models.generate_content,
            model="gemini-2.5-flash",
            contents=prompt
        )
        result = (response.text or "").strip().upper()
        if result in ("SAFE", "SPAM", "ABUSE"):
            return result
        return "UNKNOWN"
    except Exception:
        return "UNKNOWN"
