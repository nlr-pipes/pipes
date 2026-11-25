# AI Assistant: LLM Backend

[← Deployment overview](./README.md)

PIPES includes an optional AI assistant in a side panel. It answers questions about projects,
catalogs, docs, and config records, using read-only tools that only see what the signed-in user
is allowed to see (ADR 0017). It calls an external large language model (LLM) that you provide.

| | |
|---|---|
| **Required** | No. The assistant is off unless you configure it. |
| **Default integration** | Off |
| **Your options** | LiteLLM or any OpenAI-compatible gateway, Azure OpenAI, or turned off |

---

## Option A: turned off (default)

```bash
PIPES_ASSISTANT_BACKEND=
```

Nothing else is needed, and no data leaves your environment.

## Option B: LiteLLM / OpenAI-compatible gateway

```bash
PIPES_ASSISTANT_BACKEND=LITELLM_OPENAI
LITELLM_BASE_URL=https://llm-gateway.example.org
LITELLM_API_KEY=<secret>
LITELLM_MODEL_NAME=<model-name-as-the-gateway-exposes-it>
```

Use this with a [LiteLLM](https://docs.litellm.ai/) proxy, or any gateway that exposes an
OpenAI-compatible chat API, in front of the model provider your organization has approved.

## Option C: Azure OpenAI

```bash
PIPES_ASSISTANT_BACKEND=AZURE_OPENAI
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/
AZURE_OPENAI_API_KEY=<secret>
AZURE_OPENAI_DEPLOYMENT_NAME=<deployment>
AZURE_OPENAI_API_VERSION=<api-version>
```

Only these two values are supported. PIPES checks the value when a user opens the assistant, not
at start-up. A typo shows up as an `Unknown PIPES_ASSISTANT_BACKEND` error in the app logs, and
the assistant panel doesn't answer.

---

## Requirements

- **Outbound HTTPS** from the app hosts to the LLM endpoint.
- **WebSocket proxying** on `/ws/`, with an idle timeout of several minutes, because answers
  stream token by token ([network.md](./network.md)).
- API keys stored as secrets ([secrets.md](./secrets.md)).

## Data handling

Review this with your security or privacy office before turning the assistant on:

- A user's question, and the PIPES content the assistant's tools look up for them, is sent to the
  configured LLM endpoint. That content is limited to what the user can already see.
- The tools are read-only. The assistant can't change data.
- PIPES doesn't store conversations on the server. The conversation history lives only in the
  user's browser.
- Users agree to the AI assistant terms at registration.
