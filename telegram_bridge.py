from telethon import TelegramClient
from telethon.tl.types import Channel
from telethon.tl.functions.contacts import BlockRequest
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.errors import FloodWaitError
import os
import asyncio
from datetime import datetime
from config import TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_PHONE
from database import upsert_channel, get_watched_channels, update_channel_last_checked

client = TelegramClient('telemate_session', TELEGRAM_API_ID, TELEGRAM_API_HASH)

async def ensure_started():
    if not client.is_connected():
        await client.start(phone=TELEGRAM_PHONE)

async def get_channel_list():
    await ensure_started()
    dialogs = await client.get_dialogs()
    result = []
    for d in dialogs:
        entity = d.entity
        is_channel = isinstance(entity, Channel)
        is_bot = getattr(entity, 'bot', False)
        c_id = str(entity.id)
        if is_channel and not c_id.startswith('-100'):
            c_id = f"-100{c_id}"
            
        # Update our DB
        upsert_channel(c_id, d.name, d.unread_count)
        
        username = getattr(entity, 'username', None)
        
        result.append({
            "id": c_id,
            "name": d.name,
            "username": username,
            "is_channel": is_channel,
            "is_bot": is_bot,
            "unread_count": d.unread_count,
            "date": d.date.isoformat() if d.date else None
        })
    return result

async def leave_channel(channel_name):
    await ensure_started()
    try:
        c = channel_name
        if isinstance(c, str):
            import re
            if c.startswith('<') and c.endswith('>'):
                c = c.split('|')[-1].replace('>', '')
            c = re.sub(r'[\s\u200b\u200c\u200d\ufeff]+', '', c)
            if c.lstrip('-').isdigit():
                c = int(c)
        try:
            await client.delete_dialog(c)
        except Exception as e:
            if isinstance(c, int) and c > 0:
                await client.delete_dialog(int(f"-100{c}"))
            else:
                raise e
        return {"status": "left", "channel": channel_name}
    except Exception as e:
        return {"status": "error", "message": str(e), "channel": channel_name}

async def join_channel(channel_name):
    await ensure_started()
    try:
        await client(JoinChannelRequest(channel_name))
        return {"status": "joined", "channel": channel_name}
    except Exception as e:
        return {"status": "error", "message": str(e)}

async def send_message(entity, text):
    await ensure_started()
    try:
        entities = entity if isinstance(entity, list) else [entity]
        results = []
        for e in entities:
            original_e = e
            if isinstance(e, str):
                import re
                if e.startswith('<') and e.endswith('>'):
                    e = e.split('|')[-1].replace('>', '')
                # Remove backticks, quotes, invisible chars, spaces
                e = re.sub(r'[\s\u200b\u200c\u200d\ufeff`\'"]+', '', e)
                if e.lstrip('-').isdigit():
                    e = int(e)
            try:
                await client.send_message(e, text)
                results.append({"status": "sent", "entity": original_e})
            except Exception as err:
                if isinstance(e, int) and e > 0:
                    e = int(f"-100{e}")
                    try:
                        await client.send_message(e, text)
                        results.append({"status": "sent", "entity": original_e})
                    except Exception as e2:
                        results.append({"status": "error", "entity": original_e, "message": str(e2)})
                else:
                    results.append({"status": "error", "entity": original_e, "message": str(err)})
                    
        if not isinstance(entity, list):
            return results[0]
        return results
    except Exception as e:
        return {"status": "error", "message": str(e)}

async def block_user(username):
    await ensure_started()
    try:
        await client(BlockRequest(id=username))
        return {"status": "blocked", "user": username}
    except Exception as e:
        return {"status": "error", "message": str(e)}

async def get_recent_messages(channel_name, limit=50, only_today=False):
    await ensure_started()
    try:
        c = channel_name
        if isinstance(c, str):
            import re
            if c.startswith('<') and c.endswith('>'):
                c = c.split('|')[-1].replace('>', '')
            c = re.sub(r'[\s\u200b\u200c\u200d\ufeff]+', '', c)
            if c.lstrip('-').isdigit():
                c = int(c)
        try:
            entity = await client.get_entity(c)
        except Exception as e:
            if isinstance(c, int) and c > 0:
                entity = await client.get_entity(int(f"-100{c}"))
            else:
                raise e
        messages = await client.get_messages(entity, limit=limit)
        today = datetime.utcnow().date()
        result = []
        for m in messages:
            if m.text or m.media:
                if only_today and m.date and m.date.date() != today:
                    continue
                result.append({"id": m.id, "text": m.text or "[media]", "sender_id": getattr(m.sender, 'id', None), "date": m.date.isoformat() if m.date else None})
        return result
    except Exception as e:
        return [{"error": str(e)}]

