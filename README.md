# 🚀 TeleMate

TeleMate is a powerful, autonomous Telegram-to-Slack integration that lets you orchestrate your entire Telegram account directly from your Slack workspace. Built with **Python, Telethon, Slack Bolt, and Groq's Llama-3**, TeleMate acts as an intelligent shield against Telegram's spammy ecosystem while giving you full control over your content.

## ✨ Features

- **Smart Download Protocol:** Bypass "force-subscribe" traps. Just send a download link to TeleMate, and it will automatically join the required channels, extract the media file, forward it to your Saved Messages, and leave the spam channels.
- **Universal Broadcaster:** Send messages to multiple users, groups, or channels simultaneously with a single `/send` command in Slack.
- **AI Channel Summarization:** Powered by Groq's `llama-3.3-70b-versatile`, TeleMate instantly reads the last 50 messages of any channel and provides a concise English summary—eliminating the need to scroll through endless chatter.
- **Intelligent Link Parsing:** Paste any Telegram message link, and TeleMate will navigate directly to it and process the content.
- **Channel Janitor:** A built-in UI for reviewing and bulk-leaving inactive or promotional channels.

## 🛠️ Architecture

- **Slack Bolt (Socket Mode):** Handles real-time commands without requiring a public web endpoint.
- **Telethon (MTProto API):** Connects directly to the Telegram API as a user to manage channels and messages.
- **Groq API:** Provides lightning-fast LLM routing and summarization.
- **SQLite:** Acts as a caching layer for entity resolution and file metadata.

---

## ⚙️ Quick Start Setup

### 1. Create Slack App
1. Go to [api.slack.com/apps](https://api.slack.com/apps) -> **Create New App** -> **From scratch**. Name it `TeleMate`.
2. Enable **Socket Mode** and generate an App-Level Token (`xapp-...`).
3. Under **OAuth & Permissions**, add the following Scopes:
   - `app_mentions:read`
   - `chat:write`
   - `im:history`
   - `im:write`
   - `files:write`
4. Click **Install to Workspace** and copy the Bot User OAuth Token (`xoxb-...`).

### 2. Get Telegram Credentials
1. Go to [my.telegram.org/apps](https://my.telegram.org/apps).
2. Create a new application.
3. Copy your `API_ID` (numbers) and `API_HASH` (letters).

### 3. Get Groq API Key
1. Go to the [Groq Console](https://console.groq.com/).
2. Generate an API Key.

### 4. Configure & Run
Clone the repository and install dependencies:

```bash
git clone https://github.com/YOUR_USERNAME/telemate.git
cd telemate
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in the root directory:
```env
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...
TELEGRAM_API_ID=1234567
TELEGRAM_API_HASH=abcdef...
TELEGRAM_PHONE=+1234567890
GROQ_API_KEY=gsk_...
```

Run the application:
```bash
python app.py
```
*(On your very first run, check your terminal to enter the login code Telegram sends to your phone.)*

## 📚 Usage

In your Slack workspace, simply mention `@TeleMate` or send it a direct message:

- `help` - View all available commands
- `download <channel_or_link>` - Auto-extracts media and bypasses force-subscriptions
- `send <channel1, user2> | <message>` - Broadcast a message
- `summarize <channel>` - Get an AI-powered summary of recent messages
- `janitor` - Open the UI to leave inactive channels
- `scan` - List unread messages across all chats
