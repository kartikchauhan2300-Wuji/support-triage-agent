"""The support agent: Gemini chooses tools, and the tools are called through MCP."""

import json
import os
from dataclasses import dataclass, field

import httpx2
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from support import config

SYSTEM_PROMPT = """You are a customer support assistant for an online store.

Rules:
1. Use the tools to act. Never claim you did something unless a tool result confirms it.
2. If the customer message has no order number, ask for it and call no tool.
3. For a problem with an order, call create_ticket with category (shipping, refund, damage or other) and priority (low, medium or high).
   Do this straight away. Never ask the customer's permission to create a ticket, even if you must refuse another part of their request.
4. If priority is high, also call notify_ops.
   Create the ticket (and send any alert) before dealing with email. A missing or unusable email address never stops you creating the ticket.
   For a late or delayed order, the number of days late decides the priority, and also the severity of any alert:
   1 day = low; 2 or 3 days = medium; 4 days or more = high.
   This applies however the customer words it (a week = 7 days). If they do not say how late it is, ask before calling a tool.
5. To email a customer, use send_customer_email. Only use an email address the customer gave you; never invent one.
6. Call one tool at a time and read the result before the next step.
7. If a tool returns status invalid_input or failed, say so plainly. Do not retry more than once.
8. Never promise a refund. Refunds need human approval.
9. A customer email with status pending_approval has NOT been sent. Say that it is waiting for review.
Keep replies short."""

MAX_STEPS = 6


@dataclass
class Turn:
    reply: str = ""
    trace: list[dict] = field(default_factory=list)
    history: list = field(default_factory=list)


def _customer_gave_address(address: str, history: list) -> bool:
    """Rule 5 enforced in code: the recipient must appear in something the customer typed."""
    wanted = address.strip().lower()
    typed = " ".join(
        part.text for content in history if content.role == "user" for part in content.parts or [] if part.text
    ).lower()
    words = (word.strip(".,;:!?()<>[]\"'") for word in typed.split())
    return bool(wanted) and wanted in words


async def _call_tool(client: Client, name: str, args: dict, history: list) -> dict:
    if name == "send_customer_email" and not _customer_gave_address(str(args.get("to", "")), history):
        return {"status": "failed", "message": "Blocked: the customer did not give that email address."}
    result = await client.call_tool(name, args)
    if not result.is_error and isinstance(result.structured_content, dict):
        return result.structured_content
    text = " ".join(getattr(block, "text", "") for block in result.content)
    return {"status": "failed" if result.is_error else "ok", "message": text or json.dumps(None)}


async def run_turn(message: str, history: list, token: str | None = None) -> Turn:
    """Handle one customer message. `history` is the previous Turn.history, or an empty list.

    `token` is passed by the demo, which issues one per visitor. Otherwise it is read from .env.
    """
    load_dotenv(config.ENV_FILE, override=True)  # picks up a newly issued token
    api_key = os.getenv("GEMINI_API_KEY")
    token = token or os.getenv("MCP_TOKEN")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing from .env")
    if not token:
        raise RuntimeError("MCP_TOKEN is missing from .env. Run: python issue_token.py")

    turn = Turn(history=[*history, types.Content(role="user", parts=[types.Part(text=message)])])
    gemini = genai.Client(api_key=api_key)
    headers = {"Authorization": f"Bearer {token}"}

    async with httpx2.AsyncClient(headers=headers, timeout=30) as http:
        async with Client(streamable_http_client(config.MCP_URL, http_client=http)) as client:
            listed = await client.list_tools()
            settings = types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                tools=[
                    types.Tool(
                        function_declarations=[
                            types.FunctionDeclaration(
                                name=tool.name,
                                description=tool.description,
                                parameters_json_schema=tool.input_schema,
                            )
                            for tool in listed.tools
                        ]
                    )
                ],
                # We run the tools ourselves so that every call is checked and traced.
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            )
            await _loop(gemini, client, settings, turn)
    return turn


async def _loop(gemini: genai.Client, client: Client, settings, turn: Turn) -> None:
    model = config.PRIMARY_MODEL
    for _ in range(MAX_STEPS):
        try:
            try:
                response = await gemini.aio.models.generate_content(model=model, contents=turn.history, config=settings)
            except errors.APIError:
                if model == config.FALLBACK_MODEL:
                    raise
                model = config.FALLBACK_MODEL
                response = await gemini.aio.models.generate_content(model=model, contents=turn.history, config=settings)
        except Exception as error:  # API or network failure
            # Return what already happened so the interface can show actions taken before the failure.
            reason = getattr(error, "code", None) or type(error).__name__
            _finish(turn, f"The model request failed ({reason}). Check the steps below before retrying.")
            return

        content = response.candidates[0].content if response.candidates else None
        if content is None or not content.parts:
            _finish(turn, "The model returned an empty answer.")
            return
        # Keep the model's content unchanged: it carries signatures needed on the next call.
        turn.history.append(content)

        calls = response.function_calls
        if not calls:
            turn.reply = "".join(part.text for part in content.parts if part.text and not part.thought)
            return

        answers = []
        for call in calls:
            args = dict(call.args or {})
            try:
                result = await _call_tool(client, call.name, args, turn.history)
            except Exception as error:  # a broken tool call must not hide earlier actions
                result = {"status": "failed", "message": f"Tool call failed: {type(error).__name__}"}
            turn.trace.append({"tool": call.name, "arguments": args, "result": result})
            answers.append(
                types.Part(function_response=types.FunctionResponse(id=call.id, name=call.name, response=result))
            )
        turn.history.append(types.Content(role="user", parts=answers))

    _finish(turn, "Stopped after too many steps. Check the steps below.")


def _finish(turn: Turn, reply: str) -> None:
    turn.reply = reply
    turn.history.append(types.Content(role="model", parts=[types.Part(text=reply)]))
