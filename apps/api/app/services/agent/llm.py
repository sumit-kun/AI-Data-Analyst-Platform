from langchain_groq import ChatGroq
from app.core.config import settings
from dotenv import load_dotenv

load_dotenv()

def get_llm(temperature: float | None = None) -> ChatGroq:
    if not settings.GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY is not set. Add it to .env or environment variables.")
    return ChatGroq(
        api_key=settings.GROQ_API_KEY,
        model=settings.GROQ_MODEL,
        temperature=settings.GROQ_TEMPERATURE if temperature is None else temperature,
    )
