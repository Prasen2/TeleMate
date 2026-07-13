import json
import asyncio
import os
from datetime import datetime
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from openai import OpenAI
from config import SLACK_BOT_TOKEN, SLACK_APP_TOKEN, GROQ_API_KEY
from mcp_tools import TOOLS

ai_client = OpenAI(api_key=GROQ_API_KEY, base_url="https://api.groq.com/openai/v1") if GROQ_API_KEY else None
from database import (
    init_db, get_watched_channels, set_channel_watched, 
    add_download, search_downloads, get_spam_signatures, add_spam_signature
)
from telegram_bridge import (
    get_channel_list, leave_channel, join_channel, send_message,
    block_user, get_recent_messages, download_from_bot,
    search_messages, check_watched_channels, send_file_to_saved_messages
)

import threading

# Init database
init_db()

# Create Slack app
app = App(token=SLACK_BOT_TOKEN)

# Telethon requires a consistent event loop. We create a background thread
# with a permanent event loop so all telethon calls run in the same loop.
telethon_loop = asyncio.new_event_loop()
def start_telethon_loop(loop):
    asyncio.set_event_loop(loop)
    loop.run_forever()

telethon_thread = threading.Thread(target=start_telethon_loop, args=(telethon_loop,), daemon=True)
telethon_thread.start()

def run_async(coro):
    return asyncio.run_coroutine_threadsafe(coro, telethon_loop).result()

SYSTEM_PROMPT = """You are TeleMate, a Slack agent that controls Telegram on behalf of the user.
You solve these problems:
1. Gatekeeper: Download files from Telegram bots and auto-leave promo channels.
   - Use telegram_join_channel if asked to join channels by a bot. IMPORTANT: Remember the EXACT names of channels you join!
   - Use telegram_download_file. It will auto-save the file to Slack and the user's Telegram 'Saved Messages'.
   - Finally, use telegram_leave_channels to leave ONLY the exact channels you joined in step 1.
2. Channel Janitor: Find and clean up dead channels/bots. (use telegram_scan_channels, then ui_send_channel_janitor)
3. Summarize: Summarize busy Telegram groups. (use telegram_get_messages and ALWAYS set only_today=True to only summarize today's messages)
4. Unread Channels: If asked to list channels with unread messages, use telegram_scan_channels and filter for unread_count > 0.
5. Remove Bots: If asked to remove unwanted bots, use telegram_scan_channels (it returns bots too) and use telegram_leave_channels to remove them.

RULES:
- When a user asks for something, use the available tools to satisfy the intent. You can execute multiple steps!
- If the user says a generic greeting like 'hello' or 'hi', just respond with a friendly greeting and ask how you can help. DO NOT execute any tools!
"""

