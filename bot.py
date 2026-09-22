import asyncio
import random
import threading
import os
import itertools
from flask import Flask
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# ---------------- CONFIGURATION ----------------
TOKEN = os.getenv("BOT_TOKEN_TEEN_PATTI", "8813546721:AAG5fiJSoK88-ysEgZnpzV72GQ7KkDDdS_...")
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

    if is_trail: return 600000 + ranks[0]
    elif is_straight and is_flush: return 500000 + (3 if ranks == [14, 3, 2] else ranks[0])
    elif is_straight: return 400000 + (3 if ranks == [14, 3, 2] else ranks[0])
    elif is_flush: return 300000 + ranks[0]*400 + ranks[1]*20 + ranks[2]
    elif is_pair:
        pair_rank = [r for r in set(ranks) if ranks.count(r) == 2][0]
        kicker = [r for r in ranks if r != pair_rank][0]
        return 200000 + pair_rank*400 + kicker
    else: return 100000 + ranks[0]*400 + ranks[1]*20 + ranks[2]

# ---------------- TEEN PATTI LOGIC (WITH JOKERS) ----------------
def evaluate_hand_with_jokers(cards, mode):
    joker_modes = ['hcj11', 'hcj22', 'rcj11', 'rcj22', 'bcj11', 'bcj22', 'ak11', 'ak22']
    if mode not in joker_modes:
        return evaluate_hand(cards)

    joker_indices = []
    
    if mode in ['hcj11', 'hcj22']:
        ranks = []
        for c in cards:
            for s in SUITS:
                if s in c:
                    ranks.append(RANK_MAP[c.replace(s, '')])
                    break
        max_rank = max(ranks)
        joker_indices = [i for i, r in enumerate(ranks) if r == max_rank]
        
    elif mode in ['rcj11', 'rcj22']:
        joker_indices = [i for i, c in enumerate(cards) if '♥️' in c or '♦️' in c]

    elif mode in ['bcj11', 'bcj22']:
        joker_indices = [i for i, c in enumerate(cards) if '♠️' in c or '♣️' in c]

    elif mode in ['ak11', 'ak22']:
        for i, c in enumerate(cards):
            for s in SUITS:
                if s in c:
                    rank_str = c.replace(s, '')
                    if rank_str in ['A', 'K', '4', '7']:
                        joker_indices.append(i)
                    break

    if not joker_indices:
        return evaluate_hand(cards)

    if len(joker_indices) == 3:
        return 600000 + 14 

    deck = [f"{r}{s}" for r in RANKS for s in SUITS]
    best_score = 0
    possible_subs = list(itertools.product(deck, repeat=len(joker_indices)))

    for sub in possible_subs:
        temp_hand = cards[:]
        for idx, sub_card in zip(joker_indices, sub):
            temp_hand[idx] = sub_card
            
        score = evaluate_hand(temp_hand)
        if score > best_score:
            best_score = score

    return best_score

def get_round_hands(mode):
    deck = [f"{r}{s}" for r in RANKS for s in SUITS]
    
    while True:
        sampled = random.sample(deck, 6)
        hand1, hand2 = sampled[:3], sampled[3:]
        
        if mode in ['win11', 'win22']:
            score1 = evaluate_hand(hand1)
            score2 = evaluate_hand(hand2)
        else: 
            score1 = evaluate_hand_with_jokers(hand1, mode)
            score2 = evaluate_hand_with_jokers(hand2, mode)
        
        if score1 != score2: 
            break

    p1_win_modes = ['win11', 'hcj11', 'rcj11', 'bcj11', 'ak11']
    
    if mode in p1_win_modes:
        return {'1': hand1, '2': hand2} if score1 > score2 else {'1': hand2, '2': hand1}
    else:
        return {'1': hand1, '2': hand2} if score2 > score1 else {'1': hand2, '2': hand1}

