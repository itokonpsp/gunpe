import asyncio
import logging
from datetime import datetime
from collections import defaultdict
from langchain_community.vectorstores import Chroma
from src.config import config
from src.llm import llm_manager
from src.rate_limiter import rate_limiter

logger = logging.getLogger(__name__)


class ConversationMemory:
    _instance = None
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def initialize(self):
        """明示的な初期化（LLMManagerの初期化後に呼び出す）"""
        if self._initialized:
            return

        self.embeddings = llm_manager.get_embeddings()
        self.vectorstore = Chroma(
            collection_name=config.CHROMA_COLLECTION_NAME,
            embedding_function=self.embeddings,
            persist_directory=config.CHROMA_PERSIST_DIR,
        )
        # 短期記憶: チャンネルIDごとの最近の会話履歴
        self.short_term: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
        self._initialized = True
        logger.info("ConversationMemory initialized successfully")

    async def add_conversation(
        self,
        channel_id: str,
        username: str,
        user_message: str,
        bot_response: str,
    ):
        """会話をメモリに追加"""
        if not self._initialized:
            raise RuntimeError("ConversationMemory not initialized.")

        # 短期記憶に追加 (username, user_message, bot_response)
        self.short_term[channel_id].append((username, user_message, bot_response))
        if len(self.short_term[channel_id]) > config.MAX_HISTORY_LENGTH:
            self.short_term[channel_id].pop(0)

        # 長期記憶（Chroma）に追加
        conversation_text = f"{username}: {user_message}\nボット: {bot_response}"
        metadata = {
            "channel_id": channel_id,
            "username": username,
            "timestamp": datetime.now().isoformat(),
            "user_message": user_message,
            "bot_response": bot_response,
        }
        await rate_limiter.wait()
        await asyncio.to_thread(
            self.vectorstore.add_texts,
            texts=[conversation_text],
            metadatas=[metadata],
        )
        logger.debug(f"Added conversation to memory for channel {channel_id}")

    def get_short_term_history(
        self, channel_id: str
    ) -> list[tuple[str, str]]:
        """短期記憶から会話履歴を取得（LLM用にフォーマット）"""
        if not self._initialized:
            return []

        history = []
        for username, user_msg, bot_msg in self.short_term[channel_id]:
            # ユーザー名を含めた形式でLLMに渡す
            history.append((f"{username}: {user_msg}", bot_msg))
        return history

    async def search_relevant_conversations(
        self, channel_id: str, query: str, k: int | None = None
    ) -> str:
        """関連する過去の会話を検索"""
        if not self._initialized:
            return ""

        if k is None:
            k = config.RETRIEVAL_K

        try:
            await rate_limiter.wait()
            results = await asyncio.to_thread(
                self.vectorstore.similarity_search,
                query=query,
                k=k,
                filter={"channel_id": channel_id},
            )

            if not results:
                return ""

            context_parts = []
            for doc in results:
                context_parts.append(doc.page_content)

            return "\n---\n".join(context_parts)
        except Exception as e:
            logger.error(f"Error searching conversations: {e}")
            return ""

    def clear_channel_history(self, channel_id: str):
        """チャンネルの会話履歴をクリア"""
        if not self._initialized:
            return

        # 短期記憶をクリア
        self.short_term[channel_id] = []

        # 長期記憶（Chroma）からチャンネルのデータを削除
        try:
            collection = self.vectorstore._collection
            results = collection.get(where={"channel_id": channel_id})
            if results["ids"]:
                collection.delete(ids=results["ids"])
            logger.info(f"Cleared history for channel {channel_id}")
        except Exception as e:
            logger.error(f"Error clearing channel history: {e}")


memory = ConversationMemory()
