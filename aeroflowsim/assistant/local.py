# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""Provider 2, "Local model": a language-model server the user already runs on THIS computer.

Written for Ollama's chat interface (default port 11434). Only addresses of this computer are allowed
(localhost, or a loopback number such as 127.0.0.1 or ::1): the text never leaves the machine. The model
must answer with the strict JSON of proposal.py; whatever else it says is discarded.
"""

from aeroflowsim.assistant import net
from aeroflowsim.assistant.config import is_local_host
from aeroflowsim.assistant.context import SchemaContext, build_messages
from aeroflowsim.assistant.proposal import AssistantError, Proposal, parse_provider_json
from aeroflowsim.assistant.provider import AssistantProvider

DEFAULT_HOST = "localhost"
DEFAULT_PORT = 11434

# Ollama reads only a few thousand tokens unless told more ("num_ctx") and silently drops the start of a
# longer prompt - with it the answer format, so every answer was discarded (2 Dec 2026 trial). The window
# is sized to the prompt: big enough to read all of it and write the answer, no bigger (a bigger window
# needs more graphics memory and spills onto the processor, about ten times slower).
CHARS_PER_TOKEN = 3.0           # JSON field lists: about 3 characters per token (measured: 41 645 -> 12 979)
# Room for the answer, and the most the model may write ("num_predict"). Real answers are 40-250 tokens
# (3 Dec 2026 trial); a model stuck in a loop wrote 51 200 tokens for 6 minutes, and another never finished in
# 30 minutes. With the cap it stops after a few seconds and the user gets a clear message.
ANSWER_TOKENS = 1024
MIN_WINDOW, MAX_WINDOW, WINDOW_STEP = 4096, 32768, 1024


def reading_window(messages, answer_tokens=ANSWER_TOKENS) -> int:
    """num_ctx for Ollama: the prompt's estimated tokens + room for the answer, rounded up."""
    tokens = sum(len(m["content"]) for m in messages) / CHARS_PER_TOKEN + answer_tokens
    window = -(-int(tokens) // WINDOW_STEP) * WINDOW_STEP
    return max(MIN_WINDOW, min(MAX_WINDOW, window))


# "think": False - "thinking" models (qwen3, Nemotron) otherwise first write a hidden chain of reasoning before the
# answer. Filling a form needs none, and it costs time on a laptop (measured in the theory manual, section 15).


def answer_layout(field_names) -> dict:
    """JSON schema of the answer, given to Ollama as "format" (structured outputs).

    Ollama then lets the model write ONLY text of this layout: {"proposals": [{field, value, unit, reason}]},
    with `field` one of the inputs it was shown. Small models otherwise often answer in their own layout
    ({"p0": 20} instead of a list): 3 of 5 answers of a 4-billion-parameter model were discarded (3 Dec 2026).
    The layout fixes only the form; every value is still checked by review.py."""
    item = {"type": "object",
            "properties": {"field": {"type": "string", "enum": sorted(set(field_names))},
                           "value": {"type": ["number", "string", "boolean"]},
                           "unit": {"type": "string"},
                           "reason": {"type": "string"}},
            "required": ["field", "value", "unit", "reason"],
            "additionalProperties": False}
    return {"type": "object",
            "properties": {"proposals": {"type": "array", "items": item}},
            "required": ["proposals"],
            "additionalProperties": False}


def local_url(host: str, port: int, path: str = "/api/chat") -> str:
    if not is_local_host(host):
        raise AssistantError(f"'{host}' is not an address of this computer. The local model must run on localhost.")
    if not (isinstance(port, int) and 1 <= port <= 65535):
        raise AssistantError("The port must be a whole number from 1 to 65535.")
    shown = f"[{host.strip('[]')}]" if ":" in host else host.strip()
    return f"http://{shown}:{port}{path}"


class LocalModelProvider(AssistantProvider):
    name = "local"
    label = "Local model"
    from_model = True

    def __init__(self, model: str, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT):
        super().__init__()
        if not str(model).strip():
            raise AssistantError("Give the name of the local model (for example the one you pulled in Ollama).")
        self.model = str(model).strip()
        self.url = local_url(host, port)                    # refuses every address that is not this computer

    def propose(self, description: str, context: SchemaContext) -> list[Proposal]:
        self.notes = []
        messages = build_messages(description, context, compact=True)
        fields = [d["field"] for d in context.definitions(compact_for=description)]     # the inputs it is shown
        return parse_provider_json(self.ask(messages, answer_layout(fields)))

    options = {}         # extra server options, e.g. {"num_gpu": 0} = processor only (measurements)

    def ask(self, messages, layout, keep_alive=None, answer_tokens=ANSWER_TOKENS) -> str:
        """One request to the local server with a forced answer layout; returns the answer text (still untrusted).

        Also used by the AI chat (aeroflowsim/chat/brains.py) with the intent layout, so that all network code stays
        in this package (net.py). answer_tokens: the cap on the answer (a drawing of the chat's Draw from words, a
        longer form, gets more: brains.DRAW_TOKENS)."""
        request = {"model": self.model, "messages": messages, "stream": False, "format": layout, "think": False,
                   "options": {"temperature": 0, "num_ctx": reading_window(messages, answer_tokens),
                               "num_predict": answer_tokens,
                               **self.options}}
        if keep_alive is not None:
            request["keep_alive"] = keep_alive
        try:
            answer = net.post_json(self.url, request, use_proxy=False)
        except AssistantError as error:
            if "HTTP 400" not in str(error):
                raise
            del request["think"]                     # a server or model that does not know "think": ask once without
            answer = net.post_json(self.url, request, use_proxy=False)
        try:
            content = answer["message"]["content"]
        except (KeyError, TypeError):
            raise AssistantError("The local server's answer has no message; it was discarded.") from None
        if isinstance(answer, dict) and answer.get("done_reason") == "length":
            raise AssistantError(f"The model wrote more than {answer_tokens} tokens without finishing (it may be "
                                 "stuck in a loop); the answer was discarded. Try again, or choose a larger model.")
        return content

    def warm_up(self, keep_alive="30m"):
        """Load the model into memory now (one tiny request), so the user's first real question is not the slow one."""
        request = {"model": self.model, "messages": [], "stream": False, "keep_alive": keep_alive}
        if self.options:
            request["options"] = dict(self.options)
        net.post_json(self.url, request, use_proxy=False)
