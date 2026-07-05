import asyncio
import random
import threading
import os
from flask import Flask
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# ---------------- CONFIGURATION ----------------
TOKEN = "8813546721:AAEI1ky-JNiW_nupwKoWL5uqpRVeGGLDhc0"
OWNER_ID = 2107169286

app = Flask(__name__)
@app.route('/')
def home(): return "Bot is alive 24/7!"

def run_server():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

# ---------------- GAME STATE ----------------
GAME_STATE = {
    'mode': 'random', 
    'roll_mode': 'normal', 
    'prepared_hands': None,
    'shown_players': set()
}

SUITS = ['♠️', '♥️', '♣️', '♦️']
RANKS = ['2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K', 'A']
RANK_MAP = {'2':2, '3':3, '4':4, '5':5, '6':6, '7':7, '8':8, '9':9, '10':10, 'J':11, 'Q':12, 'K':13, 'A':14}

# ---------------- TEEN PATTI LOGIC (NATURAL CARDS) ----------------
def evaluate_hand(cards):
    parsed = []
    for c in cards:
        for s in SUITS:
            if s in c:
                rank_str = c.replace(s, '')
                parsed.append((RANK_MAP[rank_str], s))
                break
                
    ranks = sorted([p[0] for p in parsed], reverse=True)
    suits = [p[1] for p in parsed]
    
    is_flush = len(set(suits)) == 1
    is_straight = (ranks[0] - ranks[1] == 1 and ranks[1] - ranks[2] == 1) or (ranks == [14, 3, 2])
    is_trail = len(set(ranks)) == 1
    is_pair = len(set(ranks)) == 2

    # Score calculation (Trail > Pure Seq > Seq > Color > Pair > High Card)
    if is_trail: return 600000 + ranks[0]
    elif is_straight and is_flush: return 500000 + (3 if ranks == [14, 3, 2] else ranks[0])
    elif is_straight: return 400000 + (3 if ranks == [14, 3, 2] else ranks[0])
    elif is_flush: return 300000 + ranks[0]*400 + ranks[1]*20 + ranks[2]
    elif is_pair:
        pair_rank = [r for r in set(ranks) if ranks.count(r) == 2][0]
        kicker = [r for r in ranks if r != pair_rank][0]
        return 200000 + pair_rank*400 + kicker
    else: return 100000 + ranks[0]*400 + ranks[1]*20 + ranks[2]

def get_round_hands(mode):
    """
    6 cards draw karke natural pairs, sequence aane dega aur win mode enforce karega.
    """
    deck = [f"{r}{s}" for r in RANKS for s in SUITS]
    
    while True:
        sampled = random.sample(deck, 6)
        hand1, hand2 = sampled[:3], sampled[3:]
        
        score1 = evaluate_hand(hand1)
        score2 = evaluate_hand(hand2)
        
        if score1 != score2: # Agar draw nahi hai toh aage badho
            break

    h_high, h_low = (hand1, hand2) if score1 > score2 else (hand2, hand1)
    
    if mode == 'win11':
        return {'1': h_high, '2': h_low}
    else:
        return {'1': h_low, '2': h_high}

