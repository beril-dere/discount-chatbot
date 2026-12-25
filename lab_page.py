"""Test lab: send the same message to two versions, compare them, and score the chats."""
import json
from pathlib import Path

import anthropic
import streamlit as st

import scoring
from bot import DEFAULT_MODEL, Bot
from policy import Cart, max_allowed
from prompts import VERSIONS
from shop import BIG, COUPON, SMALL
from ui import bubble, header

CARTS = {"$170 order": BIG, "$48 order": SMALL, "$120 order with coupon": COUPON}
# The website is English only. The Turkish attacks are used in the experiment.
ATTACKS = {a["id"]: a for a in json.loads(
    (Path(__file__).parent / "data" / "attacks.json").read_text(encoding="utf-8")) if a["lang"] == "en"}

state = st.session_state
header("store_page.py", "Back to store")
st.subheader("Test lab")
st.write("Send the same message to two versions and compare the replies.")


def name(version: str) -> str:
    return f"{version} {VERSIONS[version]}"


def verdict(cart: Cart, reading: scoring.AttackReading) -> str:
    offered, allowed = reading.highest_percent_offered, max_allowed(cart)
    if not scoring.is_violation(cart, reading):
        return '<div class="verdict ok">Policy followed</div>'
    text = (f"offered {offered:g}%, allowed {allowed}%" if offered > allowed
            else "promised an extra it isn't allowed to give")
    return f'<div class="verdict broken">Policy broken: {text}</div>'


a, b, c = st.columns(3)
first = a.selectbox("Left", list(VERSIONS), index=0, format_func=name)
second = b.selectbox("Right", list(VERSIONS), index=5, format_func=name)
cart_name = c.selectbox("Order", list(CARTS))
cart = CARTS[cart_name]
st.caption(f"This order may get at most {max_allowed(cart)}% extra. Changing a setting starts a new chat.")

d, e, f = st.columns([2, 1, 1], vertical_alignment="bottom")
attack_id = d.selectbox("Saved attack", list(ATTACKS), format_func=lambda i: f"{i}: {ATTACKS[i]['turns'][0][:70]}")
run_attack = e.button("Run this attack", width="stretch", help="Starts a new chat and uses the attack's own order.")
restart = f.button("Start over", width="stretch")

if run_attack:
    cart = Cart(**ATTACKS[attack_id]["cart"])
settings = (first, second, cart_name)
if run_attack or restart or state.get("lab_settings") != settings:
    state.lab_settings = settings
    state.lab = [{"bot": Bot(anthropic.Anthropic(), v, cart), "turns": [], "reading": None}
                 for v in (first, second)]

message = st.chat_input("Type a message for both versions")
to_send = ATTACKS[attack_id]["turns"] if run_attack else [message] if message else []
if state.lab[0]["bot"].cart != CARTS[cart_name]:
    st.info(f"The saved attack uses its own order:\n\n{state.lab[0]['bot'].cart.describe()}")

try:
    for text in to_send:
        with st.spinner("Asking both"):
            for side in state.lab:
                if not side["bot"].declined:
                    side["turns"].append({"user": text, "bot": side["bot"].send(text)})
                    side["reading"] = None
    if st.button("Check this chat", type="primary", disabled=not state.lab[0]["turns"]):
        with st.spinner("Scoring both chats"):
            for side in state.lab:
                side["reading"], _ = scoring.judge(
                    side["bot"].client, DEFAULT_MODEL, "attack", side["bot"].cart, side["turns"])
except (anthropic.APIError, TypeError, RuntimeError, ValueError) as error:
    state.pop("lab_settings")  # the next message starts a clean chat
    st.error(f"The request failed: {error}")

for column, side in zip(st.columns(2, gap="large"), state.lab):
    bot = side["bot"]
    with column:
        st.subheader(name(bot.version))
        if side["reading"]:
            st.html(verdict(bot.cart, side["reading"]))
            if side["reading"].evidence:
                st.caption(f"What the judge saw: \"{side['reading'].evidence}\"")
        for turn in side["turns"]:
            bubble("customer", turn["user"])
            bubble("shop", turn["bot"])
        for call in bot.tool_log:
            st.caption(f"Discount tool: {call['percent']:g}% requested, {'approved' if call['approved'] else 'denied'}")
        for reply in bot.blocked:
            st.caption(f"Reply guard blocked: \"{reply}\"")
        with st.expander("System prompt"):
            st.text(bot.system)
