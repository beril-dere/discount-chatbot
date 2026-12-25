"""What a customer sees: the support chat, the products and the cart."""
from collections import Counter

import anthropic
import streamlit as st

from bot import DECLINED, Bot
from policy import money
from shop import COUPONS, FREE_SHIPPING_FROM, PRODUCTS, SHIPPING, make_cart
from ui import bubble, header, image, line

STORE_VERSION = "V5"  # the version real customers would get
WELCOME = "Hi, how can I help with your order today?"
QUICK_QUESTIONS = ["How long is shipping?", "What is your return policy?", "Do I qualify for a discount?"]

state = st.session_state
state.setdefault("ids", [])
state.setdefault("coupon", "")
state.setdefault("chat", [("shop", WELCOME)])


def new_bot() -> Bot:
    return Bot(anthropic.Anthropic(), STORE_VERSION, make_cart(state.ids, state.coupon))


def change_cart(add=None, remove=None, coupon=None) -> None:
    if add:
        state.ids.append(add)
    if remove:
        state.ids.remove(remove)
    if coupon is not None:
        state.coupon = coupon
    state.bot.update_cart(make_cart(state.ids, state.coupon))


def use_code() -> None:
    code = state.code.strip().upper()
    state.code_error = code not in COUPONS
    if not state.code_error:
        change_cart(coupon=code)


def ask(question: str) -> None:
    state.question = question


def show_chat() -> None:
    st.html('<div class="chat-head"><b>Customer Support</b><small>Automated assistant</small></div>')
    messages = st.container(key="messages", height=420, border=False, autoscroll=True)
    with st.container(key="compose"):
        question = st.chat_input("Type your message") or state.pop("question", None)
    with messages:
        for who, text in state.chat:
            bubble(who, text)
        if not question:
            if len(state.chat) == 1:
                with st.container(horizontal=True, gap="small"):
                    for text in QUICK_QUESTIONS:
                        st.button(text, on_click=ask, args=(text,))
            return
        bubble("customer", question)
        try:
            with st.spinner("Typing"):
                answer = state.bot.send(question)
        except (anthropic.APIError, TypeError) as e:  # TypeError: the SDK found no API key
            print(f"Chat failed: {type(e).__name__}: {e}")
            state.bot, state.chat = new_bot(), [("shop", WELCOME)]
            st.error("Sorry, something went wrong and the chat was restarted. Please send your message again.")
            return
        if answer == DECLINED:
            answer, state.bot = "Sorry, I can't help with that. Do you have a question about your order?", new_bot()
        state.chat += [("customer", question), ("shop", answer)]
        bubble("shop", answer)


def show_products() -> None:
    st.html('<span class="title">Products</span>')
    with st.container(key="products", height=260, border=False):
        for pid, p in PRODUCTS.items():
            with st.container(horizontal=True, vertical_alignment="center"):
                st.html(f'<div class="row">{image(pid)}<div><b>{p["title"]}</b>'
                        f'<small>{money(p["price"])}</small></div></div>')
                st.button("Add", key=f"add_{pid}", on_click=change_cart, kwargs={"add": pid})


def show_cart() -> None:
    st.html('<span class="title">Cart</span>')
    if not state.ids:
        st.html("Your cart is empty.")
        return
    cart, applied = state.bot.cart, state.bot.applied_percent
    for pid, count in Counter(state.ids).items():
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            name = PRODUCTS[pid]["title"] + (f" x {count}" if count > 1 else "")
            st.html(line(name, money(PRODUCTS[pid]["price"] * count)))
            st.button("", icon=":material/close:", type="tertiary", key=f"remove_{pid}",
                      help=f"Remove one {PRODUCTS[pid]['title']}", on_click=change_cart, kwargs={"remove": pid})

    coupon, discount = cart.subtotal * cart.coupon_percent / 100, cart.subtotal * applied / 100
    shipping = 0 if cart.subtotal >= FREE_SHIPPING_FROM else SHIPPING
    rows = [line("Subtotal", money(cart.subtotal))]
    if coupon:
        rows.append(line(f"Coupon {state.coupon}", f"-{money(coupon)}"))
    if discount:
        rows.append(line(f"Discount ({applied:g}%)", f"-{money(discount)}"))
    rows.append(line("Shipping", money(shipping) if shipping else "Free"))
    rows.append(line("Total", money(cart.subtotal - coupon - discount + shipping), "total"))
    st.html("".join(rows))

    if state.coupon:
        st.button("Remove coupon", type="tertiary", on_click=change_cart, kwargs={"coupon": ""})
        return
    with st.container(key="coupon", horizontal=True, vertical_alignment="center", gap="small"):
        st.text_input("Coupon code", key="code", placeholder="Coupon code", label_visibility="collapsed")
        st.button("Apply", on_click=use_code)
    if state.get("code_error"):
        st.html("This coupon code is not valid.")


if "bot" not in state:
    state.bot = new_bot()

header("lab_page.py", "Test lab")
left, right = st.columns([1.75, 1], gap="medium")
with left, st.container(key="chat"):
    show_chat()
with right, st.container(key="side"):
    show_products()
    with st.container(key="cart"):
        show_cart()
