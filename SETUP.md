# Support triage

A Python rebuild of an n8n support agent. A Gemini model handles a customer message and acts through three tools on an MCP server.

**Status:** see `TEST_LOG.md` for the latest results. To run the tests: `pip install pytest`, start Mailpit, then `python -m pytest tests`.

## Parts

| File | Job |
|---|---|
| `server.py` | MCP server (Streamable HTTP) with `create_ticket`, `notify_ops`, `send_customer_email` |
| `issue_token.py` | Creates the signing secret and issues the agent's token |
| `support/auth.py` | Signed, expiring, scoped tokens |
| `support/agent.py` | Gemini tool-calling loop (at most 6 model steps per message) |
| `support/validation.py` | Input limits |
| `support/tickets.py` | Tickets in `data/tickets.xlsx` |
| `support/mailer.py` | Mailpit email and the approval outbox |
| `app.py` | Streamlit chat, tickets and email approvals |

## Run it (PowerShell, from this folder)

1. Start Mailpit, listening on SMTP port 1025. Its inbox is at http://127.0.0.1:8025.
2. Activate the environment: `.\.venv\Scripts\Activate.ps1`
3. Copy `.env.example` to `.env` and set `GEMINI_API_KEY`.
4. Issue a token (valid 12 hours): `python issue_token.py`
5. Start the server: `python server.py`
6. In a second terminal, start the interface: `streamlit run app.py --server.address 127.0.0.1`

## Differences from the n8n version

- The customer email sends the drafted text, after an operator approves it in the interface.
- The recipient must be an address the customer typed. This is checked in code, not only in the prompt.
- Failed sends and failed writes are reported as `failed`.
- Tokens expire and carry one permission per tool.
- The email body must not be empty.
- Customer text is stored as text in Excel, never as a formula.

## Limits

- Tokens are signed with a shared secret by a local script. This is not a full OAuth server.
- The agent and server run on one machine, so file separation of secrets is not a security boundary.
- The interface has no login and listens on this computer only.
- Gemini free-tier content may be used by Google, so use made-up customer data.
