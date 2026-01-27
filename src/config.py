import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Discord
    DISCORD_BOT_TOKEN: str = os.getenv("DISCORD_BOT_TOKEN", "")
    BOT_PREFIX: str = os.getenv("BOT_PREFIX", "!")

    # Google AI
    GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "")

    # LLM Settings
    LLM_MODEL: str = "gemini-2.5-flash-lite"
    LLM_TEMPERATURE: float = 0.7

    # Chroma Settings
    CHROMA_PERSIST_DIR: str = os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "data", "chroma"
    )
    CHROMA_COLLECTION_NAME: str = "conversation_history"

    # Memory Settings
    MAX_HISTORY_LENGTH: int = 10  # 短期記憶に保持する会話数
    RETRIEVAL_K: int = 3  # 類似会話の検索数

    # Rulebook Settings
    RULEBOOK_STORAGE_DIR: str = os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "data", "rulebook"
    )
    MAX_RULES_PER_CHANNEL: int = 50
    RULE_INTENT_CONFIDENCE_THRESHOLD: float = 0.7

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    @classmethod
    def validate(cls) -> bool:
        """必須の環境変数が設定されているか確認"""
        if not cls.DISCORD_BOT_TOKEN:
            raise ValueError("DISCORD_BOT_TOKEN is not set")
        if not cls.GOOGLE_API_KEY:
            raise ValueError("GOOGLE_API_KEY is not set")
        return True


config = Config()
