# Gunpe

過去の会話履歴を記憶し、文脈を理解した自然な会話ができるDiscordチャットボット

## 特徴

- **Google Gemini** による自然な日本語会話
- **会話記憶機能** - チャンネルごとに会話履歴を保存
  - 短期記憶: 直近10件の会話をそのままLLMに渡す
  - 長期記憶: Chromaベクトルストアで類似会話を検索
- **ルールブック機能** - チャンネルごとにBotの振る舞いをカスタマイズ
  - 「語尾に〜つけて」「〜について話さないで」などの指示を記憶
  - LLMによる意図検出で自然な言葉でルールを設定可能
- **複数人対応** - 同じチャンネル内の会話を共有し、誰が何を話したか記憶

## 技術スタック

| カテゴリ | 技術 |
|---------|------|
| 言語 | Python 3.11+ |
| LLMフレームワーク | LangChain |
| 生成AIモデル | Google Gemini |
| ベクトルストア | Chroma |
| Discord連携 | discord.py |

## セットアップ

### 1. 依存パッケージのインストール

```bash
pip install -r requirements.txt
```

### 2. 環境変数の設定

`.env.example` を `.env` にコピーして、APIキーを設定:

```bash
cp .env.example .env
```

```env
DISCORD_BOT_TOKEN=your_discord_bot_token
GOOGLE_API_KEY=your_google_api_key

# オプション
BOT_PREFIX=!          # コマンドプレフィックス（デフォルト: !）
LOG_LEVEL=INFO        # ログレベル（DEBUG, INFO, WARNING, ERROR）
```

### 3. Bot の起動

```bash
python main.py
```

## 使い方

### 会話

Botをメンションして話しかけます:

```
@Bot こんにちは
@Bot 昨日何話してたっけ？
```

### ルールブック

自然な言葉でBotの振る舞いをカスタマイズできます:

```
@Bot 語尾に「にゃん」をつけて
@Bot 敬語で話して
@Bot 政治の話はしないで
@Bot ルール教えて          # 現在のルール一覧
@Bot 普通に喋って          # ルールをリセット
```

### コマンド

| コマンド | 説明 |
|---------|------|
| `!ping` | Botの応答確認 |
| `!clear` | このチャンネルの会話履歴をクリア |

## ディレクトリ構成

```
Gunpe/
├── .env                    # 環境変数（APIキー等）
├── .env.example            # 環境変数テンプレート
├── requirements.txt        # 依存パッケージ
├── main.py                 # エントリーポイント
├── src/
│   ├── __init__.py
│   ├── bot.py              # Discord Botクライアント
│   ├── llm.py              # LangChain + Gemini設定
│   ├── memory.py           # 会話記憶管理（Chroma）
│   ├── rulebook.py         # ルールブック機能
│   ├── rate_limiter.py     # APIレートリミッター
│   └── config.py           # 設定管理
└── data/
    ├── chroma/             # Chromaデータ永続化ディレクトリ
    └── rulebook/           # ルールブック保存ディレクトリ
```

## 設定

`src/config.py` で以下の設定を変更できます:

| 設定 | デフォルト | 説明 |
|------|-----------|------|
| `LLM_MODEL` | `gemini-2.5-flash-lite` | 使用するGeminiモデル |
| `LLM_TEMPERATURE` | `0.7` | 応答のランダム性 |
| `MAX_HISTORY_LENGTH` | `10` | 短期記憶に保持する会話数 |
| `RETRIEVAL_K` | `3` | 長期記憶から検索する類似会話数 |
| `MAX_RULES_PER_CHANNEL` | `50` | チャンネルあたりの最大ルール数 |
| `RULE_INTENT_CONFIDENCE_THRESHOLD` | `0.7` | ルール検出の信頼度閾値 |

## ライセンス

MIT
