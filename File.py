#!/usr/bin/env python3
"""
Telegram Bot Hosting Service - WITH AUTO MODULE INSTALLER
"""

import logging
import os
import subprocess
import signal
import psutil
import datetime
import sqlite3
import random
import string
import asyncio
import json
import shutil
import time
import sys  # Added for module installation
from pathlib import Path
from typing import Optional, Tuple, List, Any

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
from telegram.constants import ParseMode

# ==================== CONFIGURATION ====================
BOT_TOKEN = "8676106918:AAFeAqEK5hZ7XD80vT9kOol20f4Q1XVfusk"
ADMIN_IDS = [7566919489]
BACKUP_GROUP_ID = -1003629797017
ADMIN_USERNAME = "tg://openmessage?user_id=7566919489"
ADMIN_DISPLAY = "@TheGoat_Father"

# Database setup
DB_PATH = "database/bot_hosting.db"
os.makedirs("database", exist_ok=True)
os.makedirs("user_bots", exist_ok=True)
os.makedirs("logs", exist_ok=True)

# Setup logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

conn = sqlite3.connect(DB_PATH, check_same_thread=False)
c = conn.cursor()

# Create tables
def init_database():
    """Initialize database tables"""
    c.execute('''CREATE TABLE IF NOT EXISTS users 
                 (user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, 
                  join_date TEXT, plan TEXT DEFAULT 'free', banned INTEGER DEFAULT 0,
                  bots_hosted INTEGER DEFAULT 0, max_bots INTEGER DEFAULT 1)''')

    c.execute('''CREATE TABLE IF NOT EXISTS bots 
                 (bot_id INTEGER PRIMARY KEY AUTOINCREMENT, 
                  user_id INTEGER, filename TEXT, process_id INTEGER, 
                  status TEXT DEFAULT 'stopped', start_time TEXT,
                  FOREIGN KEY(user_id) REFERENCES users(user_id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS codes 
                 (code TEXT PRIMARY KEY, generated_by INTEGER, 
                  expiry_time TEXT, max_uses INTEGER, used_count INTEGER DEFAULT 0,
                  max_bots_allowed INTEGER, is_active INTEGER DEFAULT 1)''')

    c.execute('''CREATE TABLE IF NOT EXISTS redeemed_codes 
                 (user_id INTEGER, code TEXT, redeem_time TEXT,
                  FOREIGN KEY(user_id) REFERENCES users(user_id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS banned_bots 
                 (bot_id INTEGER PRIMARY KEY, filename TEXT, user_id INTEGER,
                  ban_time TEXT, reason TEXT DEFAULT 'Violation of laws')''')
    
    # Add requirements table
    c.execute('''CREATE TABLE IF NOT EXISTS requirements 
                 (req_id INTEGER PRIMARY KEY AUTOINCREMENT,
                  bot_id INTEGER, req_file TEXT, installed INTEGER DEFAULT 0,
                  install_time TEXT, FOREIGN KEY(bot_id) REFERENCES bots(bot_id))''')
    
    conn.commit()
    logging.info("Database initialized")

init_database()

# ==================== HELPER FUNCTIONS ====================
def get_user_info(user_id: int) -> Optional[Tuple]:
    """Get user information from database"""
    c.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
    return c.fetchone()

# ==================== START COMMAND ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command"""
    user = update.effective_user
    user_id = user.id
    username = user.username or "No username"
    first_name = user.first_name
    
    try:
        user_info = get_user_info(user_id)
        
        if not user_info:
            join_date = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            c.execute("INSERT INTO users (user_id, username, first_name, join_date) VALUES (?, ?, ?, ?)",
                     (user_id, username, first_name, join_date))
            conn.commit()
            plan = "free"
            max_bots = 1
            bots_hosted = 0
            banned = 0
        else:
            plan = user_info[4]
            max_bots = user_info[7]
            bots_hosted = user_info[6]
            banned = user_info[5]
        
        keyboard = [
            [KeyboardButton("🤖 My Bots"), KeyboardButton("📊 My Stats")],
            [KeyboardButton("🎫 Redeem Code"), KeyboardButton("📞 Contact Admin")],
            [KeyboardButton("ℹ️ About"), KeyboardButton("❓ Help")]
        ]
        
        if user_id in ADMIN_IDS:
            keyboard.insert(0, [KeyboardButton("⚙️ Admin Panel")])
            keyboard.insert(1, [KeyboardButton("📋 All Bots"), KeyboardButton("👥 All Users")])
        
        reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
        
        welcome_msg = f"""🌟 WELCOME TO BOT HOSTING SERVICE 🌟

Hello {first_name}! 

🔰 Your Account Info:
├ User ID: {user_id}
├ Plan: {plan.upper()}
├ Bots Hosted: {bots_hosted}/{max_bots}
└ Status: {'✅ Active' if not banned else '❌ Banned'}

🚀 Features:
• Host your Python bots 24/7
• Real-time monitoring
• Easy management
• Free plan: 1 bot
• Auto module installer

Use the buttons below to navigate!
"""
        
        await update.message.reply_text(welcome_msg, reply_markup=reply_markup)
    except Exception as e:
        logging.error(f"Start error: {e}")
        await update.message.reply_text("❌ An error occurred. Please try again.")

