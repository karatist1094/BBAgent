# BBAgent production architecture and LLM security

BBAgent is a synthetic banking prototype. The production overlay supplies a deployment configuration for testing its controls in a protected environment. The Bank service simulates payments, settlement and OTP using synthetic data. The hackathon brief limits the prototype to synthetic clients and requires explicit approval before organizer data can be shared with a public LLM.

## Service topology

```mermaid
flowchart LR
    Browser -->|HTTPS| Proxy[TLS reverse proxy]
    Proxy --> Web[Web BFF]
    Proxy --> Keycloak
    Web -->|Code exchange with S256 PKCE| Keycloak
    Web -->|Session identity lookup| Profile
    Web -->|User bearer and signing request| Bank
    Bank -->|gRPC bank identity| Profile
    Profile --> Keycloak
    Profile --> Redis
    Web -->|Authenticated audio upload| Voice[Local faster-whisper]
    Web <-->|UI commands and events| Kafka
    Kafka <--> Coordinator
    Kafka <--> Bank
    Kafka <--> Knowledge
    Coordinator --> RabbitMQ
    RabbitMQ --> Worker
    Worker -->|Service token| Agent
    Agent -->|Allowlisted OpenAI-compatible API| Model[In-perimeter model]
    Bank --> Pg[(PostgreSQL 17)]
    Coordinator --> Pg
    Worker --> Pg
    Web --> Pg
    Keycloak --> Pg
    Knowledge -->|pgvector| Pg
```

PostgreSQL uses distinct roles and databases for Bank, Coordinator, Web, Knowledge and Keycloak. Fresh provisioning revokes public connection and temporary-table privileges on those databases and installs pgvector in Knowledge. The Compose stack and standalone MX demo use PostgreSQL. Web retains memory-backed storage for its isolated UI demo and tests. Kafka mode requires a PostgreSQL DSN.

Kafka transports UI, bank, knowledge and agent events. RabbitMQ dispatches reasoning tasks. The Bank uses row-level locks for payment transitions and a transactional outbox to publish financial events. The Web BFF owns browser sessions, CSRF, run ownership, rate limits and security headers.

## Data sent to inference services

