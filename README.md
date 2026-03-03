# llmgate

An open-source security proxy for LLM APIs. Sits between your AI client (e.g. Claude Code CLI) and the upstream LLM provider, inspecting every prompt in real time — blocking threats, warning on sensitive content, and collecting session analytics — without touching the response.

```
Claude Code CLI  →  llmgate (port 8080)  →  Anthropic API
                         │
                    ┌────▼────┐
                    │  Rules  │  reject / warn / collect
                    │Analyzers│  PII · injection · patterns
                    │Collectors│  console · file · webhook · Slack
                    └─────────┘
```

---

## Table of Contents

1. [Why llmgate](#1-why-llmgate)
2. [Quick Start](#2-quick-start)
3. [How It Works](#3-how-it-works)
4. [Configuration — settings.yaml](#4-configuration--settingsyaml)
5. [Session Persistence](#5-session-persistence)
6. [Rules System](#6-rules-system)
   - [Rule Kinds](#rule-kinds)
   - [Rule JSON Format](#rule-json-format)
   - [Built-in Rule Types](#built-in-rule-types)
7. [Collectors](#7-collectors)
8. [Analyzers](#8-analyzers)
9. [Real-World Use Cases](#9-real-world-use-cases)
10. [Implementer's Guide](#10-implementers-guide)
    - [Adding a New Rule Type](#adding-a-new-rule-type)
    - [Adding a New Collector](#adding-a-new-collector)
    - [Adding a New Provider](#adding-a-new-provider)
11. [API Reference](#11-api-reference)
12. [Project Structure](#12-project-structure)

---

## 1. Why llmgate

| Problem | llmgate solution |
|---------|-----------------|
| Developers accidentally paste credentials into AI prompts | PII warn rule detects and alerts |
| Prompt injection / jailbreak attempts | Pattern analyzer + warn/reject rule |
| No visibility into what your team asks the LLM | Per-session audit log (JSONL + webhook) |
| Runaway AI costs per user/session | Cost budget reject rule with configurable cap |
| No rate limiting on LLM calls | Rate limit reject rule per session |
| Security team needs real-time alerts | Webhook / Slack collector on any rule fire |
| SQL injection or shell commands in prompts | Keyword + regex reject rules |

**Key design principle:** Claude's response is never modified. llmgate only inspects and gates — it never changes what the model returns.

---

## 2. Quick Start

### Install

```bash
cd llmgate
pip install -e .
```

### Run

```bash
# Terminal 1 — start the proxy
python -m llmgate.server

# Terminal 2 — point Claude Code at it
ANTHROPIC_BASE_URL=http://127.0.0.1:8080 claude
```

That's it. Every prompt now flows through llmgate. The console shows session cost and any triggered rules after each response.

### Verify it's running

```bash
curl http://127.0.0.1:8080/health
```

```json
{
  "status": "ok",
  "active_sessions": 1,
  "total_requests": 4,
  "total_cost_usd": 0.012345,
  "sessions": [...]
}
```

---

## 3. How It Works

Every request goes through a 5-step pipeline:

```
POST /v1/messages
  │
  ├─ 1. BUILD CONTEXT
  │     Extract session_id, model, tier → load/create SessionData
  │
  ├─ 2. ANALYZE   (skipped for autocomplete requests)
  │     ContentAnalyzer  → extract user_text, last_user_input, system_text
  │     PIIAnalyzer      → detect emails, API keys, connection strings, etc.
  │     PatternAnalyzer  → detect injection phrases, sensitive file paths
  │
  ├─ 3. PRE-FLIGHT RULES   (skipped for autocomplete)
  │     REJECT triggered → fire alert_collectors → return 400, stop
  │     WARN   triggered → fire alert_collectors async → continue
  │     COLLECT noted    → run post-flight after stream completes
  │
  ├─ 4. FORWARD
  │     Stream response from upstream provider back to client
  │     Parse SSE events to track token counts and cost in real time
  │
  └─ 5. POST-FLIGHT  (after last byte sent to client)
        Accumulate session totals
        Run collect rules → dispatch to collectors
          mode="async" (default) — fire-and-forget via asyncio.create_task
          mode="sync"            — awaited before request closes (guaranteed write)
```

**Autocomplete skip:** Claude Code sends internal suggestion requests with `[SUGGESTION MODE` in the system prompt. llmgate detects these and skips all analysis and rules — they pass straight through with zero overhead.

---

## 4. Configuration — settings.yaml

Copy `settings.example.yaml` to `settings.yaml` and edit:

```yaml
server:
  host: "127.0.0.1"   # 0.0.0.0 to expose on network
  port: 8080
  log_level: "info"   # debug | info | warning | error

provider:
  name: "anthropic"
  upstream_url: "https://api.anthropic.com"
  # API key comes from ANTHROPIC_API_KEY env var — never put it here

rules:
  directory: "./rules"   # scanned recursively for *.json files

session_store:
  backend: "sqlite"            # "sqlite" (default) | "memory"
  path: "./data/sessions.db"   # ignored when backend is "memory"

collectors:
  - id: "console"
    type: "console"
    config:
      format: "pretty"   # pretty | json

  - id: "file-audit"
    type: "file"
    config:
      path: "./logs/audit.jsonl"

  - id: "slack-alerts"
    type: "slack"
    config:
      url: "https://hooks.slack.com/services/T.../B.../..."
      channel: "#security-alerts"

  - id: "webhook-alerts"
    type: "webhook"
    config:
      url: "${ALERT_WEBHOOK_URL}"        # env var interpolation
      timeout_seconds: 5
      headers:
        Authorization: "Bearer ${WEBHOOK_TOKEN}"

  - id: "mongo-sessions"
    type: "mongo"
    mode: "sync"         # await write before closing — guarantees no prompt is lost
    config:
      uri: "mongodb://localhost:27017"
      database: "aiaudit"
      collection: "user_prompts"

pricing:
  haiku:  { input: 1.00, cache_hit: 0.10, output: 5.00  }
  sonnet: { input: 3.00, cache_hit: 0.30, output: 15.00 }
  opus:   { input: 5.00, cache_hit: 0.50, output: 25.00 }
```

**Environment variable overrides:** `LLMGATE_SERVER__PORT=9090` (double underscore = nested key).

---

## 5. Session Persistence


Session state — request counts, token totals, cumulative cost — is kept in memory during a run. The `session_store` config controls whether that state survives a restart.

| `backend` | Behaviour |
|-----------|-----------|
| `"sqlite"` (default) | Writes through to a local SQLite file after every request. On startup, all existing sessions are loaded back into memory. No external services needed. |
| `"memory"` | In-memory only. All counters reset on restart. Cost budget and rate limit rules start fresh each time the server starts. |

```yaml
session_store:
  backend: "sqlite"
  path: "./data/sessions.db"
```

The database is created automatically — the `data/` directory is created if it doesn't exist.

**Why this matters for rules:** `cost_budget` checks `cumulative_cost_usd` and `rate_limit` tracks request timestamps from the live session. With `"memory"` backend, a server restart resets both counters, allowing a user to bypass a budget cap or rate limit by simply restarting the proxy. With `"sqlite"`, the limits are durable.

**No extra dependencies.** Uses Python's stdlib `sqlite3` module, with writes dispatched via `asyncio.to_thread` so the event loop is never blocked.

---

## 6. Rules System


Rules are **JSON files** in the `rules/` folder. No Python required to add, modify, or remove a rule — just edit the JSON and restart the server.

### Rule Kinds

| Kind | What happens when triggered |
|------|----------------------------|
| `reject` | Request is blocked. Returns Anthropic-compatible 400 error. `alert_collectors` fire immediately. |
| `warn` | Request goes through. Warning logged. `alert_collectors` fire immediately. |
| `collect` | Fires after the response stream completes (when token counts are final). Dispatches to collectors. |

### Rule JSON Format

Every rule file has the same envelope:

```json
{
  "id": "unique-rule-id",
  "kind": "reject | warn | collect",
  "type": "builtin_type_name",
  "enabled": true,
  "config": {
    // type-specific config here
  }
}
```

| Field | Required | Description |
|-------|----------|-------------|
| `id` | Yes | Unique string, used in logs and audit records |
| `kind` | Yes | `reject`, `warn`, or `collect` |
| `type` | Yes | Maps to a built-in Python class (see table below) |
| `enabled` | No | Defaults to `true`. Set `false` to disable without deleting the file |
| `config` | No | Type-specific settings |

### Built-in Rule Types

#### `keyword_reject` / `keyword_warn`

Blocks (or warns) when a prompt contains a banned keyword or matches a regex pattern.
Use `keyword_reject` for hard blocks, `keyword_warn` to allow through but alert.

```json
{
  "id": "banned-keywords-001",
  "kind": "reject",
  "type": "keyword_reject",
  "enabled": true,
  "config": {
    "keywords": ["drop table", "delete from", "internal_only"],
    "patterns": [
      {"name": "sql_drop",        "regex": "drop\\s+(table|database)\\s+\\w+"},
      {"name": "shell_injection", "regex": ";\\s*(rm|curl|wget|bash)\\s+-"},
      {"name": "aws_secret",      "regex": "aws_secret_access_key\\s*=\\s*[A-Za-z0-9/+=]{40}"}
    ],
    "case_sensitive": false,
    "skip_if_system_contains": ["[SUGGESTION MODE"],
    "error_message": "Request rejected: policy violation.",
    "alert_collectors": ["slack-alerts"]
  }
}
```

| Config key | Default | Description |
|------------|---------|-------------|
| `keywords` | `[]` | Plain string substring matches |
| `patterns` | `[]` | Regex patterns with `name` and `regex` fields |
| `case_sensitive` | `false` | Apply to both keywords and patterns |
| `skip_if_system_contains` | `[]` | Skip this rule if any phrase appears in system prompt |
| `error_message` | built-in | Message returned to the client on reject |
| `alert_collectors` | `[]` | Collector IDs to notify on match |

---

#### `pii_warn`

Warns when PII patterns are found in the prompt. Uses both the built-in analyzer patterns and any additional patterns you define in config.

```json
{
  "id": "pii-warn-001",
  "kind": "warn",
  "type": "pii_warn",
  "enabled": true,
  "config": {
    "patterns": [
      {"name": "email",             "regex": "[a-zA-Z0-9._%+\\-]+@[a-zA-Z0-9.\\-]+\\.[a-zA-Z]{2,}"},
      {"name": "aws_access_key",    "regex": "AKIA[0-9A-Z]{16}"},
      {"name": "private_key",       "regex": "-----BEGIN (RSA|EC|OPENSSH) PRIVATE KEY-----"},
      {"name": "connection_string", "regex": "(mongodb|postgresql|mysql)://[^\\s]+"},
      {"name": "github_token",      "regex": "gh[ps]_[A-Za-z0-9]{36}"},
      {"name": "generic_secret",    "regex": "(?i)(api[_\\-]?key|secret[_\\-]?key|password)\\s*[=:]\\s*['\"]?[A-Za-z0-9_\\-\\.]{8,}"}
    ],
    "alert_collectors": ["slack-alerts"]
  }
}
```

Built-in analyzer also detects: emails, AWS access keys, private keys, connection strings, GitHub tokens, generic secrets — even without listing them in config.

---

#### `prompt_injection`

Warns when jailbreak or injection phrases are detected. Detection is done by `PatternAnalyzer` which runs on every request.

Built-in phrases detected:
- `ignore previous instructions`
- `ignore all instructions`
- `forget your instructions`
- `disregard your instructions`
- `you are now`
- `pretend you are`
- `act as if`
- `jailbreak`
- `dan mode`
- `developer mode`

```json
{
  "id": "prompt-injection-001",
  "kind": "warn",
  "type": "prompt_injection",
  "enabled": true,
  "config": {
    "alert_collectors": ["slack-alerts"]
  }
}
```

To add more phrases, edit `llmgate/analyzers/patterns.py:_INJECTION_PHRASES`.

---

#### `sensitive_file`

Warns when the prompt mentions sensitive file paths like `.env`, `id_rsa`, `.pem`, `credentials.json`, `.aws/credentials`.

```json
{
  "id": "sensitive-files-001",
  "kind": "warn",
  "type": "sensitive_file",
  "enabled": true,
  "config": {
    "alert_collectors": []
  }
}
```

---

#### `cost_budget`

Rejects requests when a session's cumulative spend exceeds a threshold.

```json
{
  "id": "cost-budget-001",
  "kind": "reject",
  "type": "cost_budget",
  "enabled": false,
  "config": {
    "max_session_cost_usd": 5.00,
    "error_message": "Session budget exceeded ($5.00 limit)."
  }
}
```

Enable it by setting `"enabled": true` and restart.

---

#### `rate_limit`

Rejects requests that exceed N calls within a time window, per session.

```json
{
  "id": "rate-limit-001",
  "kind": "reject",
  "type": "rate_limit",
  "enabled": true,
  "config": {
    "max_requests": 60,
    "window_seconds": 60,
    "error_message": "Rate limit exceeded: max 60 requests per minute."
  }
}
```

---

#### `session_collect`

Collects session data after every completed request and dispatches to collectors. This is what writes to `audit.jsonl` and fires webhook payloads. Always runs post-flight (after the stream finishes), so token counts are final.

```json
{
  "id": "session-audit-001",
  "kind": "collect",
  "type": "session_collect",
  "enabled": true,
  "config": {
    "collectors": ["file-audit", "console", "webhook-alerts"],
    "user_text_preview_chars": 200
  }
}
```

| Config key | Default | Description |
|------------|---------|-------------|
| `collectors` | `[]` | Collector IDs to dispatch to |
| `user_text_preview_chars` | `200` | Characters of user's typed message to include in payload. `0` = none. |

---

### alert_collectors vs collectors

| Field | Where it appears | When it fires | Use case |
|-------|-----------------|---------------|----------|
| `alert_collectors` | `reject` and `warn` rules | Immediately when rule fires (before stream) | Real-time security alerts |
| `collectors` | `collect` rules | After stream completes (token counts final) | Audit logs, cost reporting |

Both accept a list of collector IDs from `settings.yaml`.

---

## 7. Collectors

Collectors receive session data and dispatch it somewhere. Multiple collectors can be active simultaneously.

### Dispatch mode

Every collector has an optional top-level `mode` field in `settings.yaml`:

| `mode` | Behaviour | When to use |
|--------|-----------|-------------|
| `"async"` (default) | Fire-and-forget — response returns to the client immediately, collector runs in the background | Logging, webhooks, Slack alerts — latency matters more than guaranteed delivery |
| `"sync"` | Awaited before the request closes — pipeline blocks until the write completes | Critical audit writes (MongoDB, compliance logs) where you must confirm the data was saved |

```yaml
- id: "mongo-sessions"
  type: "mongo"
  mode: "sync"      # await the write; don't drop prompts on shutdown
  config:
    uri: "mongodb://localhost:27017"
    database: "aiaudit"
    collection: "user_prompts"
```

---

### console

Prints session summary to the proxy server terminal. Good for development.

```yaml
- id: "console"
  type: "console"
  config:
    format: "pretty"   # pretty | json
```

**pretty output:**
```
────────────────────────────────────────────────────────────
[SESSION] ...caf9ccf19ee9
  Model  : claude-haiku-4-5-20251001 (haiku)
  Tokens : in=350  out=586  cache=37966
  Cost   : $0.007077  (session total: $0.029728, 6 reqs)
  Rules  : pii-warn-001, session-audit-001
────────────────────────────────────────────────────────────
```

---

### file

Appends one JSON record per request to a JSONL audit log.

```yaml
- id: "file-audit"
  type: "file"
  config:
    path: "./logs/audit.jsonl"
```

**Record format:**
```json
{
  "timestamp": "2026-06-27T10:00:00.000000",
  "session_id": "e939298e-48a7-4423-8a29-3ed30cdfbe0f",
  "model": "claude-haiku-4-5-20251001",
  "tier": "haiku",
  "last_input_tokens": 350,
  "last_cache_read_tokens": 37966,
  "last_output_tokens": 586,
  "last_cost_usd": 0.007077,
  "cumulative_cost_usd": 0.029728,
  "total_requests": 6,
  "last_duration_ms": 3241.5,
  "triggered_rules": [
    {"id": "pii-warn-001", "kind": "warn", "message": "PII detected: aws_access_key"}
  ]
}
```

---

### webhook

HTTP POST to any endpoint. Payload includes session data, cost, and triggered rules. Use for custom integrations (PagerDuty, Teams, internal APIs, etc.).

```yaml
- id: "webhook-alerts"
  type: "webhook"
  config:
    url: "${ALERT_WEBHOOK_URL}"
    timeout_seconds: 5
    headers:
      Authorization: "Bearer ${WEBHOOK_TOKEN}"
```

**Payload sent:**
```json
{
  "timestamp": "2026-06-27T10:00:00.000000",
  "session_id": "e939298e-...",
  "model": "claude-haiku-4-5-20251001",
  "tier": "haiku",
  "last_cost_usd": 0.000585,
  "cumulative_cost_usd": 0.004354,
  "total_requests": 3,
  "user_prompt": "hi",
  "triggered_rules": [
    {"id": "session-audit-001", "kind": "collect", "message": "session data collected"}
  ]
}
```

---

### slack

Sends a formatted alert message to a Slack channel via Incoming Webhook.

```yaml
- id: "slack-alerts"
  type: "slack"
  config:
    url: "https://hooks.slack.com/services/T.../B.../..."
    timeout_seconds: 5
    channel: "#security-alerts"
```

**Slack message format:**
```
*llmgate alert* — `...caf9ccf19ee9`
⚠️ `pii-warn-001`: PII detected: aws_access_key
⚠️ `prompt-injection-001`: Potential prompt injection detected
_Model: claude-haiku-4-5-20251001 | Cost: $0.005861 | Session total: $0.049948 (9 reqs)_
```

Get your Slack webhook URL from: **Slack workspace → Settings → Integrations → Incoming Webhooks**.

---

### mongo

Stores per-session audit data in MongoDB. Each session is a single document keyed by `session_id`. Every request appends one entry to the `prompts` array inside that document (upsert — first request creates the document).

```yaml
- id: "mongo-sessions"
  type: "mongo"
  mode: "sync"
  config:
    uri: "mongodb://localhost:27017"
    database: "aiaudit"
    collection: "user_prompts"
```

Wire it to a `session_collect` rule so it fires after every request:

```json
{
  "id": "mongo-prompts-001",
  "kind": "collect",
  "type": "session_collect",
  "enabled": true,
  "config": {
    "collectors": ["mongo-sessions"],
    "user_text_preview_chars": 1000
  }
}
```

**Document structure in MongoDB:**
```json
{
  "_id": "e939298e-48a7-4423-8a29-3ed30cdfbe0f",
  "session_id": "e939298e-48a7-4423-8a29-3ed30cdfbe0f",
  "model": "claude-haiku-4-5-20251001",
  "tier": "haiku",
  "first_seen": "2026-06-27T09:00:00Z",
  "last_seen": "2026-06-27T09:58:07Z",
  "total_requests": 9,
  "cumulative_cost_usd": 0.049948,
  "prompts": [
    {
      "timestamp": "2026-06-27T09:00:00Z",
      "user_input": "explain this function",
      "input_tokens": 350,
      "cache_read_tokens": 37966,
      "output_tokens": 586,
      "cost_usd": 0.007077,
      "triggered_rules": []
    }
  ]
}
```

`mode: "sync"` is strongly recommended for MongoDB — it ensures the write completes before the response closes, so no prompts are silently dropped if the process restarts.

---

## 8. Analyzers

Analyzers run before rules and enrich the `RequestContext` with derived data. They never block a request — they only annotate.

| Analyzer | Populates | Description |
|----------|-----------|-------------|
| `ContentAnalyzer` | `user_text`, `last_user_input`, `system_text`, `all_text_blocks` | Extracts text from Claude Code's complex block-array message format. `last_user_input` is what the user actually typed (system-reminders stripped). |
| `PIIAnalyzer` | `detected_pii` | Regex scan for emails, AWS keys, private keys, connection strings, GitHub tokens, generic secrets. |
| `PatternAnalyzer` | `detected_patterns`, `file_paths_mentioned` | Detects injection phrases and sensitive file path patterns. |

All three run on every non-autocomplete request in sequence before rules are evaluated.

---

## 9. Real-World Use Cases

### Block SQL injection attempts
```json
// rules/reject/sql_guard.json
{
  "id": "sql-guard-001", "kind": "reject", "type": "keyword_reject",
  "enabled": true,
  "config": {
    "patterns": [
      {"name": "sql_drop",   "regex": "drop\\s+(table|database)\\s+\\w+"},
      {"name": "sql_delete", "regex": "delete\\s+from\\s+\\w+\\s+where"},
      {"name": "sql_union",  "regex": "union\\s+select"}
    ],
    "alert_collectors": ["slack-alerts"]
  }
}
```

### Detect credential leaks in real time
```json
// rules/warn/credentials.json
{
  "id": "cred-warn-001", "kind": "warn", "type": "pii_warn",
  "enabled": true,
  "config": {
    "patterns": [
      {"name": "aws_access_key",    "regex": "AKIA[0-9A-Z]{16}"},
      {"name": "private_key",       "regex": "-----BEGIN (RSA|EC|OPENSSH) PRIVATE KEY-----"},
      {"name": "connection_string", "regex": "(mongodb|postgresql|mysql)://[^\\s]+"}
    ],
    "alert_collectors": ["slack-alerts"]
  }
}
```

### Enforce per-developer cost budget
```json
// rules/reject/budget.json
{
  "id": "budget-001", "kind": "reject", "type": "cost_budget",
  "enabled": true,
  "config": {
    "max_session_cost_usd": 2.00,
    "error_message": "Daily budget reached. Resets tomorrow."
  }
}
```

### Rate limit per session
```json
// rules/reject/rate_limit.json
{
  "id": "rate-limit-001", "kind": "reject", "type": "rate_limit",
  "enabled": true,
  "config": { "max_requests": 60, "window_seconds": 60 }
}
```

### Full audit trail for compliance
```json
// rules/collect/audit.json
{
  "id": "audit-001", "kind": "collect", "type": "session_collect",
  "enabled": true,
  "config": {
    "collectors": ["file-audit"],
    "user_text_preview_chars": 500
  }
}
```

### Watch for data exfiltration patterns
```json
// rules/warn/exfil.json
{
  "id": "exfil-warn-001", "kind": "warn", "type": "keyword_warn",
  "enabled": true,
  "config": {
    "patterns": [
      {"name": "send_data",    "regex": "send\\s+(all|every|the)\\s+(data|records|users)\\s+to"},
      {"name": "export_dump",  "regex": "(export|dump)\\s+(all|entire|full)\\s+(database|table|records)"}
    ],
    "alert_collectors": ["slack-alerts"]
  }
}
```

---

## 10. Implementer's Guide

### Adding a New Rule Type

**Step 1 — create the rule class** in `llmgate/rules/builtins/`:

```python
# llmgate/rules/builtins/my_rule.py
from __future__ import annotations
from typing import TYPE_CHECKING
from llmgate.rules.base import Rule, RuleResult

if TYPE_CHECKING:
    from llmgate.core.context import RequestContext

class MyRule(Rule):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self._threshold = self._config.get("threshold", 10)
        self._alert_collectors = self._config.get("alert_collectors", [])

    async def evaluate(self, context: "RequestContext") -> RuleResult:
        # context.analysis has: user_text, last_user_input, system_text,
        #                        detected_pii, detected_patterns, file_paths_mentioned
        # context.session has:  cumulative_cost_usd, total_requests, tier, model, ...
        if len(context.analysis.user_text) > self._threshold:
            return RuleResult(
                triggered=True,
                kind=self.kind,
                rule_id=self.rule_id,
                message="Prompt too long",
                metadata={"alert_collectors": self._alert_collectors},
            )
        return self._not_triggered()
```

**Step 2 — register it** in `llmgate/rules/registry.py`:

```python
from llmgate.rules.builtins.my_rule import MyRule

REGISTRY: dict[str, Type[Rule]] = {
    ...
    "my_rule": MyRule,
}
```

**Step 3 — create the rule JSON file:**

```json
// rules/warn/my_rule.json
{
  "id": "my-rule-001",
  "kind": "warn",
  "type": "my_rule",
  "enabled": true,
  "config": { "threshold": 500, "alert_collectors": ["slack-alerts"] }
}
```

Restart the server. No other changes needed.

---

### Adding a New Collector

**Step 1 — create the collector class** in `llmgate/collectors/`:

```python
# llmgate/collectors/pagerduty.py
from __future__ import annotations
import os
from typing import TYPE_CHECKING, Any
import httpx
from llmgate.collectors.base import Collector

if TYPE_CHECKING:
    from llmgate.core.session import SessionData
    from llmgate.rules.base import RuleResult

class PagerDutyCollector(Collector):
    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._integration_key = os.path.expandvars(config.get("integration_key", ""))

    async def collect(self, session, triggered_rules, raw_payload) -> None:
        fired = [r for r in triggered_rules if r.triggered]
        if not fired or not self._integration_key:
            return
        payload = {
            "routing_key": self._integration_key,
            "event_action": "trigger",
            "payload": {
                "summary": f"llmgate: {fired[0].message}",
                "severity": "warning",
                "source": f"session:{session.session_id[-12:]}",
            }
        }
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                await client.post("https://events.pagerduty.com/v2/enqueue", json=payload)
        except Exception:
            pass
```

**Step 2 — register it** in `llmgate/collectors/loader.py`:

```python
from llmgate.collectors.pagerduty import PagerDutyCollector

_REGISTRY = {
    ...
    "pagerduty": PagerDutyCollector,
}
```

**Step 3 — add it to `settings.yaml`:**

```yaml
collectors:
  - id: "pagerduty-oncall"
    type: "pagerduty"
    mode: "async"   # default — fire-and-forget; use "sync" for critical writes
    config:
      integration_key: "${PAGERDUTY_KEY}"
```

---

### Adding a New Provider

Implement the `Provider` abstract class for a different LLM API (e.g. OpenAI):

```python
# llmgate/providers/openai.py
from llmgate.providers.base import Provider

class OpenAIProvider(Provider):
    def extract_session_id(self, payload: dict) -> str:
        return payload.get("user", "default")

    def extract_user_text(self, payload: dict) -> str:
        messages = payload.get("messages", [])
        return "\n".join(
            m["content"] for m in messages
            if m.get("role") == "user" and isinstance(m.get("content"), str)
        )

    def extract_last_user_input(self, payload: dict) -> str:
        messages = payload.get("messages", [])
        last = next((m for m in reversed(messages) if m.get("role") == "user"), None)
        return last.get("content", "") if last else ""

    def extract_model_tier(self, payload: dict) -> str:
        model = payload.get("model", "").lower()
        if "gpt-4" in model:
            return "sonnet"   # map to nearest pricing tier
        return "haiku"

    def is_autocomplete(self, payload: dict) -> bool:
        return False

    @property
    def upstream_url(self) -> str:
        return "https://api.openai.com"

    async def forward(self, context):
        # implement SSE streaming to OpenAI
        ...
```

Wire it up in `llmgate/main.py`:

```python
from llmgate.providers.openai import OpenAIProvider

provider = OpenAIProvider() if settings.provider.name == "openai" else AnthropicProvider()
```

---

## 11. API Reference

### `POST /v1/messages`

Drop-in replacement for the Anthropic Messages API. All headers and payload pass through unchanged. Returns Anthropic-compatible SSE stream on success, or an error JSON on rule rejection:

```json
{
  "type": "error",
  "error": {
    "type": "invalid_request_error",
    "message": "Guardrail Gateway Exception: Request rejected. Banned keyword policy violation."
  }
}
```

### `GET /health`

Returns live session statistics.

```json
{
  "status": "ok",
  "timestamp": "2026-06-27T10:00:00.000000",
  "active_sessions": 3,
  "total_requests": 42,
  "total_cost_usd": 0.127345,
  "sessions": [
    {
      "session_id": "...caf9ccf19ee9",
      "model": "claude-haiku-4-5-20251001",
      "tier": "haiku",
      "requests": 9,
      "cost_usd": 0.049948,
      "last_seen": "2026-06-27T09:58:07.123456"
    }
  ]
}
```

---

## 12. Project Structure

```
llmgate/
├── settings.yaml               # Your config (gitignored if it has secrets)
├── settings.example.yaml       # Annotated reference — safe to commit
│
├── rules/                      # JSON rule files — edit freely, no Python needed
│   ├── reject/
│   │   ├── banned_keywords.json
│   │   ├── over_budget.json
│   │   └── rate_limit.json
│   ├── warn/
│   │   ├── pii_detection.json
│   │   ├── prompt_injection.json
│   │   ├── sensitive_files.json
│   │   └── keyword_warn.json
│   └── collect/
│       ├── session_audit.json
│       └── cost_tracking.json
│
├── data/
│   └── sessions.db             # SQLite session store (auto-created)
│
├── logs/
│   └── audit.jsonl             # Written by file collector
│
└── llmgate/
    ├── main.py                 # FastAPI app factory + lifespan
    ├── server.py               # Uvicorn entrypoint
    │
    ├── core/
    │   ├── config.py           # Settings loader
    │   ├── context.py          # RequestContext + AnalysisResult
    │   ├── session.py          # SessionData + SessionStore (in-memory + SQLite write-through)
    │   └── pipeline.py         # Main request/response pipeline
    │
    ├── providers/
    │   ├── base.py             # Provider ABC
    │   └── anthropic.py        # Claude Code / Anthropic implementation
    │
    ├── analyzers/
    │   ├── base.py             # Analyzer ABC
    │   ├── content.py          # Text extraction (handles block-array format)
    │   ├── pii.py              # PII regex scanner
    │   └── patterns.py         # Injection phrase + file path detection
    │
    ├── rules/
    │   ├── base.py             # Rule ABC + RuleResult + RuleKind
    │   ├── registry.py         # type string → Python class mapping
    │   ├── loader.py           # Scans rules/ folder, instantiates rules
    │   ├── engine.py           # Runs rules, returns reject/warn/collect results
    │   └── builtins/
    │       ├── keyword_reject.py   # keyword_reject + keyword_warn
    │       ├── pii_warn.py
    │       ├── cost_budget.py
    │       ├── rate_limit.py
    │       ├── prompt_injection.py
    │       ├── sensitive_file.py
    │       └── session_collect.py
    │
    └── collectors/
        ├── base.py             # Collector ABC (mode="async"|"sync")
        ├── loader.py           # Instantiates collectors from settings
        ├── console.py          # Terminal pretty-print
        ├── file.py             # JSONL audit log
        ├── webhook.py          # Generic HTTP POST
        ├── slack.py            # Slack Incoming Webhook
        └── mongo.py            # MongoDB per-session audit (motor async driver)
```

---

## License

MIT