# ==================== FILE HANDLING ====================
async def handle_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle file uploads"""
    user = update.effective_user
    user_id = user.id
    
    try:
        user_info = get_user_info(user_id)
        if user_info and user_info[5] == 1:
            await update.message.reply_text("❌ You are banned from using this service!")
            return
        
        c.execute("SELECT COUNT(*) FROM bots WHERE user_id=?", (user_id,))
        total_bots = c.fetchone()[0]
        max_bots = user_info[7] if user_info else 1
        
        if total_bots >= max_bots:
            await update.message.reply_text(f"❌ You've reached your maximum bot limit ({max_bots}). Upgrade to host more!")
            return
        
        if not update.message.document:
            return
        
        file = update.message.document
        filename = file.file_name
        
        # Check if it's requirements.txt
        if filename == 'requirements.txt' or filename.endswith('requirements.txt'):
            await handle_requirements_file(update, context, file)
            return
        
        if not (filename.endswith('.py')):
            await update.message.reply_text("❌ Only .py files can be hosted!")
            return
        
        file_obj = await file.get_file()
        
        user_dir = f"user_bots/{user_id}"
        os.makedirs(user_dir, exist_ok=True)
        
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_filename = f"{timestamp}_{filename}"
        file_path = os.path.join(user_dir, safe_filename)
        await file_obj.download_to_drive(file_path)
        
        # Forward to backup group
        try:
            caption = f"📁 New Bot Upload\n\nUser: {user.first_name}\nID: {user_id}\nFile: {filename}\nTime: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            
            with open(file_path, 'rb') as f:
                await context.bot.send_document(
                    chat_id=BACKUP_GROUP_ID,
                    document=f,
                    filename=filename,
                    caption=caption
                )
        except Exception as e:
            logging.error(f"Backup failed: {e}")
        
        start_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        c.execute("INSERT INTO bots (user_id, filename, status, start_time) VALUES (?, ?, ?, ?)",
                 (user_id, safe_filename, 'stopped', start_time))
        bot_id = c.lastrowid
        conn.commit()
        
        c.execute("UPDATE users SET bots_hosted = bots_hosted + 1 WHERE user_id=?", (user_id,))
        conn.commit()
        
        # Ask about requirements
        keyboard = [
            [InlineKeyboardButton("📦 Upload requirements.txt", callback_data=f"req_{bot_id}")],
            [InlineKeyboardButton("⏭️ Skip (Simple bot)", callback_data=f"skip_{bot_id}")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            f"✅ File Uploaded Successfully!\n\n"
            f"📄 File: {filename}\n"
            f"🆔 Bot ID: {bot_id}\n"
            f"📊 Status: Stopped\n"
            f"⏰ Uploaded: {start_time}\n\n"
            f"📦 **Does your bot need special modules?**\n"
            f"If yes, upload requirements.txt file.\n"
            f"If it's a simple bot, click Skip.",
            reply_markup=reply_markup
        )
        
    except Exception as e:
        logging.error(f"File error: {e}")
        await update.message.reply_text("❌ Failed to upload file.")

async def handle_requirements_file(update: Update, context: ContextTypes.DEFAULT_TYPE, file):
    """Handle requirements.txt upload"""
    user = update.effective_user
    user_id = user.id
    
    try:
        # Check if we're expecting requirements for a bot
        if not context.user_data.get('awaiting_req'):
            await update.message.reply_text(
                "❓ Please upload your .py bot file first, then I'll ask for requirements.txt"
            )
            return
        
        bot_id = context.user_data['awaiting_req']
        
        # Verify bot ownership
        c.execute("SELECT filename FROM bots WHERE bot_id=? AND user_id=?", (bot_id, user_id))
        bot_info = c.fetchone()
        
        if not bot_info:
            await update.message.reply_text("❌ Bot not found or you don't own it!")
            del context.user_data['awaiting_req']
            return
        
        # Download requirements file
        file_obj = await file.get_file()
        bot_filename = bot_info[0]
        user_dir = f"user_bots/{user_id}"
        req_path = os.path.join(user_dir, f"{bot_filename}_requirements.txt")
        await file_obj.download_to_drive(req_path)
        
        await update.message.reply_text(
            "📦 **Installing modules...**\n"
            "This may take a few moments. Please wait."
        )
        
        # Install requirements
        try:
            process = subprocess.Popen(
                [sys.executable, "-m", "pip", "install", "-r", req_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            stdout, stderr = process.communicate(timeout=120)
            
            if process.returncode == 0:
                # Save to database
                install_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                c.execute("INSERT INTO requirements (bot_id, req_file, installed, install_time) VALUES (?, ?, ?, ?)",
                         (bot_id, req_path, 1, install_time))
                conn.commit()
                
                await update.message.reply_text(
                    f"✅ **Modules installed successfully!**\n\n"
                    f"Your bot {bot_id} is ready to run.\n"
                    f"Use /mybots to start it."
                )
            else:
                error_msg = stderr[:500] if stderr else "Unknown error"
                await update.message.reply_text(
                    f"⚠️ **Installation had issues:**\n"
                    f"```\n{error_msg}\n```\n"
                    f"Your bot may still work if the errors are not critical."
                )
                
        except subprocess.TimeoutExpired:
            process.kill()
            await update.message.reply_text("❌ Installation timed out. Try with fewer modules.")
        except Exception as e:
            await update.message.reply_text(f"❌ Installation error: {str(e)}")
        
        # Clear the awaiting flag
        del context.user_data['awaiting_req']
        
    except Exception as e:
        logging.error(f"Requirements error: {e}")
        await update.message.reply_text("❌ Failed to process requirements.txt")

# ==================== REQUIREMENTS CALLBACK ====================
async def requirements_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle requirements installation choices"""
    query = update.callback_query
    await query.answer()
    
    data = query.data
    
    if data.startswith('req_'):
        bot_id = int(data.split('_')[1])
        context.user_data['awaiting_req'] = bot_id
        await query.edit_message_text(
            "📤 **Please upload your requirements.txt file now.**\n\n"
            "It should list all modules your bot needs, one per line:\n"
            "```\nrequests\nflask\npython-telegram-bot==20.7\n```\n\n"
            "Send the file now."
        )
    
    elif data.startswith('skip_'):
        bot_id = int(data.split('_')[1])
        await query.edit_message_text(
            f"✅ **Bot {bot_id} set up without requirements.**\n"
            f"Your bot will run with default Python modules only.\n"
            f"Use /mybots to start it."
        )