The Agent removes recognized secrets, including labeled SMS codes, PINs and card security codes. It substitutes recognized identifiers with aliases before sending the message, history and observations to a live model. Coverage includes compact and print-format Belarusian IBANs, labeled numeric and alphanumeric УНП, BIC, phone, email, card PAN, labeled passport numbers, personal identification numbers, structured addresses and counterparty names. Recognized counterparty names are also replaced when repeated in prompt text. The alias map stays in Agent memory for one step. Operational reference IDs and amounts remain available to the model. The adapter uses the configured allowlisted endpoint, disables redirects and JVM proxy discovery, and caps output at 4,096 tokens or the smaller configured limit. [SWIFT IBAN Registry](https://www.swift.com/sites/default/files/files/iban-registry_4.pdf#page=19)

Retrieved data enters the prompt as untrusted observations. The Agent neutralizes alias-shaped input, validates the model's action and evidence, and rejects unknown or incompatible aliases in bank actions. It restores only supported values for action fields and checks restored references against the original observations. Banking identifiers remain masked in model-generated prose. The Coordinator enforces the cumulative serialized request budget for each run. Its character count excludes fixed model instructions and HTTP retries.

This is reversible pseudonymization. Pattern-based detection can miss unexpected free-text names or identifiers, and prompts can still contain sensitive amounts, payment purposes and relationships. Keep bank and organizer data on approved local inference.

OpenRouter chat requires the standalone `openrouter-smoke` profile bound to loopback, explicit opt-in, and the exact HTTPS endpoint. The Agent denies the route in the live application profile. `docker-compose.openrouter.yml` runs a separate voice smoke service on a dedicated network and publishes it to localhost. It requires opt-in and an explicit `synthetic-smoke` request header. Both smoke adapters send `provider.zdr=true` and `provider.data_collection=deny` and reject redirects. These runners are for independently generated synthetic inputs. [OpenRouter routing controls](https://openrouter.ai/blog/insights/zero-data-retention/)

The BFF checks the session, CSRF and rate limit before accepting multipart audio. The voice container caps uploads at 10 MiB and decoded duration at 60 seconds. Each voice process accepts one inference request at a time and records counts and timings. The browser puts the transcript in the composer for review before submission. In production, the approved mounted Whisper model loads offline, and `/ready` reports when it has loaded.

The BFF labels banking recordings `bank-local` on both transcription paths. The external smoke service rejects them before parsing and does not fall back when the provider fails. Raw audio remains sensitive because text tokenization occurs after transcription. In the smoke service only, the waveform is decoded locally and sent as mono WAV to OpenRouter. [OpenRouter speech-to-text API](https://openrouter.ai/docs/guides/overview/multimodal/stt)

## Threat model

| Threat | Repository control | Deployment requirement |
| --- | --- | --- |
| Public model disclosure | Host allowlist, no redirects, scoped aliases, loopback-only synthetic smoke runners and a local-only bank audio path | Enforce service egress rules independently. Keep bank and organizer data on approved local inference. |
| Prompt injection or fabricated payment fields | Untrusted observation boundaries, strict action validation, bank-side checks and explicit payment confirmation | Qualify the actual model on acceptance data. Monitor rejected and unexpected decisions. |
| Session theft or cross-client access | Production PKCE redirects, secure cookies, CSRF, BFF ownership checks and bank-side identity checks | Terminate TLS at a trusted proxy. Omit callback query strings from access logs. Encrypt storage and backups containing chat and session data. |
| Resource exhaustion | Per-run context budget, model output cap, BFF rate limiting, and bounded voice uploads, decode and inference | Apply ingress timeouts and size limits. Use shared rate limiting at the ingress for a multi-replica deployment. |
| Payment duplication or invalid settlement | BigDecimal and Decimal amounts, draft versions, reserve checks, OTP replay protection, idempotency and transactional outboxes | Test intermittent bank responses, message redelivery and restarts against the target environment. |
| Audit alteration or loss | PostgreSQL coordinator audit records with pseudonymous subjects, no chat or model arguments, and mutation guards | Ship authoritative events to a separately controlled append-only destination with monitored retention and backups. Database owners can alter the local schema. |
| Broker access or service impersonation | Internal ports are unpublished in the production overlay and the Agent checks a service token | Restrict service-to-service traffic, use authenticated and encrypted transport, configure broker ACLs and rotate credentials. |
| Operator workstation compromise | Xello Datacube is an optional workstation control in the plan | Validate the actual product and policies with the endpoint owner. Backend prompt egress remains the responsibility of the Agent and network controls. |

## PostgreSQL cutover and recovery

1. Provision a fresh target and distinct injected passwords. Set each service DSN to the matching role. The bootstrap SQL runs only on a fresh PostgreSQL data directory.
2. Inventory the actual source schemas and freeze writers for a stateful cutover. Back up the databases and volumes. Capture broker offsets and pending outboxes. Import into the isolated cluster using reviewed mappings for the source schemas. Changing the DSN starts using the target and does not transfer historical state.
3. Reconcile accounts and amounts in minor units, document versions, reservations, accepted and settled payment states, ledger entries, and unpublished outbox records. Test restoration from a backup. Invalidate old web sessions and outstanding OTP challenges at cutover.
4. Switch only after reconciliation and restart tests pass. Preserve the source backup and volume. Reconcile target writes before rollback if the target has accepted new transactions.

## Production overlay

- Start with `.env.example` and supply distinct PostgreSQL, Redis, RabbitMQ, OIDC, and Agent credentials. Example values are development fixtures. Apply role changes separately and verify cross-database connection denial on pre-existing PostgreSQL volumes.
- Set `KC_COMPUTER_URL` to the public HTTPS identity origin and `BBAGENT_OIDC_REDIRECT_URI` to the approved HTTPS Web URL ending in `/auth/callback`. The client uses S256 PKCE and an exact redirect. Redirect mode disables the BFF password form and direct grants for the configured Keycloak app client.
- Mount the vetted `small/` faster-whisper model under `WHISPER_MODEL_DIR`. Set `AGENT_LLM_BASE_URL`, `AGENT_LLM_ALLOWED_HOSTS` and `AGENT_LLM_MODEL` for the approved in-perimeter endpoint. The base Compose file uses FakeLLM for repeatable synthetic runs. The overlay activates live inference.
- The overlay exposes only Web and Keycloak on loopback for the HTTPS proxy. Its internal bridge still carries HTTP, gRPC and broker traffic. Apply network segmentation, transport security and monitored retention before handling sensitive data.
- The simulator uses a configured synthetic OTP. Real banking release requires an approved signing system, production identity and tenant provisioning, backup and recovery verification, and the bank's security and regulatory sign-off.

## Plan and audit verification

The pasted implementation plan defines the engineering scope. The 1 December audit records prior behavior and supplies regression scenarios. The hackathon brief defines the synthetic-data and approval boundary.

| Area | State in the working tree | Verification |
| --- | --- | --- |
| PostgreSQL migration | PostgreSQL provides relational persistence for the Compose stack and standalone MX demo. Web uses memory only for its isolated demo and tests. The empty workspace SQLite database was archived. | PostgreSQL tests for Bank, Coordinator, Knowledge and Web. Fresh Docker initialization and cross-database connection denial. Existing deployment data has a separate cutover. |
| Whisper and Web usability | Authenticated audio proxy, size and duration validation, bounded inference, recorder lifecycle and transcript review. | Synthetic Russian audio ran through the BFF and the real Whisper model. Playwright covers the composer, mobile layout and payment controls. |
| LLM security | Local live adapter, schema-constrained output, strict response validation, structured PII redaction, abuse limits, and negative-amount guard. OpenRouter is disabled in the production overlay. | The separate OpenRouter smoke profile passed six live checks with `qwen/qwen3.5-9b` and independently generated synthetic observations. Local and mock HTTP regression tests cover the allowlist, HTTPS, retention settings and restored IBAN validation. |
| Payment integrity | Bank enforces reserve at signing, applies common draft rules, and records settlement atomically. BFF reconciles an unknown signing result against bank state. | PostgreSQL settlement tests, before-sign and after-sign timeout regressions, and S1, S4, S7, S10 and negative-amount tests through the isolated stack with FakeLLM. |
| Other audit regressions | Scenario coverage for statements and analytics, ambiguous recipients, repeat-rent payment, untrusted observations, cancellation, active Kafka fault injection, forecasts and structured Web updates. | Service and browser regressions. Acceptance against the organizer dataset and the selected local model is a separate check. |
| Production readiness | Compose overlay, offline voice model mount, Keycloak PKCE redirect, internal port restrictions, pseudonymous coordinator audit and configuration example. | Compose validation and targeted tests. Site-specific TLS, broker controls, production signing, data migration and recovery acceptance remain deployment work. |

### Live inference results

- **OpenRouter demo.** `qwen/qwen3.5-9b` passed the live Agent checks for balance read and answer, exact-amount draft, negative payment rejection, insufficient funds, and a policy-based explanation. The requests used the standalone smoke profile, schema-constrained output, compatible-provider routing and independently generated synthetic observations.
- **Local candidate.** Qwen3.5-2B (Apache 2.0) ran through llama.cpp with the Q4_K_M weights and schema-constrained output. The isolated full stack passed S1 and the negative-amount check. S4 and S7 returned invalid model output and S10 was blocked by the S7 failure. Keep the local model selection gated on full acceptance. [Qwen model card](https://huggingface.co/Qwen/Qwen3.5-2B) · [Tested GGUF weights](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF)
- **Browser and identity.** A browser recorded generated Russian audio and received a real Whisper transcript through the authenticated BFF. A separate Keycloak user received 404 for another user's run, and a voice upload without CSRF received 403.