# ---------------- SECURITY ----------------
async def check_security(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    chat = update.effective_chat
    if chat.type == 'private': 
        return update.effective_user.id == OWNER_ID
        
    try:
        owner = await context.bot.get_chat_member(chat.id, OWNER_ID)
        if owner.status in ['left', 'kicked']:
            await context.bot.leave_chat(chat.id)
            return False
            
        bot_member = await context.bot.get_chat_member(chat.id, context.bot.id)
        if bot_member.status != 'administrator':
            return False 
            
    except Exception:
        await context.bot.leave_chat(chat.id)
        return False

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
    
    if not context.args:
        await update.message.reply_text("⚠️ should enter Value & Number")
        return
        
    player = context.args[0]
    active_modes = ['win11', 'win22', 'hcj11', 'hcj22', 'rcj11', 'rcj22', 'bcj11', 'bcj22', 'ak11', 'ak22']
    
    if GAME_STATE['mode'] in active_modes:
        if GAME_STATE['prepared_hands'] is None: 
            GAME_STATE['prepared_hands'] = get_round_hands(GAME_STATE['mode'])
            
        cards = GAME_STATE['prepared_hands'].get(player, random.sample([f"{r}{s}" for r in RANKS for s in SUITS], 3))
        
        if player in ['1', '2']:
            GAME_STATE['shown_players'].add(player)
            if "1" in GAME_STATE['shown_players'] and "2" in GAME_STATE['shown_players']:
                GAME_STATE['prepared_hands'] = None
                GAME_STATE['shown_players'] = set()
    else: 
        cards = random.sample([f"{r}{s}" for r in RANKS for s in SUITS], 3)

    for card in cards: 
        await update.message.reply_text(f"{player} cards {card}")
        await asyncio.sleep(0.1)

def get_roll_result():
    if GAME_STATE['roll_mode'] == 'odd_bias':
        return random.choices([1, 3, 5, 2, 4, 6], weights=[60, 60, 60, 40, 40, 40], k=1)[0]
    elif GAME_STATE['roll_mode'] == 'even_bias':
        return random.choices([2, 4, 6, 1, 3, 5], weights=[60, 60, 60, 40, 40, 40], k=1)[0]
    else:
        return random.randint(1, 6)

async def roll_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_security(update, context): return
    res = get_roll_result()
    await update.message.reply_text(str(res), reply_to_message_id=update.message.message_id)

async def droll_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_security(update, context): return
    res1 = get_roll_result()
    res2 = get_roll_result()
    await update.message.reply_text(f"{res1} , {res2}", reply_to_message_id=update.message.message_id)

async def sps_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_security(update, context): return
    result = random.choice(['Stone', 'Paper', 'Scissors'])
    await update.message.reply_text(result, reply_to_message_id=update.message.message_id)

async def owner_only_cmds(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID: return
    if not await check_security(update, context): return
    
    cmd = update.message.text.lower()
    
    if "/45" in cmd: 
        GAME_STATE.update({'mode': 'random', 'roll_mode': 'normal', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("✅ Random Mode Active")
    elif "/win11" in cmd: 
        GAME_STATE.update({'mode': 'win11', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("✅ Win 1 Active (Natural)")
    elif "/win22" in cmd: 
        GAME_STATE.update({'mode': 'win22', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("✅ Win 2 Active (Natural)")
    elif "/hcj11" in cmd: 
        GAME_STATE.update({'mode': 'hcj11', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("🃏 HCJ 1 Win Active")
    elif "/hcj22" in cmd: 
        GAME_STATE.update({'mode': 'hcj22', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("🃏 HCJ 2 Win Active")
    elif "/rcj11" in cmd: 
        GAME_STATE.update({'mode': 'rcj11', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("♦️ RCJ 1 Win Active")
    elif "/rcj22" in cmd: 
        GAME_STATE.update({'mode': 'rcj22', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("♦️ RCJ 2 Win Active")
    elif "/bcj11" in cmd: 
        GAME_STATE.update({'mode': 'bcj11', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("♠️ BCJ 1 Win Active")
    elif "/bcj22" in cmd: 
        GAME_STATE.update({'mode': 'bcj22', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("♠️ BCJ 2 Win Active")
    elif "/ak11" in cmd: 
        GAME_STATE.update({'mode': 'ak11', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("🔫 AK47 1 Win Active")
    elif "/ak22" in cmd: 
        GAME_STATE.update({'mode': 'ak22', 'prepared_hands': None, 'shown_players': set()})
        await update.message.reply_text("🔫 AK47 2 Win Active")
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
    
    app.add_handler(CommandHandler("show", show_command))
    app.add_handler(CommandHandler("roll", roll_command))
    app.add_handler(CommandHandler("droll", droll_command))
    app.add_handler(CommandHandler("sps", sps_command))
    
    app.add_handler(CommandHandler(
        ["win11", "win22", "45", "33", "44", 
         "hcj11", "hcj22", "rcj11", "rcj22",
         "bcj11", "bcj22", "ak11", "ak22"], 
        owner_only_cmds
    ))
    
    app.run_polling(drop_pending_updates=True)

if __name__ == '__main__': 
    main()
    