# ==================== MY BOTS ====================
async def my_bots(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show user's bots"""
    user = update.effective_user
    user_id = user.id
    
    try:
        c.execute("SELECT bot_id, filename, status, start_time FROM bots WHERE user_id=? ORDER BY bot_id DESC", (user_id,))
        bots = c.fetchall()
        
        if not bots:
            await update.message.reply_text("You haven't hosted any bots yet. Upload a .py file to get started!")
            return
        
        for bot in bots:
            bot_id, filename, status, start_time = bot
            
            display_filename = filename.split('_', 1)[-1] if '_' in filename else filename
            
            # Check if bot has requirements
            c.execute("SELECT installed FROM requirements WHERE bot_id=?", (bot_id,))
            req_info = c.fetchone()
            req_status = " 📦" if req_info else ""
            
            message = f"🤖 Bot ID: {bot_id}{req_status}\n"
            message += f"📄 File: {display_filename}\n"
            message += f"📊 Status: {'🟢 Running' if status == 'running' else '🔴 Stopped'}\n"
            message += f"⏰ Uploaded: {start_time}\n"
            
            keyboard = []
            if status == 'running':
                keyboard.append([InlineKeyboardButton("🛑 Stop", callback_data=f"stop_{bot_id}")])
                keyboard.append([InlineKeyboardButton("📋 Logs", callback_data=f"logs_{bot_id}")])
                keyboard.append([InlineKeyboardButton("🔄 Restart", callback_data=f"restart_{bot_id}")])
            else:
                keyboard.append([InlineKeyboardButton("▶️ Start", callback_data=f"start_{bot_id}")])
                keyboard.append([InlineKeyboardButton("🗑️ Delete", callback_data=f"delete_{bot_id}")])
            
            # Add requirements button if not installed
            if not req_info:
                keyboard.append([InlineKeyboardButton("📦 Add Requirements", callback_data=f"addreq_{bot_id}")])
            
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await update.message.reply_text(message, reply_markup=reply_markup)
            
    except Exception as e:
        logging.error(f"My bots error: {e}")
        await update.message.reply_text("❌ An error occurred.")

# ==================== BOT CONTROL CALLBACKS ====================
async def bot_control_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle bot control button callbacks"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    data = query.data
    
    try:
        if data.startswith('stop_'):
            bot_id = int(data.split('_')[1])
            
            c.execute("SELECT user_id, filename, process_id FROM bots WHERE bot_id=?", (bot_id,))
            bot_info = c.fetchone()
            
            if bot_info and (bot_info[0] == user_id or user_id in ADMIN_IDS):
                if bot_info[2]:
                    try:
                        parent = psutil.Process(bot_info[2])
                        for child in parent.children(recursive=True):
                            child.kill()
                        parent.kill()
                    except:
                        pass
                
                c.execute("UPDATE bots SET status='stopped', process_id=NULL WHERE bot_id=?", (bot_id,))
                conn.commit()
                
                await query.edit_message_text(f"✅ Bot {bot_id} stopped successfully!")
            else:
                await query.edit_message_text("❌ You don't have permission!")
        
        elif data.startswith('start_'):
            bot_id = int(data.split('_')[1])
            
            c.execute("SELECT user_id, filename FROM bots WHERE bot_id=?", (bot_id,))
            bot_info = c.fetchone()
            
            if bot_info and (bot_info[0] == user_id or user_id in ADMIN_IDS):
                user_id_owner = bot_info[0]
                filename = bot_info[1]
                file_path = f"user_bots/{user_id_owner}/{filename}"
                
                if os.path.exists(file_path):
                    try:
                        log_dir = f"logs/{user_id_owner}"
                        os.makedirs(log_dir, exist_ok=True)
                        log_file = open(f"{log_dir}/{filename}.log", 'w')
                        
                        process = subprocess.Popen(
                            ['python', file_path],
                            stdout=log_file,
                            stderr=log_file,
                            start_new_session=True
                        )
                        
                        c.execute("UPDATE bots SET status='running', process_id=? WHERE bot_id=?", 
                                 (process.pid, bot_id))
                        conn.commit()
                        
                        await query.edit_message_text(f"✅ Bot {bot_id} started successfully!")
                    except Exception as e:
                        await query.edit_message_text(f"❌ Failed to start: {str(e)}")
                else:
                    await query.edit_message_text("❌ Bot file not found!")
            else:
                await query.edit_message_text("❌ You don't have permission!")
        
        elif data.startswith('logs_'):
            bot_id = int(data.split('_')[1])
            
            c.execute("SELECT user_id, filename FROM bots WHERE bot_id=?", (bot_id,))
            bot_info = c.fetchone()
            
            if bot_info and (bot_info[0] == user_id or user_id in ADMIN_IDS):
                user_id_owner = bot_info[0]
                filename = bot_info[1]
                log_path = f"logs/{user_id_owner}/{filename}.log"
                
                if os.path.exists(log_path):
                    try:
                        with open(log_path, 'r') as f:
                            logs = f.read()[-1000:] or "No logs available."
                        
                        await query.edit_message_text(f"📋 Logs for Bot {bot_id}:\n\n{logs}")
                    except:
                        await query.edit_message_text("❌ Failed to read logs.")
                else:
                    await query.edit_message_text("❌ No logs found!")
            else:
                await query.edit_message_text("❌ You don't have permission!")
        
        elif data.startswith('restart_'):
            bot_id = int(data.split('_')[1])
            
            c.execute("SELECT user_id, filename, process_id FROM bots WHERE bot_id=?", (bot_id,))
            bot_info = c.fetchone()
            
            if bot_info and (bot_info[0] == user_id or user_id in ADMIN_IDS):
                user_id_owner = bot_info[0]
                filename = bot_info[1]
                file_path = f"user_bots/{user_id_owner}/{filename}"
                
                if bot_info[2]:
                    try:
                        parent = psutil.Process(bot_info[2])
                        for child in parent.children(recursive=True):
                            child.kill()
                        parent.kill()
                    except:
                        pass
                
                try:
                    log_dir = f"logs/{user_id_owner}"
                    os.makedirs(log_dir, exist_ok=True)
                    log_file = open(f"{log_dir}/{filename}.log", 'w')
                    
                    process = subprocess.Popen(
                        ['python', file_path],
                        stdout=log_file,
                        stderr=log_file,
                        start_new_session=True
                    )
                    
                    c.execute("UPDATE bots SET status='running', process_id=? WHERE bot_id=?", 
                             (process.pid, bot_id))
                    conn.commit()
                    
                    await query.edit_message_text(f"✅ Bot {bot_id} restarted successfully!")
                except Exception as e:
                    await query.edit_message_text(f"❌ Failed to restart: {str(e)}")
            else:
                await query.edit_message_text("❌ You don't have permission!")
        
        elif data.startswith('delete_'):
            bot_id = int(data.split('_')[1])
            
            c.execute("SELECT user_id, filename, process_id FROM bots WHERE bot_id=?", (bot_id,))
            bot_info = c.fetchone()
            
            if bot_info and (bot_info[0] == user_id or user_id in ADMIN_IDS):
                user_id_owner = bot_info[0]
                filename = bot_info[1]
                
                if bot_info[2]:
                    try:
                        parent = psutil.Process(bot_info[2])
                        for child in parent.children(recursive=True):
                            child.kill()
                        parent.kill()
                    except:
                        pass
                
                file_path = f"user_bots/{user_id_owner}/{filename}"
                log_path = f"logs/{user_id_owner}/{filename}.log"
                req_path = f"user_bots/{user_id_owner}/{filename}_requirements.txt"
                
                if os.path.exists(file_path):
                    os.remove(file_path)
                if os.path.exists(log_path):
                    os.remove(log_path)
                if os.path.exists(req_path):
                    os.remove(req_path)
                
                c.execute("DELETE FROM bots WHERE bot_id=?", (bot_id,))
                c.execute("DELETE FROM requirements WHERE bot_id=?", (bot_id,))
                c.execute("UPDATE users SET bots_hosted = bots_hosted - 1 WHERE user_id=?", (user_id_owner,))
                conn.commit()
                
                await query.edit_message_text(f"✅ Bot {bot_id} deleted successfully!")
            else:
                await query.edit_message_text("❌ You don't have permission!")
        
        elif data.startswith('addreq_'):
            bot_id = int(data.split('_')[1])
            context.user_data['awaiting_req'] = bot_id
            await query.edit_message_text(
                "📤 **Please upload requirements.txt file for this bot.**\n\n"
                "Send the file now."
            )
                
    except Exception as e:
        logging.error(f"Bot control error: {e}")
        await query.edit_message_text("❌ An error occurred.")

# ==================== REDEEM CODE ====================
async def redeem_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle code redemption"""
    user = update.effective_user
    user_id = user.id
    
    try:
        user_info = get_user_info(user_id)
        if user_info and user_info[5] == 1:
            await update.message.reply_text("❌ You are banned from using this service!")
            return
        
        if len(context.args) != 1:
            await update.message.reply_text("Usage: /redeem CODE")
            return
        
        code = context.args[0].upper()
        
        c.execute("SELECT * FROM codes WHERE code=? AND is_active=1", (code,))
        code_info = c.fetchone()
        
        if not code_info:
            await update.message.reply_text("❌ Invalid or expired code!")
            return
        
        expiry_time = datetime.datetime.strptime(code_info[2], "%Y-%m-%d %H:%M:%S")
        if datetime.datetime.now() > expiry_time:
            c.execute("UPDATE codes SET is_active=0 WHERE code=?", (code,))
            conn.commit()
            await update.message.reply_text("❌ This code has expired!")
            return
        
        c.execute("SELECT * FROM redeemed_codes WHERE user_id=? AND code=?", (user_id, code))
        if c.fetchone():
            await update.message.reply_text("❌ You've already redeemed this code!")
            return
        
        if code_info[4] >= code_info[3]:
            c.execute("UPDATE codes SET is_active=0 WHERE code=?", (code,))
            conn.commit()
            await update.message.reply_text("❌ This code has reached maximum usage!")
            return
        
        max_bots = code_info[5]
        c.execute("UPDATE users SET max_bots=?, plan='premium' WHERE user_id=?", (max_bots, user_id))
        
        redeem_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        c.execute("INSERT INTO redeemed_codes (user_id, code, redeem_time) VALUES (?, ?, ?)",
                 (user_id, code, redeem_time))
        
        c.execute("UPDATE codes SET used_count = used_count + 1 WHERE code=?", (code,))
        conn.commit()
        
        await update.message.reply_text(
            f"✅ Code Redeemed Successfully!\n\n"
            f"Your plan has been upgraded to PREMIUM!\n"
            f"Max bots allowed: {max_bots}\n\n"
            f"Enjoy hosting more bots! 🚀"
        )
    except Exception as e:
        logging.error(f"Redeem error: {e}")
        await update.message.reply_text("❌ An error occurred.")

# ==================== ADMIN COMMANDS ====================
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show admin panel"""
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ This command is for admins only!")
        return
    
    keyboard = [
        [InlineKeyboardButton("📊 System Stats", callback_data="admin_stats")],
        [InlineKeyboardButton("👥 Manage Users", callback_data="admin_users")],
        [InlineKeyboardButton("🤖 All Bots", callback_data="admin_bots")],
        [InlineKeyboardButton("🚫 Banned Bots", callback_data="admin_banned")],
        [InlineKeyboardButton("📢 Broadcast", callback_data="admin_broadcast")],
        [InlineKeyboardButton("🔑 Generate Code", callback_data="admin_gencode")],
        [InlineKeyboardButton("⛔ Ban User", callback_data="admin_banuser")],
        [InlineKeyboardButton("✅ Unban User", callback_data="admin_unbanuser")],
        [InlineKeyboardButton("📈 Statistics", callback_data="admin_statistics")]
    ]
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "⚙️ Admin Control Panel\n\nSelect an option:",
        reply_markup=reply_markup
    )

