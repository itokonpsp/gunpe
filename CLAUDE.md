# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Gunpe is a Discord chatbot with conversation memory capabilities. It uses Google Gemini for natural language generation and Chroma vector database for semantic search of conversation history.

**Tech Stack:** Python 3.11+, discord.py, LangChain, Google Gemini API, Chroma

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Set up environment
cp .env.example .env
# Edit .env with DISCORD_BOT_TOKEN and GOOGLE_API_KEY

# Run the bot
python main.py
```

## Architecture

```
Discord User
    ↓
GunpeBot (src/bot.py)
    ├─→ RulebookManager (src/rulebook.py)
    │       ├─→ Phase 1: Keyword/pattern matching (fast filter)
    │       ├─→ Phase 2: LLM intent classification
    │       └─→ Rule storage: JSON files per channel (data/rulebook/)
    ├─→ ConversationMemory (src/memory.py)
    │       ├─→ Short-term: in-memory dict (last 10 conversations per channel)
    │       └─→ Long-term: Chroma vector store (semantic search)
    ├─→ LLMManager (src/llm.py)
    │       └─→ Google Gemini API via LangChain
    └─→ RateLimiter (src/rate_limiter.py)
            └─→ API call throttling (3s interval)
```

**Message Flow:**
1. User mentions bot in Discord
2. `GunpeBot.on_message()` extracts message content
3. `RulebookManager.detect_rule_intent()` checks for rule modification intent
   - If rule intent detected → process rule modification and respond
4. `RulebookManager.get_active_rules()` retrieves channel rules
5. `ConversationMemory.search_relevant_conversations()` finds similar past conversations
6. `ConversationMemory.get_short_term_history()` gets recent context
7. `LLMManager.generate_response()` generates response with context and rules
8. Conversation saved to both short-term and long-term memory
9. Response sent to Discord (chunked if >2000 chars)

## Key Design Patterns

- **Singleton Pattern:** `LLMManager`, `ConversationMemory`, `RulebookManager`, and `RateLimiter` use singleton with `__new__()` override and `_initialized` flag for lazy initialization
- **Channel Isolation:** All conversation and rule data is stored with `channel_id` - data doesn't leak between channels
- **Dual Memory:** Short-term (FIFO list) + long-term (Chroma vectors) for context retrieval
- **Two-Phase Rule Detection:** Fast keyword/pattern matching (Phase 1) filters messages before expensive LLM classification (Phase 2)
- **Rate Limiting:** Global rate limiter ensures API calls maintain minimum 3s interval to avoid quota issues

## Configuration

Settings in `src/config.py`:
- `LLM_MODEL`: "gemini-2.5-flash-lite"
- `LLM_TEMPERATURE`: 0.7
- `MAX_HISTORY_LENGTH`: 10 (short-term buffer size)
- `RETRIEVAL_K`: 3 (number of similar conversations to retrieve)
- `MAX_RULES_PER_CHANNEL`: 50 (triggers auto-consolidation when exceeded)
- `RULE_INTENT_CONFIDENCE_THRESHOLD`: 0.7 (minimum confidence for rule detection)

## Bot Commands

- `!ping` - Check bot latency
- `!clear` - Clear channel's conversation history

## Data Persistence

- **Chroma database:** `data/chroma/` - Each conversation stores metadata: `channel_id`, `username`, `timestamp`, `user_message`, `bot_response`
- **Rulebook storage:** `data/rulebook/{channel_id}.json` - Each rule stores: `id`, `content`, `created_by`, `created_at`, `priority`, `is_active`