async def execute_tool(name, args, say, slack_client, channel_id, user_id):
    if name == "telegram_scan_channels":
        return await get_channel_list()
    elif name == "telegram_leave_channels":
        return [await leave_channel(c) for c in args["channel_names"]]
    elif name == "telegram_join_channel":
        return await join_channel(args["channel_name"])
    elif name == "telegram_send_message":
        return await send_message(args["entity"], args["text"])
    elif name == "telegram_download_file":
        if args.get("start_param") is not None: # Smart workflow
            res = await smart_download_flow(args.get("bot_username"), args.get("start_param", ""))
        else:
            res = await download_from_bot(args.get("bot_username", args.get("source")), args.get("message_id", ""), args.get("search_query", ""))
            
        if res.get("status") in ["downloaded", "success"]:
            try:
                # smart_download_flow already sends to saved messages
                if res.get("status") == "downloaded":
                    await send_file_to_saved_messages(res["path"])
                
                upload_res = slack_client.files_upload_v2(
                    channel=channel_id,
                    file=res["path"],
                    title=res.get("filename", os.path.basename(res["path"]))
                )
                file_url = upload_res.get("file", {}).get("permalink", "")
                add_download(user_id, res.get("filename", os.path.basename(res["path"])), args.get("bot_username", ""), res.get("size", 0)/1024/1024 if "size" in res else 0, "", file_url)
                return {"status": "success", "file_url": file_url, "message": res.get("message", "File downloaded, saved to Telegram, and uploaded to Slack.")}
            except Exception as e:
                return {"status": "error", "message": f"Failed to upload to Slack: {e}"}
        return res
    elif name == "telegram_get_messages":
        return await get_recent_messages(args["channel_name"], args.get("limit", 50), args.get("only_today", False))
    elif name == "telegram_search_messages":
        return await search_messages(args["query"], args.get("channel_names"), limit=10)
    elif name == "telegram_block_user":
        return await block_user(args["username"])
    elif name == "db_search_downloads":
        return search_downloads(args["query"])
    elif name == "db_set_channel_watched":
        set_channel_watched(args["channel_id"], args["watch_type"])
        return {"status": "watched", "channel_id": args["channel_id"]}
    elif name == "check_watched_channels":
        return await check_watched_channels()
    elif name == "db_get_spam_signatures":
        return get_spam_signatures()
    elif name == "db_add_spam_signature":
        add_spam_signature(args["pattern"], args["risk_score"], args["category"])
        return {"status": "added"}
    elif name == "ui_send_channel_janitor":
        channels = args["inactive_channels"]
        blocks = [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*Found {len(channels)} inactive channels*"}},
            {"type": "divider"}
        ]
        leave_ids = []
        for c in channels:
            blocks.append({
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*{c['name']}*\nUnread: {c['unread_count']}"}
            })
            leave_ids.append(c['id'])
            
        blocks.append({
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "🗑️ Leave All Inactive"},
                    "style": "danger",
                    "action_id": "leave_all_inactive",
                    "value": json.dumps(leave_ids)
                }
            ]
        })
        say(blocks=blocks, text="Channel Janitor UI")
        return {"status": "ui_sent"}
    elif name == "ui_send_spam_shield":
        score = args["score"]
        rating = args["rating"]
        reasons = args["reasons"]
        
        color_map = {"Safe": "🟢", "Suspicious": "🟡", "Scam": "🔴"}
        blocks = [
            {"type": "header", "text": {"type": "plain_text", "text": f"{color_map.get(rating, '')} Spam Shield: {rating}"}},
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*Risk Score:* {score}/100\n*Reasons:*\n" + "\n".join([f"• {r}" for r in reasons])}}
        ]
        say(blocks=blocks, text="Spam Shield UI")
        return {"status": "ui_sent"}
        
    return {"error": "Unknown tool"}

import re

