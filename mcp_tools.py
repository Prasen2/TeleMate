TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "telegram_scan_unread",
            "description": "Scan all Telegram dialogs and return a list of unread channels, groups, and bots along with their unread message counts.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "telegram_get_messages",
            "description": "Fetch the most recent messages from a specific Telegram channel, bot, or group.",
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "The exact ID, username, or phone number of the target entity (e.g. @Movie_max, -100123456789)."
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Number of messages to fetch (default 20, max 100).",
                        "default": 20
                    }
                },
                "required": ["entity_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "telegram_download_file",
            "description": "Download a file or media from a bot or channel and optionally process a smart download link.",
            "parameters": {
                "type": "object",
                "properties": {
                    "bot_username": {
                        "type": "string",
                        "description": "Username or ID of the bot/channel."
                    },
                    "message_id": {
                        "type": "string",
                        "description": "Specific message ID to download from (optional)."
                    },
                    "search_query": {
                        "type": "string",
                        "description": "Text to search for within the entity's messages to find the file (optional)."
                    },
                    "start_param": {
                        "type": "string",
                        "description": "The 'start' parameter from a deep link (e.g. if link is t.me/bot?start=XYZ, this is XYZ)."
                    }
                },
                "required": ["bot_username"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "telegram_join_channel",
            "description": "Join a public channel or group.",
            "parameters": {
                "type": "object",
                "properties": {
                    "channel_username": {
                        "type": "string",
                        "description": "The username or invite link of the channel."
                    }
                },
                "required": ["channel_username"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "telegram_leave_channel",
            "description": "Leave a channel or group.",
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "The exact ID or username of the channel to leave."
                    }
                },
                "required": ["entity_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "telegram_send_message",
            "description": "Send a message to a user, group, or channel.",
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "The exact ID, username, or phone number of the target."
                    },
                    "message": {
                        "type": "string",
                        "description": "The text message to send."
                    }
                },
                "required": ["entity_id", "message"]
            }
        }
    }
]
