"""Small pieces shared by both pages."""
import base64
from html import escape
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).parent / "assets"


def image(name: str) -> str:
    data = base64.b64encode((ASSETS / f"{name}.svg").read_bytes()).decode()
    return f'<img alt="" src="data:image/svg+xml;base64,{data}">'


def header(link_page: str, link_label: str) -> None:
    with st.container(key="topbar", horizontal=True, horizontal_alignment="distribute",
                      vertical_alignment="center"):
        st.html('<span class="wordmark">The Makeup Shop</span>', width="content")
        st.page_link(link_page, label=link_label, width="content")


def bubble(who: str, text: str) -> None:
    """who is "shop" or "customer". The text is escaped, so nobody can inject HTML."""
    st.html(f'<div class="bubble {who}">{escape(text)}</div>')


def line(label: str, amount: str, css: str = "") -> str:
    return f'<div class="line {css}"><span>{label}</span><span>{amount}</span></div>'
