import asyncio
import json
import logging
import os
import re
import uuid
from dataclasses import dataclass, asdict
from datetime import datetime
from enum import Enum
from typing import Optional

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate

from src.config import config
from src.rate_limiter import rate_limiter

logger = logging.getLogger(__name__)


class RuleIntent(Enum):
    ADD = "add"
    MODIFY = "modify"
    DELETE = "delete"
    LIST = "list"
    NONE = "none"


@dataclass
class Rule:
    id: str
    content: str
    created_by: str
    created_at: str
    priority: int
    is_active: bool

    @classmethod
    def create(cls, content: str, created_by: str, priority: int = 0) -> "Rule":
        return cls(
            id=str(uuid.uuid4()),
            content=content,
            created_by=created_by,
            created_at=datetime.now().isoformat(),
            priority=priority,
            is_active=True,
        )

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Rule":
        return cls(**data)


@dataclass
class IntentResult:
    intent: RuleIntent
    confidence: float
    extracted_rule: Optional[str] = None
    target_rule_id: Optional[str] = None


@dataclass
class ModificationResult:
    success: bool
    message: str
    affected_rules: list[Rule] = None

    def __post_init__(self):
        if self.affected_rules is None:
            self.affected_rules = []


class RuleStorage:
    def __init__(self):
        self._locks: dict[str, asyncio.Lock] = {}
        os.makedirs(config.RULEBOOK_STORAGE_DIR, exist_ok=True)

    def _get_lock(self, channel_id: str) -> asyncio.Lock:
        if channel_id not in self._locks:
            self._locks[channel_id] = asyncio.Lock()
        return self._locks[channel_id]

    def _get_file_path(self, channel_id: str) -> str:
        return os.path.join(config.RULEBOOK_STORAGE_DIR, f"{channel_id}.json")

    async def load_rules(self, channel_id: str) -> list[Rule]:
        async with self._get_lock(channel_id):
            file_path = self._get_file_path(channel_id)
            if not os.path.exists(file_path):
                return []
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return [Rule.from_dict(r) for r in data]
            except Exception as e:
                logger.error(f"Error loading rules for channel {channel_id}: {e}")
                return []

    async def save_rules(self, channel_id: str, rules: list[Rule]):
        async with self._get_lock(channel_id):
            file_path = self._get_file_path(channel_id)
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump([r.to_dict() for r in rules], f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.error(f"Error saving rules for channel {channel_id}: {e}")
                raise


class RulebookManager:
    _instance = None
    _initialized = False

    # Phase 1 パターンマッチ用キーワード
    RULE_KEYWORDS = [
        "ルール", "覚えて", "常に", "いつも", "必ず",
        "して", "しないで", "禁止", "今後は", "これから",
        "忘れないで", "やめて", "教えて", "設定", "変更",
    ]

    RULE_PATTERNS = [
        r"今後は.+して",
        r"これから.+して",
        r".+は禁止",
        r".+を忘れないで",
        r".+してね$",
        r".+しないで$",
        r"語尾.+",
        r".+って呼んで",
        r"ルール.*(教えて|一覧|リスト|見せて)",
        r"普通に(喋って|話して|しゃべって)",
        r"やっぱり.*(やめて|戻して|解除)",
    ]

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def initialize(self):
        if self._initialized:
            return

        self.storage = RuleStorage()
        self.llm = ChatGoogleGenerativeAI(
            model=config.LLM_MODEL,
            google_api_key=config.GOOGLE_API_KEY,
            temperature=0.3,
        )
        self._initialized = True
        logger.info("RulebookManager initialized successfully")

    def _phase1_pattern_match(self, message: str) -> bool:
        """Phase 1: 高速キーワード/パターンマッチ"""
        message_lower = message.lower()

        for keyword in self.RULE_KEYWORDS:
            if keyword in message_lower:
                return True

        for pattern in self.RULE_PATTERNS:
            if re.search(pattern, message):
                return True

        return False

    async def _phase2_llm_classify(
        self, message: str, channel_id: str, existing_rules: list[Rule]
    ) -> IntentResult:
        """Phase 2: LLMによる意図分類"""
        rules_text = ""
        if existing_rules:
            rules_text = "\n".join(
                f"- ID:{r.id[:8]} / {r.content}" for r in existing_rules if r.is_active
            )
        else:
            rules_text = "（ルールなし）"

        prompt = ChatPromptTemplate.from_messages([
            (
                "system",
                """あなたはユーザーメッセージからルール操作の意図を判定するアシスタントです。

現在のルール:
{rules}

ユーザーメッセージを分析し、以下のJSON形式で回答してください:
{{
    "intent": "add" | "modify" | "delete" | "list" | "none",
    "confidence": 0.0-1.0の数値,
    "extracted_rule": "抽出されたルール内容（addまたはmodifyの場合）",
    "target_rule_id": "対象ルールのID先頭8文字（modifyまたはdeleteの場合）"
}}

判定基準:
- add: 新しいルールを追加したい（語尾を変える、特定の話題を避けるなど）
- modify: 既存のルールを変更したい
- delete: ルールを削除/解除したい（「普通に喋って」「やめて」など）
- list: 現在のルールを確認したい
- none: ルール操作の意図なし（通常の会話）

重要: 意図が明確でない場合や通常の会話の場合は confidence を低く設定してください。"""
            ),
            ("human", "{message}"),
        ])

        try:
            chain = prompt | self.llm
            await rate_limiter.wait()
            response = await chain.ainvoke({
                "rules": rules_text,
                "message": message,
            })

            content = response.content.strip()
            if content.startswith("```"):
                content = re.sub(r"```json?\n?", "", content)
                content = content.replace("```", "")

            result = json.loads(content)

            return IntentResult(
                intent=RuleIntent(result.get("intent", "none")),
                confidence=float(result.get("confidence", 0.0)),
                extracted_rule=result.get("extracted_rule"),
                target_rule_id=result.get("target_rule_id"),
            )
        except Exception as e:
            logger.error(f"Error in LLM classification: {e}")
            return IntentResult(intent=RuleIntent.NONE, confidence=0.0)

    async def detect_rule_intent(
        self, message: str, channel_id: str
    ) -> Optional[IntentResult]:
        """ルール操作の意図を検出"""
        if not self._initialized:
            raise RuntimeError("RulebookManager not initialized.")

        if not self._phase1_pattern_match(message):
            return None

        existing_rules = await self.storage.load_rules(channel_id)
        result = await self._phase2_llm_classify(message, channel_id, existing_rules)

        if result.confidence < config.RULE_INTENT_CONFIDENCE_THRESHOLD:
            return None

        return result

    async def get_active_rules(self, channel_id: str) -> list[Rule]:
        """有効なルールを取得"""
        if not self._initialized:
            return []

        rules = await self.storage.load_rules(channel_id)
        return [r for r in rules if r.is_active]

    async def _check_conflict(
        self, new_rule: str, existing_rules: list[Rule]
    ) -> Optional[dict]:
        """既存ルールとの競合をチェック"""
        if not existing_rules:
            return None

        rules_text = "\n".join(f"- {r.content}" for r in existing_rules if r.is_active)

        prompt = ChatPromptTemplate.from_messages([
            (
                "system",
                """あなたはルールの競合を検出するアシスタントです。

既存のルール:
{existing_rules}

新しいルール:
{new_rule}

競合があるか分析し、以下のJSON形式で回答してください:
{{
    "has_conflict": true | false,
    "conflict_type": "replace" | "merge" | "prioritize" | null,
    "conflicting_rule": "競合する既存ルールの内容" | null,
    "suggested_action": "推奨されるアクションの説明"
}}

競合タイプ:
- replace: 新ルールで古いルールを完全に置換すべき
- merge: 2つのルールを1つに統合すべき
- prioritize: 両方保持し新しいルールを優先すべき"""
            ),
            ("human", "競合をチェックしてください"),
        ])

        try:
            chain = prompt | self.llm
            await rate_limiter.wait()
            response = await chain.ainvoke({
                "existing_rules": rules_text,
                "new_rule": new_rule,
            })

            content = response.content.strip()
            if content.startswith("```"):
                content = re.sub(r"```json?\n?", "", content)
                content = content.replace("```", "")

            return json.loads(content)
        except Exception as e:
            logger.error(f"Error checking conflict: {e}")
            return None

    async def process_rule_modification(
        self,
        intent_result: IntentResult,
        channel_id: str,
        user_id: str,
        username: str,
    ) -> ModificationResult:
        """ルールの追加/変更/削除を処理"""
        if not self._initialized:
            raise RuntimeError("RulebookManager not initialized.")

        rules = await self.storage.load_rules(channel_id)
        active_rules = [r for r in rules if r.is_active]

        if intent_result.intent == RuleIntent.LIST:
            if not active_rules:
                return ModificationResult(
                    success=True,
                    message="このチャンネルにはまだルールが設定されていません。",
                )
            rules_list = "\n".join(f"{i+1}. {r.content}" for i, r in enumerate(active_rules))
            return ModificationResult(
                success=True,
                message=f"このチャンネルのルール:\n{rules_list}",
                affected_rules=active_rules,
            )

        if intent_result.intent == RuleIntent.ADD:
            if not intent_result.extracted_rule:
                return ModificationResult(
                    success=False,
                    message="ルールの内容を理解できませんでした。もう一度お願いします。",
                )

            if len(active_rules) >= config.MAX_RULES_PER_CHANNEL:
                await self.consolidate_rules(channel_id)
                rules = await self.storage.load_rules(channel_id)

            conflict = await self._check_conflict(intent_result.extracted_rule, active_rules)

            if conflict and conflict.get("has_conflict"):
                conflict_type = conflict.get("conflict_type")

                if conflict_type == "replace":
                    for rule in rules:
                        if rule.is_active and rule.content == conflict.get("conflicting_rule"):
                            rule.is_active = False

            new_rule = Rule.create(
                content=intent_result.extracted_rule,
                created_by=user_id,
                priority=len(rules),
            )
            rules.append(new_rule)
            await self.storage.save_rules(channel_id, rules)

            return ModificationResult(
                success=True,
                message=f"了解！「{intent_result.extracted_rule}」をルールに追加しました！",
                affected_rules=[new_rule],
            )

        if intent_result.intent == RuleIntent.MODIFY:
            if not intent_result.extracted_rule:
                return ModificationResult(
                    success=False,
                    message="変更後のルール内容を理解できませんでした。",
                )

            target_id = intent_result.target_rule_id
            modified = False

            if target_id:
                for rule in rules:
                    if rule.id.startswith(target_id) and rule.is_active:
                        rule.is_active = False
                        modified = True
                        break

            if not modified and active_rules:
                conflict = await self._check_conflict(intent_result.extracted_rule, active_rules)
                if conflict and conflict.get("has_conflict"):
                    conflicting_content = conflict.get("conflicting_rule")
                    for rule in rules:
                        if rule.is_active and rule.content == conflicting_content:
                            rule.is_active = False
                            modified = True
                            break

            new_rule = Rule.create(
                content=intent_result.extracted_rule,
                created_by=user_id,
                priority=len(rules),
            )
            rules.append(new_rule)
            await self.storage.save_rules(channel_id, rules)

            return ModificationResult(
                success=True,
                message=f"ルールを変更しました！「{intent_result.extracted_rule}」",
                affected_rules=[new_rule],
            )

        if intent_result.intent == RuleIntent.DELETE:
            if not active_rules:
                return ModificationResult(
                    success=True,
                    message="削除するルールがありません。",
                )

            target_id = intent_result.target_rule_id
            deleted_rules = []

            if target_id:
                for rule in rules:
                    if rule.id.startswith(target_id) and rule.is_active:
                        rule.is_active = False
                        deleted_rules.append(rule)
            else:
                for rule in rules:
                    if rule.is_active:
                        rule.is_active = False
                        deleted_rules.append(rule)

            await self.storage.save_rules(channel_id, rules)

            if deleted_rules:
                if len(deleted_rules) == 1:
                    msg = f"「{deleted_rules[0].content}」のルールを削除しました！普通にお話しします。"
                else:
                    msg = f"{len(deleted_rules)}個のルールを削除しました！普通にお話しします。"
                return ModificationResult(
                    success=True,
                    message=msg,
                    affected_rules=deleted_rules,
                )

            return ModificationResult(
                success=False,
                message="指定されたルールが見つかりませんでした。",
            )

        return ModificationResult(
            success=False,
            message="ルール操作を理解できませんでした。",
        )

    async def consolidate_rules(self, channel_id: str):
        """AIによるルール整理"""
        rules = await self.storage.load_rules(channel_id)
        active_rules = [r for r in rules if r.is_active]

        if len(active_rules) < 5:
            return

        rules_text = "\n".join(f"- {r.content}" for r in active_rules)

        prompt = ChatPromptTemplate.from_messages([
            (
                "system",
                """あなたはルールを整理するアシスタントです。

以下のルールリストを整理してください:
- 重複を排除
- 矛盾を解決（新しいルールを優先）
- 類似ルールを統合

整理後のルールをJSON配列で返してください:
["ルール1", "ルール2", ...]

元のルール:
{rules}"""
            ),
            ("human", "ルールを整理してください"),
        ])

        try:
            chain = prompt | self.llm
            await rate_limiter.wait()
            response = await chain.ainvoke({"rules": rules_text})

            content = response.content.strip()
            if content.startswith("```"):
                content = re.sub(r"```json?\n?", "", content)
                content = content.replace("```", "")

            consolidated = json.loads(content)

            for rule in rules:
                rule.is_active = False

            for i, rule_content in enumerate(consolidated):
                new_rule = Rule.create(
                    content=rule_content,
                    created_by="system",
                    priority=i,
                )
                rules.append(new_rule)

            await self.storage.save_rules(channel_id, rules)
            logger.info(f"Consolidated rules for channel {channel_id}")

        except Exception as e:
            logger.error(f"Error consolidating rules: {e}")


rulebook_manager = RulebookManager()
