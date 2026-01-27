import logging
import discord
from discord.ext import commands
from src.config import config
from src.llm import llm_manager
from src.memory import memory
from src.rulebook import rulebook_manager, RuleIntent

logger = logging.getLogger(__name__)


class GunpeBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.messages = True

        super().__init__(
            command_prefix=config.BOT_PREFIX,
            intents=intents,
        )

    async def setup_hook(self):
        """Bot起動時の初期化処理"""
        logger.info("Bot is setting up...")
        # LLMとメモリとルールブックの初期化
        llm_manager.initialize()
        memory.initialize()
        rulebook_manager.initialize()

    async def on_ready(self):
        """Bot準備完了時"""
        logger.info(f"Logged in as {self.user} (ID: {self.user.id})")
        logger.info("Bot is ready!")

    async def on_message(self, message: discord.Message):
        """メッセージ受信時の処理"""
        # 自分自身のメッセージは無視
        if message.author == self.user:
            return

        # Botがメンションされた場合のみ応答
        if self.user not in message.mentions:
            await self.process_commands(message)
            return

        # メンション部分を除去してメッセージを取得
        content = message.content.replace(f"<@{self.user.id}>", "").strip()
        content = content.replace(f"<@!{self.user.id}>", "").strip()

        if not content:
            await message.reply("何かお話ししましょう！")
            return

        channel_id = str(message.channel.id)
        username = message.author.display_name
        user_id = str(message.author.id)

        async with message.channel.typing():
            try:
                # ルール操作の意図をチェック
                rule_intent = await rulebook_manager.detect_rule_intent(content, channel_id)

                if rule_intent and rule_intent.intent != RuleIntent.NONE:
                    # ルール操作を処理
                    result = await rulebook_manager.process_rule_modification(
                        intent_result=rule_intent,
                        channel_id=channel_id,
                        user_id=user_id,
                        username=username,
                    )

                    # ルール操作の結果が ADD/MODIFY/DELETE の場合、ルールを適用した応答を生成
                    if rule_intent.intent in (RuleIntent.ADD, RuleIntent.MODIFY):
                        # 新しいルールを反映した応答を生成
                        rules = await rulebook_manager.get_active_rules(channel_id)
                        response = await llm_manager.generate_response(
                            user_input=f"{username}: {content}",
                            history=[],
                            context="",
                            rules=rules,
                        )
                        await message.reply(response)
                    else:
                        await message.reply(result.message)
                    return

                # 通常フロー: 有効なルールを取得
                rules = await rulebook_manager.get_active_rules(channel_id)

                # 関連する過去の会話を検索
                context = await memory.search_relevant_conversations(channel_id, content)

                # 短期記憶から会話履歴を取得
                history = memory.get_short_term_history(channel_id)

                # 応答を生成（ルールを適用）
                response = await llm_manager.generate_response(
                    user_input=f"{username}: {content}",
                    history=history,
                    context=context,
                    rules=rules,
                )

                # 会話をメモリに保存
                await memory.add_conversation(channel_id, username, content, response)

                # 応答を送信（2000文字制限対応）
                if len(response) > 2000:
                    for i in range(0, len(response), 2000):
                        await message.reply(response[i:i+2000])
                else:
                    await message.reply(response)

            except Exception as e:
                logger.error(f"Error processing message: {e}")
                await message.reply("エラーが発生しました。もう一度お試しください。")

        await self.process_commands(message)


# コマンド定義
bot = GunpeBot()


@bot.command(name="clear")
async def clear_history(ctx: commands.Context):
    """このチャンネルの会話履歴をクリアするコマンド"""
    channel_id = str(ctx.channel.id)
    memory.clear_channel_history(channel_id)
    await ctx.reply("このチャンネルの会話履歴をクリアしました！")


@bot.command(name="ping")
async def ping(ctx: commands.Context):
    """Botの応答確認用コマンド"""
    await ctx.reply(f"Pong! Latency: {round(bot.latency * 1000)}ms")