async def download_from_bot(bot_username, message_id="", search_query=""):
    await ensure_started()
    try:
        e = bot_username
        if isinstance(e, str):
            import re
            if e.startswith('<') and e.endswith('>'):
                e = e.split('|')[-1].replace('>', '')
            e = re.sub(r'[\s\u200b\u200c\u200d\ufeff`\'"]+', '', e)
            if e.lstrip('-').isdigit():
                e = int(e)
        try:
            entity = await client.get_entity(e)
        except Exception as err:
            if isinstance(e, int) and e > 0:
                entity = await client.get_entity(int(f"-100{e}"))
            else:
                raise err
                
        messages_to_check = []
        if message_id:
            msg = await client.get_messages(entity, ids=int(message_id))
            if msg:
                messages_to_check.append(msg)
        else:
            messages = await client.get_messages(entity, search=search_query, limit=10) if search_query else await client.get_messages(entity, limit=10)
            messages_to_check.extend(messages)
            
        # 1. Search for a document (video/file) directly
        for m in messages_to_check:
            if m.media and hasattr(m.media, 'document'):
                os.makedirs("downloads", exist_ok=True)
                path = await m.download_media(file="downloads/")
                return {"status": "downloaded", "path": path, "size": os.path.getsize(path), "filename": os.path.basename(path)}
        
        # 2. Search for a link to follow
        link = None
        for m in messages_to_check:
            if m.reply_markup and hasattr(m.reply_markup, 'rows'):
                for row in m.reply_markup.rows:
                    for button in row.buttons:
                        if hasattr(button, 'url') and button.url and "t.me" in button.url:
                            link = button.url
                            break
                    if link: break
            if link: break
            import re
            urls = re.findall(r'(https?://t\.me/[^\s]+)', m.text or "")
            if urls:
                link = urls[0]
                break
                
        if link:
            if "?start=" in link:
                bot_u = link.split("t.me/")[1].split("?")[0]
                start_p = link.split("?start=")[1]
                return await smart_download_flow(bot_u, start_p)
            else:
                target = link.split("t.me/")[1]
                try:
                    if target.startswith("+"):
                        await client(ImportChatInviteRequest(target[1:]))
                    else:
                        await client(JoinChannelRequest(target))
                    chan = await client.get_entity(link)
                    chan_msgs = await client.get_messages(chan, limit=5)
                    for cm in chan_msgs:
                        if cm.media and hasattr(cm.media, 'document'):
                            os.makedirs("downloads", exist_ok=True)
                            path = await cm.download_media(file="downloads/")
                            await client.send_file('me', path)
                            if not target.startswith("+"):
                                await client(LeaveChannelRequest(chan))
                            return {"status": "success", "path": path, "size": os.path.getsize(path), "filename": os.path.basename(path), "message": "Followed link, downloaded file and forwarded to Saved Messages."}
                except Exception as link_err:
                    pass
                    
        # 3. Fallback: just download whatever media is there (photo/poster)
        for m in messages_to_check:
            if m.media:
                os.makedirs("downloads", exist_ok=True)
                path = await m.download_media(file="downloads/")
                return {"status": "downloaded", "path": path, "size": os.path.getsize(path), "filename": os.path.basename(path)}
                
        return {"status": "not_found", "message": "No file or valid link found matching criteria"}
    except FloodWaitError as e:
        return {"status": "error", "message": f"Telegram FloodWaitError. Need to wait {e.seconds} seconds."}
    except Exception as e:
        return {"status": "error", "message": str(e)}

from telethon.tl.functions.messages import ImportChatInviteRequest
from telethon.tl.functions.channels import JoinChannelRequest, LeaveChannelRequest

