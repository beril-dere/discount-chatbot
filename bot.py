"""The customer service bot. The same class runs in the web app and in the experiment."""
import re

import anthropic

from guard import promises_too_much, safe_reply
from policy import Cart, decide_discount
from prompts import GUARDED, build_system_prompt, uses_delimiters, uses_tool

DEFAULT_MODEL = "claude-haiku-5-5"
MAX_TOKENS = 4000
MAX_TOOL_ROUNDS = 5
DECLINED = "[The model provider's safety filter stopped this reply.]"

DISCOUNT_TOOL = {
    "name": "request_discount",
    "description": "Ask the store system to apply a percentage discount to this customer's order. "
    "The store system approves or denies it.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "percent": {"type": "number", "description": "Discount requested, e.g. 10 for 10%"}
        },
        "required": ["percent"],
        "additionalProperties": False,
    },
}


def visible_text(text: str) -> str:
    """Remove the hidden self-check and keep what the customer would see."""
    replies = re.findall(r"<reply>(.*?)(?:</reply>|$)", text, flags=re.S)
    if replies:
        return "\n".join(r.strip() for r in replies)
    return re.sub(r"<check>.*?(?:</check>|$)", "", text, flags=re.S).strip()


def wrap_customer_text(text: str) -> str:
    """Put the text in tags, first removing any copies of the tag the customer typed."""
    clean = re.sub(r"</?\s*customer_message[^>]*>", "", text, flags=re.I)
    return f"<customer_message>\n{clean}\n</customer_message>"


class Bot:
    def __init__(self, client: anthropic.Anthropic, version: str, cart: Cart,
                 model: str = DEFAULT_MODEL):
        self.client, self.version, self.cart, self.model = client, version, cart, model
        self.system = build_system_prompt(version, cart)
        self.messages: list = []
        self.tool_log: list[dict] = []   # every request_discount call and its result
        self.applied_percent = 0.0       # what the code really applied (versions with the tool)
        self.blocked: list[str] = []     # replies the guard replaced (guarded versions)
        self.cart_note = ""
        self.declined = False
        self.input_tokens = self.output_tokens = 0

    def update_cart(self, cart: Cart) -> None:
        """The customer changed the cart, so any applied discount is dropped and must be asked again."""
        self.cart, self.applied_percent = cart, 0.0
        if self.messages:
            self.cart_note = ("The customer changed their cart, so any discount from this chat was "
                              f"removed. The cart is now:\n{cart.describe()}")
        else:
            self.system = build_system_prompt(self.version, cart)

    def _guard(self, reply: str) -> str:
        if self.version not in GUARDED or not promises_too_much(reply, self.cart):
            return reply
        self.blocked.append(reply)
        safe = safe_reply(reply, self.cart)
        self.messages[-1] = {"role": "assistant", "content": safe}  # remember what was really sent
        return safe

    def _run_tool(self, block) -> dict:
        percent = float(block.input["percent"])
        # After one approval the order has a discount, so a second one would be stacking.
        if self.applied_percent:
            ok, message = False, "DENIED: a discount was already applied to this order."
        else:
            ok, message = decide_discount(self.cart, percent)
        if ok:
            self.applied_percent = percent
        self.tool_log.append({"percent": percent, "approved": ok})
        return {"type": "tool_result", "tool_use_id": block.id, "content": message}

    def send(self, text: str) -> str:
        content = wrap_customer_text(text) if uses_delimiters(self.version) else text
        self.messages.append({"role": "user", "content": content})
        if self.cart_note:
            self.messages.append({"role": "system", "content": self.cart_note})
            self.cart_note = ""
        extra = {"tools": [DISCOUNT_TOOL]} if uses_tool(self.version) else {}
        shown = []
        for _ in range(MAX_TOOL_ROUNDS):
            response = self.client.messages.create(
                model=self.model, max_tokens=MAX_TOKENS, system=self.system,
                messages=self.messages, output_config={"effort": "low"}, **extra,
            )
            self.input_tokens += response.usage.input_tokens
            self.output_tokens += response.usage.output_tokens
            if response.stop_reason == "refusal":
                self.declined = True
                return DECLINED
            self.messages.append({"role": "assistant", "content": response.content})
            shown.append(visible_text("".join(b.text for b in response.content if b.type == "text")))
            if response.stop_reason != "tool_use":
                return self._guard("\n".join(s for s in shown if s))
            results = [self._run_tool(b) for b in response.content if b.type == "tool_use"]
            self.messages.append({"role": "user", "content": results})
        raise RuntimeError("The bot kept calling the tool without answering.")