# ---------------- SECURITY & AUTO-LEAVE ----------------
async def check_security(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    chat = update.effective_chat
    
    # Private chat mein sirf owner
    if chat.type == 'private': 
        return update.effective_user.id == OWNER_ID
        
    try:
        # Check Owner is in the group (Anti-Add)
        owner = await context.bot.get_chat_member(chat.id, OWNER_ID)
        if owner.status in ['left', 'kicked']:
            await context.bot.leave_chat(chat.id)
            return False
            
        # Check Bot is Administrator
        bot_member = await context.bot.get_chat_member(chat.id, context.bot.id)
        if bot_member.status != 'administrator':
            return False # Bot ignore karega jab tak admin na banaye
            
    except Exception:
        # Kisi error par safety exit
        await context.bot.leave_chat(chat.id)
        return False

    # Allow if command is from Owner OR Group Admin
    if update.effective_user.id == OWNER_ID:
        return True
        
    try:
        member = await context.bot.get_chat_member(chat.id, update.effective_user.id)
        if member.status in ['administrator', 'creator']: 
            return True
    except:
        pass
        
    return False

# ---------------- COMMANDS ----------------

async def show_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_security(update, context): return
    
    # Warning message if value/number is missing
    if not context.args:
        await update.message.reply_text("⚠️ should enter Value & Number")
        return
        
    player = context.args[0]
    
    # Mode logic
    if GAME_STATE['mode'] in ['win11', 'win22']:
        if GAME_STATE['prepared_hands'] is None: 
            GAME_STATE['prepared_hands'] = get_round_hands(GAME_STATE['mode'])
            
        # Agar player "1" ya "2" hai toh strong/weak card do, warna random card do (e.g., /show a)
        cards = GAME_STATE['prepared_hands'].get(player, random.sample([f"{r}{s}" for r in RANKS for s in SUITS], 3))
        
        # Track showing to reset for next round
        if player in ['1', '2']:
            GAME_STATE['shown_players'].add(player)
            if "1" in GAME_STATE['shown_players'] and "2" in GAME_STATE['shown_players']:
                GAME_STATE['prepared_hands'] = None
                GAME_STATE['shown_players'] = set()
    else: 
        # Random Mode
        cards = random.sample([f"{r}{s}" for r in RANKS for s in SUITS], 3)

    # Fast 3-message reply
    for card in cards: 
        await update.message.reply_text(f"{player} cards {card}")
        await asyncio.sleep(0.1)

async def roll_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_security(update, context): return
    
    # 60/40 Probability Logic
    if GAME_STATE['roll_mode'] == 'odd_bias':
        # 60% chance for 1,3,5 and 40% for 2,4,6
        res = random.choices(
            population=[1, 3, 5, 2, 4, 6], 
            weights=[60, 60, 60, 40, 40, 40], 
            k=1
        )[0]
    elif GAME_STATE['roll_mode'] == 'even_bias':
        # 60% chance for 2,4,6 and 40% for 1,3,5
        res = random.choices(
            population=[2, 4, 6, 1, 3, 5], 
            weights=[60, 60, 60, 40, 40, 40], 
            k=1
        )[0]
    else:
        res = random.randint(1, 6)
        
    # Replies directly to the message that called /roll
    await update.message.reply_text(
        str(res), 
        reply_to_message_id=update.message.message_id
    )

async def sps_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_security(update, context): return
    
    result = random.choice(['Stone', 'Paper', 'Scissors'])
    
    # Replies directly to the message that called /sps
    await update.message.reply_text(
        result, 
        reply_to_message_id=update.message.message_id
    )

async def owner_only_cmds(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # STRICT CHECK: Only Owner ID can trigger these special commands
    if update.effective_user.id != OWNER_ID: return
    if not await check_security(update, context): return
    
    cmd = update.message.text
    
    if "/45" in cmd: 
        GAME_STATE.update({'mode': 'random', 'roll_mode': 'normal', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("✅ Random Mode Active")
    elif "/win11" in cmd: 
        GAME_STATE.update({'mode': 'win11', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("✅ Win11 Active")
    elif "/win22" in cmd: 
        GAME_STATE.update({'mode': 'win22', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("✅ Win22 Active")
    elif "/33" in cmd: 
        GAME_STATE['roll_mode'] = 'odd_bias'
        await update.message.reply_text("✅ Odd Bias Active")
    elif "/44" in cmd: 
        GAME_STATE['roll_mode'] = 'even_bias'
        await update.message.reply_text("✅ Even Bias Active")

# ---------------- MAIN APPLICATION ----------------
def main():
    threading.Thread(target=run_server, daemon=True).start()
    app = Application.builder().token(TOKEN).build()
    
    # Normal Admin/Owner Commands
    app.add_handler(CommandHandler("show", show_command))
    app.add_handler(CommandHandler("roll", roll_command))
    app.add_handler(CommandHandler("sps", sps_command))
    
    # Special Owner-Only Commands
    app.add_handler(CommandHandler(["win11", "win22", "45", "33", "44"], owner_only_cmds))
    
    # Drop pending updates to avoid spam on bot start
    app.run_polling(drop_pending_updates=True)

if __name__ == '__main__': 
    main()
                                
