import logging
from typing import TYPE_CHECKING

from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.messages import HumanMessage, AIMessage
from src.config import config
from src.rate_limiter import rate_limiter

if TYPE_CHECKING:
    from src.rulebook import Rule

logger = logging.getLogger(__name__)


class LLMManager:
    _instance = None
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    BASE_SYSTEM_PROMPT = (
        "あなたは親しみやすいDiscordのチャットボットです。"
        "このチャンネルには複数のユーザーがいて、みんなで会話しています。"
        "メッセージは「ユーザー名: 内容」の形式で届きます。"
        "過去の会話履歴を参考にしながら、自然で楽しい会話を心がけてください。"
        "返答は簡潔に、でも温かみのあるものにしてください。"
        "あなたにはルールブック機能があり、「語尾に〜つけて」「〜について話さないで」のようなパターンマッチで振る舞いをカスタマイズできます。パターンマッチがうまく動作しないときは「ルール」「設定」のような単語を含めると改善されます。"
    )

    def initialize(self):
        """明示的な初期化（APIキーが必要）"""
        if self._initialized:
            return

        self.llm = ChatGoogleGenerativeAI(
            model=config.LLM_MODEL,
            google_api_key=config.GOOGLE_API_KEY,
            temperature=config.LLM_TEMPERATURE,
            tool_config={"function_calling_config": {"mode": "NONE"}},
        )
        self.embeddings = GoogleGenerativeAIEmbeddings(
            model="models/embedding-001",
            google_api_key=config.GOOGLE_API_KEY,
        )
        self._initialized = True
        logger.info("LLMManager initialized successfully")

    def _build_system_prompt(self, rules: list["Rule"] | None = None) -> str:
        """ルールを含む動的システムプロンプトを生成"""
        prompt = self.BASE_SYSTEM_PROMPT

        if rules:
            rules_section = "\n\n【重要：以下のルールを必ず守ってください】\n"
            for i, rule in enumerate(rules, 1):
                rules_section += f"{i}. {rule.content}\n"
            prompt += rules_section

        prompt += "\n\n関連する過去の会話:\n{context}"
        return prompt

    def _build_prompt_template(self, rules: list["Rule"] | None = None) -> ChatPromptTemplate:
        """ルールを含むプロンプトテンプレートを生成"""
        system_prompt = self._build_system_prompt(rules)
        return ChatPromptTemplate.from_messages([
            ("system", system_prompt),
            MessagesPlaceholder(variable_name="history"),
            ("human", "{input}"),
        ])

    async def generate_response(
        self,
        user_input: str,
        history: list[tuple[str, str]],
        context: str = "",
        rules: list["Rule"] | None = None,
    ) -> str:
        """ユーザー入力に対する応答を生成"""
        if not self._initialized:
            raise RuntimeError("LLMManager not initialized. Call initialize() first.")

        try:
            messages = []
            for human_msg, ai_msg in history:
                messages.append(HumanMessage(content=human_msg))
                messages.append(AIMessage(content=ai_msg))

            prompt = self._build_prompt_template(rules)
            chain = prompt | self.llm

            await rate_limiter.wait()
            response = await chain.ainvoke({
                "input": user_input,
                "history": messages,
                "context": context if context else "なし",
            })

            return response.content
        except Exception as e:
            logger.error(f"Error generating response: {e}")
            raise

    def get_embeddings(self):
        """Embeddingsインスタンスを返す"""
        if not self._initialized:
            raise RuntimeError("LLMManager not initialized. Call initialize() first.")
        return self.embeddings


llm_manager = LLMManager()
