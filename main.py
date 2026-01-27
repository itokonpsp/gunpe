import logging
import sys
from src.config import config
from src.bot import bot


def setup_logging():
    """ロギングの設定"""
    logging.basicConfig(
        level=getattr(logging, config.LOG_LEVEL),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
        ],
    )


def main():
    """メインエントリーポイント"""
    setup_logging()
    logger = logging.getLogger(__name__)

    try:
        config.validate()
    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        sys.exit(1)

    logger.info("Starting Gunpe Bot...")
    bot.run(config.DISCORD_BOT_TOKEN)


if __name__ == "__main__":
    main()