@app.event("app_mention")
def handle_mention(event, say):
    # Remove all Slack mentions like <@U123456>
    user_msg = re.sub(r'<@[A-Z0-9]+>', '', event.get("text", "")).strip()
    
    parts = user_msg.split(maxsplit=1)
    if not parts:
        say(text="⚠️ Please provide a command. Type `help` to see available commands.")
        return
        
    command = parts[0].lower()
    args_str = parts[1] if len(parts) > 1 else ""
    
    say(text=f"⚙️ Executing command `{command}`...")
    
    try:
        if command == "help":
            help_text = """*Available Commands (No AI):*
• `scan` - List channels, bots, and unread messages
• `join <channel_name>` - Join a Telegram channel or start a bot
• `leave <channel_name_or_id>` - Leave a channel or bot
• `send <channel_name> | <message>` - Send a message to a channel/bot
• `download <bot_username>` - Triggers a standard download
• `smart_download <bot_url>` - Solves force-sub! Auto-joins required channels, gets the file, and leaves them.
• `messages <channel_name>` - Prints the last 20 messages in a channel
• `summarize <channel_name>` - Uses Groq AI to summarize today's messages in a channel
• `janitor` - Open the Channel Janitor UI to clean up inactive channels
• `watch <channel_id>` - Watch a channel for new downloads
• `check` - Check all watched channels for new files
• `search <query>` - Search downloaded files in local DB"""
            say(text=help_text)
            
        elif command == "scan":
            result = run_async(execute_tool("telegram_scan_channels", {}, say, app.client, event.get("channel"), event.get("user")))
            if isinstance(result, list):
                if not result:
                    say(text="No channels found.")
                else:
                    lines = ["*Scan Results:*"]
                    for c in result:
                        type_str = "Bot" if c.get('is_bot') else ("Channel" if c.get('is_channel') else "Group")
                        unread = f" ({c['unread_count']} unread)" if c.get('unread_count') else ""
                        identifier = f"@{c.get('username')}" if c.get('username') else c.get('id', '')
                        lines.append(f"• *{c.get('name', 'Unknown')}* [{type_str}]{unread} - `{identifier}`")
                    
                    # Split into chunks of 3000 characters to avoid Slack limits
                    current_msg = ""
                    for line in lines:
                        if len(current_msg) + len(line) + 1 > 3000:
                            say(text=current_msg)
                            current_msg = line + "\n"
                        else:
                            current_msg += line + "\n"
                    if current_msg:
                        say(text=current_msg)
            else:
                say(text=str(result)[:3000])
            
        elif command == "join":
            if not args_str:
                say(text="Usage: `join <channel_name>`")
                return
            result = run_async(execute_tool("telegram_join_channel", {"channel_name": args_str}, say, app.client, event.get("channel"), event.get("user")))
            say(text=str(result))
            
        elif command == "leave":
            if not args_str:
                say(text="Usage: `leave <channel_name>`")
                return
            channels = [c.strip() for c in args_str.split(",")]
            result = run_async(execute_tool("telegram_leave_channels", {"channel_names": channels}, say, app.client, event.get("channel"), event.get("user")))
            say(text=str(result))
            
        elif command == "send":
            if "|" not in args_str:
                say(text="Usage: `send <channel1, user2> | <message>`")
                return
            chan_str, msg = args_str.split("|", 1)
            channels = [c.strip() for c in chan_str.split(",") if c.strip()]
            result = run_async(execute_tool("telegram_send_message", {"entity": channels, "text": msg.strip()}, say, app.client, event.get("channel"), event.get("user")))
            say(text=str(result))
            
        elif command == "download":
            if not args_str:
                say(text="Usage:\n• `download <channel_name>` (latest)\n• `download <channel_name> | <search term>`\n• `download https://t.me/channel/1234` (specific message link)")
                return
                
            args_clean = args_str.strip()
            if args_clean.startswith('<') and args_clean.endswith('>'):
                args_clean = args_clean.split('|')[0].strip('<>')
                
            # If it's a message link like https://t.me/Movie_max/1234 or https://t.me/c/123456789/1234
            if "t.me/" in args_clean and "/" in args_clean.split("t.me/")[1]:
                parts = args_clean.split("t.me/")[1].split("/")
                if parts[0] == "c" and len(parts) >= 2:
                    bot_username = int(f"-100{parts[1]}")
                    msg_id = parts[2] if len(parts) > 2 else ""
                else:
                    bot_username = parts[0]
                    msg_id = parts[1] if len(parts) > 1 else ""
                
                # strip non-digits from msg_id just in case
                msg_id = re.sub(r'\D', '', msg_id) if msg_id else ""
                result = run_async(execute_tool("telegram_download_file", {"bot_username": bot_username, "message_id": msg_id}, say, app.client, event.get("channel"), event.get("user")))
            
            # If it has a pipe for search query: download @Movie_max | Rick and Morty
            elif "|" in args_clean:
                chan, query = args_clean.split("|", 1)
                result = run_async(execute_tool("telegram_download_file", {"bot_username": chan.strip(), "search_query": query.strip()}, say, app.client, event.get("channel"), event.get("user")))
                
            # Default behavior (latest)
            else:
                result = run_async(execute_tool("telegram_download_file", {"bot_username": args_clean}, say, app.client, event.get("channel"), event.get("user")))
                
            say(text=str(result))
            
        elif command == "smart_download":
            if not args_str:
                say(text="Usage: `smart_download <bot_username> <start_parameter>`")
                return
            parts = args_str.split(maxsplit=1)
            bot_user = parts[0].replace("https://t.me/", "").replace("t.me/", "").split("?")[0]
            start_param = parts[1] if len(parts) > 1 else (args_str.split("?start=")[1] if "?start=" in args_str else "")
            
            result = run_async(execute_tool("telegram_download_file", {"bot_username": bot_user, "start_param": start_param}, say, app.client, event.get("channel"), event.get("user")))
            say(text=str(result))
            
        elif command == "janitor":
            result = run_async(execute_tool("ui_send_channel_janitor", {"inactive_channels": []}, say, app.client, event.get("channel"), event.get("user")))
            say(text="Sent Janitor UI.")
            
        elif command == "watch":
            if not args_str:
                say(text="Usage: `watch <channel_id>`")
                return
            result = run_async(execute_tool("db_set_channel_watched", {"channel_id": args_str, "watch_type": "all_files"}, say, app.client, event.get("channel"), event.get("user")))
            say(text=str(result))
            
        elif command == "check":
            result = run_async(execute_tool("check_watched_channels", {}, say, app.client, event.get("channel"), event.get("user")))
            if isinstance(result, list):
                if not result:
                    say(text="✅ No new files found in any watched channels.")
                else:
                    lines = ["*New Updates from Watched Channels:*"]
                    for d in result:
                        lines.append(f"• *{d.get('channel_name', 'Unknown')}*: {len(d.get('files', []))} new messages/files.")
                        for f in d.get('files', [])[:5]:
                            lines.append(f"   - {f.get('text', '')} ({f.get('date', '').split('T')[0]})")
                    
                    current_msg = ""
                    for line in lines:
                        if len(current_msg) + len(line) + 1 > 3000:
                            say(text=current_msg)
                            current_msg = line + "\n"
                        else:
                            current_msg += line + "\n"
                    if current_msg:
                        say(text=current_msg)
            else:
                say(text=str(result)[:3000])
                
        elif command in ["messages", "message"]:
            if not args_str:
                say(text="Usage: `messages <channel_name>`")
                return
            result = run_async(execute_tool("telegram_get_messages", {"channel_name": args_str, "limit": 20}, say, app.client, event.get("channel"), event.get("user")))
            if isinstance(result, list):
                if not result:
                    say(text="No recent messages found.")
                else:
                    lines = [f"*Recent Messages in {args_str}:*"]
                    for m in result:
                        text = m.get('text', '').replace('\n', ' ')[:100]
                        lines.append(f"• {m.get('sender', 'Unknown')}: {text}")
                    
                    current_msg = ""
                    for line in lines:
                        if len(current_msg) + len(line) + 1 > 3000:
                            say(text=current_msg)
                            current_msg = line + "\n"
                        else:
                            current_msg += line + "\n"
                    if current_msg:
                        say(text=current_msg)
            else:
                say(text=str(result)[:3000])
                
        elif command in ["summarize", "summarise"]:
            if not ai_client:
                say(text="❌ Groq API Key is not set. Summarization requires AI.")
                return
            if not args_str:
                say(text="Usage: `summarize <channel_name>`")
                return
                
            say(text="🧠 Fetching and summarizing messages...")
            result = run_async(execute_tool("telegram_get_messages", {"channel_name": args_str, "limit": 50, "only_today": False}, say, app.client, event.get("channel"), event.get("user")))
            if not result or not isinstance(result, list):
                say(text="No recent messages found to summarize.")
                return
                
            msg_texts = []
            for m in result:
                msg_texts.append(f"{m.get('sender', 'Unknown')}: {m.get('text', '')}")
            
            raw_text = "\n".join(msg_texts)
            try:
                response = ai_client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[
                        {"role": "system", "content": "You are a helpful assistant. Summarize the following Telegram messages concisely. Highlight key updates or discussions. IMPORTANT: ALWAYS output your final summary in English, even if the raw messages are in Russian or another language!"},
                        {"role": "user", "content": raw_text[:8000]}
                    ],
                    max_tokens=1024
                )
                say(text=response.choices[0].message.content)
            except Exception as e:
                say(text=f"❌ **Groq API Error during summarization:** {e}")
            
        elif command == "search":
            if not args_str:
                say(text="Usage: `search <query>`")
                return
            result = run_async(execute_tool("db_search_downloads", {"query": args_str}, say, app.client, event.get("channel"), event.get("user")))
            if isinstance(result, list):
                if not result:
                    say(text="No downloads found matching your query.")
                else:
                    lines = [f"*Search Results for '{args_str}':*"]
                    for d in result:
                        lines.append(f"• *{d.get('filename')}* ({d.get('size_mb', 0):.2f} MB) from {d.get('source_bot')} - <{d.get('slack_file_url')}|View File>")
                    
                    # Split into chunks
                    current_msg = ""
                    for line in lines:
                        if len(current_msg) + len(line) + 1 > 3000:
                            say(text=current_msg)
                            current_msg = line + "\n"
                        else:
                            current_msg += line + "\n"
                    if current_msg:
                        say(text=current_msg)
            else:
                say(text=str(result)[:3000])
            
        else:
            if not ai_client:
                say(text=f"❌ Unknown command `{command}` and no Groq API Key set for AI. Type `help` for commands.")
                return
                
            # Fallback to AI if not a known manual command
            say(text="🧠 TeleMate AI is thinking...")
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg}
            ]
            
            for _ in range(10): # Agent loop
                try:
                    response = ai_client.chat.completions.create(
                        model="llama-3.3-70b-versatile", # Updated to active groq model
                        messages=messages,
                        tools=TOOLS,
                        tool_choice="auto",
                        max_tokens=1024
                    )
                except Exception as e:
                    say(text=f"❌ **Groq API Error:** {e}")
                    break
                    
                msg_dict = response.choices[0].message
                messages.append(msg_dict.model_dump(exclude_unset=True))
                
                if msg_dict.content:
                    say(text=msg_dict.content)
                    
                if not msg_dict.tool_calls:
                    break
                    
                for tc in msg_dict.tool_calls:
                    func = tc.function
                    args = json.loads(func.arguments)
                    result = run_async(execute_tool(
                        name=func.name, 
                        args=args,
                        say=say,
                        slack_client=app.client,
                        channel_id=event.get("channel"),
                        user_id=event.get("user")
                    ))
                    
                    messages.append({
                        "tool_call_id": tc.id,
                        "role": "tool",
                        "name": func.name,
                        "content": json.dumps(result)
                    })
    except Exception as e:
        say(text=f"❌ Error executing command: {e}")

@app.action("leave_all_inactive")
def handle_leave_all(ack, body, say):
    ack()
    action = body["actions"][0]
    channel_ids = json.loads(action["value"])
    
    say(text=f"⏳ Leaving {len(channel_ids)} channels...")
    
    async def process():
        left = []
        for c_id in channel_ids:
            res = await leave_channel(c_id)
            if res.get("status") == "left":
                left.append(c_id)
        return left
        
    left_channels = run_async(process())
    say(text=f"✅ Successfully left {len(left_channels)} inactive channels.")

@app.event("message")
def handle_message_events(event, say):
    # DMs without mentions trigger this
    if event.get("channel_type") == "im" and "bot_id" not in event:
        # Route to the same handler
        handle_mention(event, say)

@app.message("hello")
def hello_message(message, say):
    say(f"Hey there <@{message['user']}>! I'm TeleMate. Mention me with @TeleMate to control your Telegram.")

if __name__ == "__main__":
    handler = SocketModeHandler(app, SLACK_APP_TOKEN)
    print("🚀 TeleMate is running! Go to Slack and mention @TeleMate")
    handler.start()