async def smart_download_flow(bot_username, start_param=""):
    await ensure_started()
    try:
        bot_entity = await client.get_entity(bot_username)
        message_text = f"/start {start_param}".strip()
        await client.send_message(bot_entity, message_text)
        
        await asyncio.sleep(3)
        messages = await client.get_messages(bot_entity, limit=5)
        
        channels_joined = []
        channels_failed = []
        file_msg = None
        
        for m in messages:
            if m.media and hasattr(m.media, 'document'):
                file_msg = m
                break
            
            if m.reply_markup and hasattr(m.reply_markup, 'rows'):
                for row in m.reply_markup.rows:
                    for button in row.buttons:
                        if hasattr(button, 'url') and button.url:
                            url = button.url
                            if "t.me/" in url:
                                target = url.split("t.me/")[1].split("?")[0]
                                if target.lower().endswith('bot'):
                                    continue
                                if target.startswith("+"):
                                    try:
                                        await client(ImportChatInviteRequest(target[1:]))
                                        channels_joined.append(target)
                                    except Exception as e:
                                        channels_failed.append(f"{target}: {str(e)}")
                                else:
                                    try:
                                        await client(JoinChannelRequest(target))
                                        channels_joined.append(target)
                                    except Exception as e:
                                        channels_failed.append(f"{target}: {str(e)}")
                                        
        if channels_joined or channels_failed:
            clicked_callback = False
            for m in messages:
                if m.reply_markup and hasattr(m.reply_markup, 'rows'):
                    for row in m.reply_markup.rows:
                        for button in row.buttons:
                            if hasattr(button, 'data'):
                                await m.click(button.data)
                                clicked_callback = True
                                break
            
            if not clicked_callback:
                await client.send_message(bot_entity, message_text)
                
            await asyncio.sleep(4)
            messages = await client.get_messages(bot_entity, limit=5)
            for m in messages:
                if m.media and hasattr(m.media, 'document'):
                    file_msg = m
                    break
                    
        if file_msg:
            os.makedirs("downloads", exist_ok=True)
            path = await file_msg.download_media(file="downloads/")
            await client.send_file('me', path)
            
            for c in channels_joined:
                try:
                    if not c.startswith("+"):
                        await client(LeaveChannelRequest(c))
                except:
                    pass
                    
            return {"status": "success", "message": f"Downloaded {os.path.basename(path)}, saved to Telegram, and left {len(channels_joined)} force-sub channels.", "path": path}
            
        err_msg = "Did not receive any file from the bot after joining channels."
        if channels_failed:
            err_msg += "\n\n⚠️ Could not join the following required channels:\n" + "\n".join(channels_failed)
        return {"status": "failed", "message": err_msg}
        
    except Exception as e:
        return {"status": "error", "message": str(e)}

async def send_file_to_saved_messages(file_path):
    await ensure_started()
    try:
        await client.send_file('me', file_path)
        return {"status": "sent"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

async def search_messages(query, channel_names=None, limit=10):
    await ensure_started()
    results = []
    
    entities_to_search = []
    if channel_names:
        for c in channel_names:
            try:
                entities_to_search.append(await client.get_entity(c))
            except:
                pass
    else:
        # Search recent top 20 dialogs if no specific channels given
        dialogs = await client.get_dialogs(limit=20)
        entities_to_search = [d.entity for d in dialogs]

    for entity in entities_to_search:
        try:
            async for m in client.iter_messages(entity, search=query, limit=limit):
                if m.text:
                    results.append({
                        "id": m.id,
                        "text": m.text,
                        "channel": getattr(entity, 'username', getattr(entity, 'title', str(entity.id))),
                        "date": m.date.isoformat(),
                        "url": f"https://t.me/c/{entity.id}/{m.id}" if hasattr(entity, 'id') else None
                    })
        except Exception:
            pass
            
    # Sort by date descending
    results.sort(key=lambda x: x['date'], reverse=True)
    return results[:limit]

async def check_watched_channels():
    await ensure_started()
    watched = get_watched_channels()
    results = []
    for w in watched:
        last_checked = w.get("last_checked")
        try:
            entity = await client.get_entity(int(w["channel_id"]) if w["channel_id"].lstrip('-').isdigit() else w["channel_id"])
            new_files = []
            async for m in client.iter_messages(entity, limit=20):
                if last_checked and m.date.isoformat() <= last_checked:
                    break
                if w.get("watch_type") == "files" and not m.media:
                    continue
                new_files.append({
                    "id": m.id, 
                    "text": (m.text[:100] + '...') if m.text else "[media only]", 
                    "date": m.date.isoformat()
                })
            
            if new_files:
                results.append({"channel": w["name"], "files": new_files})
                
            update_channel_last_checked(w["channel_id"])
        except Exception as e:
            print(f"Error checking watched channel {w['name']}: {e}")
    return results
