# Support triage

An AI support agent for an online store. A customer describes a problem, and the agent records a ticket, alerts the operations team when it is urgent, and drafts an email that a person must approve.

It is a Python rebuild of my first version, [n8n-MCP](https://github.com/kartikchauhan2300-Wuji/n8n-MCP), which was built entirely in n8n.

## Live demo

**[Try it here](https://support-triage-agent-kartik.streamlit.app/)**. Use made-up details only: your messages go to Google's Gemini API, and no real email is sent.

**Usage limits**

- **2 uses per visitor.** A use is a request where the agent runs tools.
- At most 6 messages per visitor, and 500 characters per message.
- At most 40 messages a day across all visitors.
- The free-tier quota can run out sooner.
- The app sleeps when idle, so it may take a minute to wake.

**Token expiry**

| Where | Token lasts | Who issues it |
|---|---|---|
| Live demo | 5 minutes, issued for each message | The app, automatically |
| Running it yourself | 12 hours | You, with `python issue_token.py` |

## How it works

```text
Customer message
      |
      v
Gemini agent  ---- signed token ---->  MCP server
                                          |
                    +---------------------+---------------------+
                    |                     |                     |
              create_ticket          notify_ops        send_customer_email
                    |                     |                     |
               Excel sheet         email (Mailpit)       approval queue
                                                                |
                                                        a person approves
                                                                |
                                                         email (Mailpit)
```

1. The Gemini model reads the message and chooses which tools to call.
2. Every call goes to an MCP server over Streamable HTTP with a signed token (JWT) that expires.
3. The server checks the token, then checks that it carries the permission for that tool.
4. Each tool validates its input before doing anything.
5. Customer emails wait in a queue. The agent has no tool that can approve them.

For delayed orders, priority follows the delay:

| Days late | Priority | Operations alerted |
|---|---|---|
| 1 | Low | No |
| 2-3 | Medium | No |
| 4 or more | High | Yes |

Other problems, such as damage, are rated by the model.

## Authentication token

The agent must present a token before the MCP server will run any tool.

1. Run `python issue_token.py`. The first time, it creates a signing secret in `.env.server`. Each time, it writes a new token to `.env` as `MCP_TOKEN`.
2. Start the server. The agent sends the token with every request, so there is nothing to copy by hand.
3. **The token expires after 12 hours.** After that the server answers `401 Unauthorized`. Run `python issue_token.py` again; you do not need to restart anything.

To issue a narrower or shorter token:

```powershell
python issue_token.py --hours 1 --scopes tickets:write
```

| Permission | Allows |
|---|---|
| `tickets:write` | `create_ticket` |
| `ops:notify` | `notify_ops` |
| `email:request` | `send_customer_email` |

Never commit `.env` or `.env.server`.

## Demo mode

A version that is safe to host publicly. In it:

- Each visitor gets their own temporary tickets and emails, held in memory.
- No email is sent. Messages appear in an inbox inside the app.
- Each visitor gets **2 uses** (requests where the agent runs tools), and at most 6 messages. There is also a daily cap for all visitors.
- The MCP server runs inside the app, and issues each visitor a token that lasts 5 minutes. You do not run `issue_token.py`.

Try it locally:

```powershell
streamlit run app.py --server.address 127.0.0.1 -- --demo
```

To host it on Streamlit Community Cloud, choose Python 3.13 and add these secrets:

```toml
GEMINI_API_KEY = "your key, from a project without billing"
DEMO_MODE = "1"
```

The per-visitor limit resets if the page is reloaded, and the daily cap resets if the app restarts. The free-tier quota is the final limit.

## What changed from the first version

| | First version (n8n) | This version |
|---|---|---|
| Built with | n8n workflows | Python |
| Transport | SSE | Streamable HTTP |
| Authentication | One fixed bearer token | Expiring tokens with a permission per tool |
| Tickets | n8n data table | Excel file |
| Customer email | Approval step inside the email workflow | The drafted text is sent only after approval in the interface |
| Email addresses | Instruction in the prompt | Also checked in code: the customer must have typed it |
| Priority | Left to the model | Fixed rules for delays |
| Interface | n8n chat | Customer chat, tickets and approvals pages |
| Tests | Manual | Automated tests and a [test log](TEST_LOG.md) |

## Limits

This runs on a **free-tier Gemini model** (`gemini-3.5-flash-lite`), so:

- Request limits are low, and replies can take a while.
- A small model can misread a message or skip a step. The priority rules live in its instructions, so they are not guaranteed.
- Google may use free-tier content to improve its products. Only use made-up customer data.

It is also a local demo:

- The interface has no login, and customers and staff share one app.
- Tokens are signed by a local script, not issued by an OAuth server.
- Excel suits a demo, not many users at once.
- Email goes to Mailpit, a local test inbox, and only to `@example.com` addresses.

## How it would differ in production

Two separate interfaces with separate logins:

| Customer portal | Staff console |
|---|---|
| Sign in and chat about their own orders | Review, edit, approve or reject emails |
| See the status of their own tickets | See, assign and close all tickets |
| No view of tools or other customers | View an audit log of every agent action |

Behind them:

- Order and ownership checks, so a customer can only act on their own orders.
- A database in place of the Excel file.
- An identity provider (OAuth) issuing short-lived tokens.
- A real email service.
- A paid model tier, with an evaluation set run before every prompt or model change.
- Rate limiting and monitoring.

## Run it locally

Needs Python 3.13, [Mailpit](https://mailpit.axllent.org/) and a Gemini API key.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # then add GEMINI_API_KEY
python issue_token.py            # valid for 12 hours
python server.py
```

In a second terminal:

```powershell
.\.venv\Scripts\Activate.ps1
streamlit run app.py --server.address 127.0.0.1
```

## Tests

```powershell
pip install pytest
python -m pytest tests           # offline tests, needs Mailpit
python tests/live_check.py       # live scenarios; stop server.py first; rewrites TEST_LOG.md
```

Results are in [TEST_LOG.md](TEST_LOG.md).

**You can check the test log yourself** by running these commands with your own Gemini key. The offline tests should all pass. The live scenarios call a real model, so their results can differ from run to run.

## Development note

This project was built with AI assistance.

Thank you for reading!
