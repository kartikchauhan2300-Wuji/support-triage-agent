# Support triage

An AI support agent for an online store. A customer describes a problem, and the agent records a ticket, alerts the operations team when it is urgent, and drafts an email that a person must approve.

It is a Python rebuild of my first version, [n8n-MCP](https://github.com/kartikchauhan2300-Wuji/n8n-MCP), which was built entirely in n8n.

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
streamlit run app.py
```

## Tests

```powershell
pip install pytest
python -m pytest tests           # offline tests, needs Mailpit
python tests/live_check.py       # live scenarios; stop server.py first; rewrites TEST_LOG.md
```

Results are in [TEST_LOG.md](TEST_LOG.md).

## Development note

This project was built with AI assistance.

Thank you for reading!