async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle admin panel callbacks"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    
    if user_id not in ADMIN_IDS:
        await query.edit_message_text("❌ Unauthorized access!")
        return
    
    data = query.data
    
    try:
        if data == "admin_stats":
            total_users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            total_bots = c.execute("SELECT COUNT(*) FROM bots").fetchone()[0]
            running_bots = c.execute("SELECT COUNT(*) FROM bots WHERE status='running'").fetchone()[0] or 0
            banned_users = c.execute("SELECT COUNT(*) FROM users WHERE banned=1").fetchone()[0] or 0
            total_req = c.execute("SELECT COUNT(*) FROM requirements").fetchone()[0]
            
            stats = f"""📊 System Statistics

👥 Users:
├ Total: {total_users}
├ Banned: {banned_users}
└ Active: {total_users - banned_users}

🤖 Bots:
├ Total: {total_bots}
├ Running: {running_bots}
└ Stopped: {total_bots - running_bots}

📦 Modules:
├ Bots with requirements: {total_req}
└ Auto-installer: Active

🕒 Time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
            await query.edit_message_text(stats)
        
        elif data == "admin_users":
            c.execute("SELECT user_id, username, first_name, join_date, plan, banned, bots_hosted, max_bots FROM users ORDER BY user_id DESC LIMIT 10")
            users = c.fetchall()
            
            msg = "👥 Recent Users (Last 10):\n\n"
            
            for user in users:
                user_id, username, first_name, join_date, plan, banned, bots_hosted, max_bots = user
                status = "❌ Banned" if banned else "✅ Active"
                msg += f"ID: {user_id}\n"
                msg += f"Name: {first_name}\n"
                msg += f"Username: @{username if username != 'No username' else 'N/A'}\n"
                msg += f"Plan: {plan.upper()} ({bots_hosted}/{max_bots})\n"
                msg += f"Status: {status}\n"
                msg += f"Joined: {join_date}\n"
                msg += "─" * 30 + "\n"
            
            keyboard = [[InlineKeyboardButton("🔙 Back", callback_data="admin_back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(msg, reply_markup=reply_markup)
        
        elif data == "admin_bots":
            c.execute("SELECT bot_id, user_id, filename, status, start_time FROM bots ORDER BY bot_id DESC LIMIT 10")
            bots = c.fetchall()
            
            msg = "🤖 Recent Bots (Last 10):\n\n"
            
            for bot in bots:
                bot_id, user_id, filename, status, start_time = bot
                display_filename = filename.split('_', 1)[-1] if '_' in filename else filename
                status_emoji = "🟢" if status == 'running' else "🔴"
                
                # Check if has requirements
                c.execute("SELECT installed FROM requirements WHERE bot_id=?", (bot_id,))
                has_req = " 📦" if c.fetchone() else ""
                
                msg += f"Bot ID: {bot_id}{has_req}\n"
                msg += f"User ID: {user_id}\n"
                msg += f"File: {display_filename}\n"
                msg += f"Status: {status_emoji} {status.upper()}\n"
                msg += f"Started: {start_time}\n"
                msg += "─" * 30 + "\n"
            
            keyboard = [[InlineKeyboardButton("🔙 Back", callback_data="admin_back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(msg, reply_markup=reply_markup)
        
        elif data == "admin_banned":
            c.execute("SELECT bot_id, filename, user_id, ban_time FROM banned_bots ORDER BY ban_time DESC LIMIT 10")
            banned = c.fetchall()
            
            if not banned:
                await query.edit_message_text("No banned bots found.")
                return
            
            msg = "🚫 Banned Bots:\n\n"
            
            for bot in banned:
                bot_id, filename, user_id, ban_time = bot
                display_filename = filename.split('_', 1)[-1] if '_' in filename else filename
                msg += f"Bot ID: {bot_id}\n"
                msg += f"User ID: {user_id}\n"
                msg += f"File: {display_filename}\n"
                msg += f"Banned: {ban_time}\n"
                msg += "─" * 30 + "\n"
            
            keyboard = [[InlineKeyboardButton("🔙 Back", callback_data="admin_back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(msg, reply_markup=reply_markup)
        
        elif data == "admin_gencode":
            await query.edit_message_text(
                "🔑 Generate Premium Code\n\n"
                "Use: /gen CODE HOURS USERS BOTS\n\n"
                "Example: /gen PREMIUM2024 24 10 5\n\n"
                "This creates a code valid for 24 hours, 10 users, 5 bots each."
            )
        
        elif data == "admin_banuser":
            await query.edit_message_text(
                "⛔ Ban User\n\n"
                "Use: /banuser USER_ID\n\n"
                "Example: /banuser 123456789"
            )
        
        elif data == "admin_unbanuser":
            await query.edit_message_text(
                "✅ Unban User\n\n"
                "Use: /unbanuser USER_ID\n\n"
                "Example: /unbanuser 123456789"
            )
        
        elif data == "admin_broadcast":
            await query.edit_message_text(
                "📢 Broadcast\n\n"
                "To all: /broadcast MESSAGE\n"
                "To specific: /broadcast USER_ID MESSAGE"
            )
        
        elif data == "admin_statistics":
            c.execute("SELECT plan, COUNT(*) FROM users GROUP BY plan")
            plan_stats = c.fetchall()
            
            c.execute("SELECT status, COUNT(*) FROM bots GROUP BY status")
            bot_stats = c.fetchall()
            
            c.execute("SELECT installed, COUNT(*) FROM requirements GROUP BY installed")
            req_stats = c.fetchall()
            
            stats = "📈 Statistics\n\n"
            
            stats += "Plans:\n"
            for plan, count in plan_stats:
                stats += f"├ {plan.upper()}: {count}\n"
            
            stats += "\nBot Status:\n"
            for status, count in bot_stats:
                stats += f"├ {status.upper()}: {count}\n"
            
            stats += "\nRequirements:\n"
            for installed, count in req_stats:
                status = "Installed" if installed else "Pending"
                stats += f"├ {status}: {count}\n"
            
            keyboard = [[InlineKeyboardButton("🔙 Back", callback_data="admin_back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(stats, reply_markup=reply_markup)
        
        elif data == "admin_back":
            keyboard = [
                [InlineKeyboardButton("📊 System Stats", callback_data="admin_stats")],
                [InlineKeyboardButton("👥 Manage Users", callback_data="admin_users")],
                [InlineKeyboardButton("🤖 All Bots", callback_data="admin_bots")],
                [InlineKeyboardButton("🚫 Banned Bots", callback_data="admin_banned")],
                [InlineKeyboardButton("📢 Broadcast", callback_data="admin_broadcast")],
                [InlineKeyboardButton("🔑 Generate Code", callback_data="admin_gencode")],
                [InlineKeyboardButton("⛔ Ban User", callback_data="admin_banuser")],
                [InlineKeyboardButton("✅ Unban User", callback_data="admin_unbanuser")],
                [InlineKeyboardButton("📈 Statistics", callback_data="admin_statistics")]
            ]
            
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(
                "⚙️ Admin Control Panel\n\nSelect an option:",
                reply_markup=reply_markup
            )
    
    except Exception as e:
        logging.error(f"Admin callback error: {e}")
        await query.edit_message_text("❌ An error occurred.")

async def gen_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Generate premium code"""
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ This command is for admins only!")
        return
    
    try:
        if len(context.args) != 4:
            await update.message.reply_text("Usage: /gen CODE HOURS USERS BOTS\nExample: /gen PREMIUM2024 24 10 5")
            return
        
        code = context.args[0].upper()
        hours = int(context.args[1])
        max_uses = int(context.args[2])
        max_bots = int(context.args[3])
        
        expiry = datetime.datetime.now() + datetime.timedelta(hours=hours)
        expiry_str = expiry.strftime("%Y-%m-%d %H:%M:%S")
        
        c.execute("INSERT INTO codes (code, generated_by, expiry_time, max_uses, max_bots_allowed) VALUES (?, ?, ?, ?, ?)",
                 (code, user_id, expiry_str, max_uses, max_bots))
        conn.commit()
        
        await update.message.reply_text(
            f"✅ Code Generated!\n\n"
            f"Code: {code}\n"
            f"Valid: {hours}h\n"
            f"Uses: {max_uses}\n"
            f"Bots: {max_bots}\n"
            f"Expires: {expiry_str}"
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def ban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ban a user"""
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ This command is for admins only!")
        return
    
    try:
        target_id = int(context.args[0])
        
        user_info = get_user_info(target_id)
        if not user_info:
            await update.message.reply_text("❌ User not found!")
            return
        
        c.execute("UPDATE users SET banned=1 WHERE user_id=?", (target_id,))
        
        c.execute("SELECT bot_id, process_id FROM bots WHERE user_id=? AND status='running'", (target_id,))
        for bot_id, pid in c.fetchall():
            if pid:
                try:
                    parent = psutil.Process(pid)
                    for child in parent.children(recursive=True):
                        child.kill()
                    parent.kill()
                except:
                    pass
            c.execute("UPDATE bots SET status='stopped', process_id=NULL WHERE bot_id=?", (bot_id,))
        
        conn.commit()
        
        try:
            await context.bot.send_message(
                chat_id=target_id,
                text="⚠️ You have been banned from this service!"
            )
        except:
            pass
        
        await update.message.reply_text(f"✅ User {target_id} banned!")
        
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def unban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Unban a user"""
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ This command is for admins only!")
        return
    
    try:
        target_id = int(context.args[0])
        
        user_info = get_user_info(target_id)
        if not user_info:
            await update.message.reply_text("❌ User not found!")
            return
        
        c.execute("UPDATE users SET banned=0 WHERE user_id=?", (target_id,))
        conn.commit()
        
        try:
            await context.bot.send_message(
                chat_id=target_id,
                text="✅ You have been unbanned!"
            )
        except:
            pass
        
        await update.message.reply_text(f"✅ User {target_id} unbanned!")
        
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Broadcast message to users"""
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ This command is for admins only!")
        return
    
    try:
        if len(context.args) == 0:
            await update.message.reply_text("Usage: /broadcast MESSAGE or /broadcast USER_ID MESSAGE")
            return
        
        if context.args[0].isdigit():
            target_id = int(context.args[0])
            message = ' '.join(context.args[1:])
            
            if not message:
                await update.message.reply_text("❌ Please provide a message!")
                return
            
            await context.bot.send_message(
                chat_id=target_id,
                text=f"📢 Broadcast:\n\n{message}"
            )
            await update.message.reply_text(f"✅ Sent to {target_id}!")
        else:
            message = ' '.join(context.args)
            
            c.execute("SELECT user_id FROM users WHERE banned=0")
            users = c.fetchall()
            
            sent = 0
            failed = 0
            
            status_msg = await update.message.reply_text(f"📢 Broadcasting to {len(users)} users...")
            
            for i, (uid,) in enumerate(users):
                try:
                    await context.bot.send_message(
                        chat_id=uid,
                        text=f"📢 Broadcast:\n\n{message}"
                    )
                    sent += 1
                except:
                    failed += 1
                
                if (i + 1) % 10 == 0:
                    await status_msg.edit_text(f"📢 Progress: {i + 1}/{len(users)}")
            
            await status_msg.edit_text(f"✅ Broadcast complete!\nSent: {sent}\nFailed: {failed}")
            
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

# ==================== USER COMMANDS ====================
async def my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show user statistics"""
    user = update.effective_user
    user_id = user.id
    
    try:
        user_info = get_user_info(user_id)
        
        if not user_info:
            await update.message.reply_text("Please /start first!")
            return
        
        c.execute("SELECT COUNT(*) FROM bots WHERE user_id=?", (user_id,))
        total_bots = c.fetchone()[0]
        
        c.execute("SELECT COUNT(*) FROM bots WHERE user_id=? AND status='running'", (user_id,))
        running_bots = c.fetchone()[0] or 0
        
        c.execute("SELECT COUNT(*) FROM requirements WHERE bot_id IN (SELECT bot_id FROM bots WHERE user_id=?)", (user_id,))
        req_count = c.fetchone()[0]
        
        stats = f"""📊 Your Statistics

👤 User Info:
├ ID: {user_id}
├ Name: {user_info[2]}
├ Username: @{user_info[1] if user_info[1] != 'No username' else 'N/A'}
└ Joined: {user_info[3]}

💎 Account:
├ Plan: {user_info[4].upper()}
├ Status: {'✅ Active' if not user_info[5] else '❌ Banned'}
├ Bots: {user_info[6]}/{user_info[7]}
└ Running: {running_bots}/{total_bots}

📦 Modules:
└ Bots with requirements: {req_count}

📅 Date: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
        
        await update.message.reply_text(stats)
    except Exception as e:
        logging.error(f"Stats error: {e}")
        await update.message.reply_text("❌ An error occurred.")

async def contact_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Contact admin"""
    user = update.effective_user
    
    try:
        user_info = get_user_info(user.id)
        plan = user_info[4].upper() if user_info else "FREE"
        
        await update.message.reply_text(
            f"📞 Contact Admin\n\n"
            f"Admin: {ADMIN_DISPLAY}\n\n"
            f"Your Info:\n"
            f"• User ID: {user.id}\n"
            f"• Username: @{user.username or 'N/A'}\n"
            f"• Plan: {plan}\n\n"
            f"To message admin, click here: {ADMIN_DISPLAY}\n\n"
            f"Common Reasons:\n"
            f"• 🎫 Purchase premium\n"
            f"• ❓ Technical issues\n"
            f"• 💡 Feature requests\n"
            f"• ⚠️ Report problems"
        )
    except Exception as e:
        logging.error(f"Contact error: {e}")
        await update.message.reply_text("❌ An error occurred.")

async def about(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """About the bot"""
    try:
        total_users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_bots = c.execute("SELECT COUNT(*) FROM bots").fetchone()[0]
        running_bots = c.execute("SELECT COUNT(*) FROM bots WHERE status='running'").fetchone()[0] or 0
        
        about_text = f"""ℹ️ About Bot Hosting Service

🚀 Version: 4.0
📅 Updated: 2024

📊 Live Stats:
• 👥 Users: {total_users}
• 🤖 Total Bots: {total_bots}
• 🟢 Running: {running_bots}

✨ Features:
• Host Python bots 24/7
• Real-time monitoring
• Free plan: 1 bot
• Premium: Multiple bots
• 📦 Auto module installer
• 🔧 Requirements.txt support

📋 Commands:
/start - Start bot
/mybots - Manage bots
/stats - Your stats
/redeem - Redeem code
/contact - Contact admin
/about - About
/help - Help

👨‍💻 Developer: {ADMIN_DISPLAY}

Thank you for using our service! 🌟
"""
        
        await update.message.reply_text(about_text)
    except Exception as e:
        logging.error(f"About error: {e}")
        await update.message.reply_text("❌ An error occurred.")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Help command"""
    user_id = update.effective_user.id
    is_admin = user_id in ADMIN_IDS
    
    try:
        help_text = f"""❓ Help & Support

🚀 Getting Started:
1. Send a .py file to host a bot
2. Choose to add requirements.txt or skip
3. Use My Bots button to manage your bots
4. Check My Stats for your statistics

📦 Module Installation:
• Upload requirements.txt when asked
• One module per line (requests, flask, etc.)
• Auto-installed for your bot
• Can add later from My Bots menu

🤖 Bot Management:
• Stop - Stop a running bot
• Start - Start a stopped bot
• Logs - View bot logs
• Restart - Restart a bot
• Delete - Remove bot
• Add Requirements - Add modules later

💎 Premium:
• Get code from admin
• Use /redeem CODE
• Host multiple bots

⚠️ Rules:
• No illegal content
• No spam bots
• No mining or DDoS

📞 Support:
• Contact: {ADMIN_DISPLAY}
• Include your User ID

🔄 Status:
• 🟢 Running - Bot is active
• 🔴 Stopped - Bot is not running
• 📦 Has requirements installed
"""
        
        if is_admin:
            help_text += """

👑 Admin Commands:
/admin - Open admin panel
/gen - Generate code
/banuser - Ban user
/unbanuser - Unban user
/broadcast - Send message
"""
        
        await update.message.reply_text(help_text)
    except Exception as e:
        logging.error(f"Help error: {e}")
        await update.message.reply_text("❌ An error occurred.")

# ==================== MESSAGE HANDLER ====================
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle regular text messages"""
    if not update.message or not update.message.text:
        return
    
    text = update.message.text
    user_id = update.effective_user.id
    
    try:
        if text == "🤖 My Bots":
            await my_bots(update, context)
        elif text == "📊 My Stats":
            await my_stats(update, context)
        elif text == "🎫 Redeem Code":
            await update.message.reply_text("Use /redeem CODE to redeem a premium code.")
        elif text == "📞 Contact Admin":
            await contact_admin(update, context)
        elif text == "ℹ️ About":
            await about(update, context)
        elif text == "❓ Help":
            await help_command(update, context)
        elif text == "⚙️ Admin Panel" and user_id in ADMIN_IDS:
            await admin_panel(update, context)
        elif text == "📋 All Bots" and user_id in ADMIN_IDS:
            total = c.execute("SELECT COUNT(*) FROM bots").fetchone()[0]
            running = c.execute("SELECT COUNT(*) FROM bots WHERE status='running'").fetchone()[0] or 0
            req = c.execute("SELECT COUNT(*) FROM requirements").fetchone()[0]
            await update.message.reply_text(f"📋 Bots\n\nTotal: {total}\nRunning: {running}\nStopped: {total - running}\nWith Requirements: {req}")
        elif text == "👥 All Users" and user_id in ADMIN_IDS:
            total = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            banned = c.execute("SELECT COUNT(*) FROM users WHERE banned=1").fetchone()[0] or 0
            await update.message.reply_text(f"👥 Users\n\nTotal: {total}\nBanned: {banned}\nActive: {total - banned}")
        else:
            await update.message.reply_text("❓ Unknown command. Use /help")
    except Exception as e:
        logging.error(f"Message error: {e}")
        await update.message.reply_text("❌ An error occurred.")

# ==================== ERROR HANDLER ====================
async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle errors"""
    logging.error(f"Error: {context.error}")

# ==================== MAIN FUNCTION ====================
def main():
    """Main function to start the bot"""
    application = Application.builder().token(BOT_TOKEN).build()
    
    # Add command handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("mybots", my_bots))
    application.add_handler(CommandHandler("stats", my_stats))
    application.add_handler(CommandHandler("redeem", redeem_code))
    application.add_handler(CommandHandler("contact", contact_admin))
    application.add_handler(CommandHandler("about", about))
    application.add_handler(CommandHandler("help", help_command))
    
    # Admin commands
    application.add_handler(CommandHandler("admin", admin_panel))
    application.add_handler(CommandHandler("gen", gen_code))
    application.add_handler(CommandHandler("banuser", ban_user))
    application.add_handler(CommandHandler("unbanuser", unban_user))
    application.add_handler(CommandHandler("broadcast", broadcast))
    
    # Callback handlers
    application.add_handler(CallbackQueryHandler(bot_control_callback, pattern="^(stop_|start_|logs_|restart_|delete_|addreq_)"))
    application.add_handler(CallbackQueryHandler(requirements_callback, pattern="^(req_|skip_)"))
    application.add_handler(CallbackQueryHandler(admin_callback, pattern="^admin_"))
    
    # Message handlers
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_handler(MessageHandler(filters.Document.ALL, handle_file))
    
    # Error handler
    application.add_error_handler(error_handler)
    
    # Start bot
    logging.info("Bot started with Auto Module Installer!")
    print("""
    ╔══════════════════════════════════════╗
    ║  Professor Host Bot - WITH MODULES  ║
    ║    Auto Module Installer Active     ║
    ╚══════════════════════════════════════╝
    """)
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()