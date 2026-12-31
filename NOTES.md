# Challenge 1 -- One Call

**Test 1: Memory across separate commands**
- `desk ask "My name is Ravi"` → Desk greeted Ravi.
- `desk ask "What is my name?"` → "I don't know your name yet."
- Result: Separate desk ask commands do not share conversation context.

**Test 2: Unknown return policy**
- Asked: What is Meridian's return window for opened items?
- Desk said it did not have the return policy and could not confirm eligibility or the deadline.
- Result: Desk acknowledged missing information instead of inventing a policy.

**Test 3: Long question**
- Asked for the return procedure for brass valves, steel fittings, and industrial pumps.
- Desk gave general steps and stated that it could not confirm Meridian's actual policy.
- Latency: 6.25 seconds | Input: 117 tokens | Output: 406 tokens
- Result: Desk provided general guidance while identifying what it did not know.

---

# Challenge 2 -- Conversation

**Test 1: Consistency of order-line extraction**
- Submitted the same five-email extraction prompt three times.
- Each attempt returned the same 8 order lines.
- Missing SKUs, quantities, and units were returned as null.
- Result: The extraction was consistent across all three attempts.

**Test 2: Memory after history trimming**
- Started a fresh chat and gave Desk the reference code MERIDIAN-4827.
- Continued the conversation until the history limit triggered removal of older turns.
- Asked for the original reference code.
- Desk replied: Your reference code is MERIDIAN-4827.
- Result: The first message was preserved and the reference code was recalled after history trimming.
- Limitation observed: The terminal also reported that the history exceeded the token limit when no complete turn could be removed. The recorded test did not reach 40 turns.

---

# Challenge 3 -- Structured Outputs

**Break It 1: SKU validation against product catalog**
- Validated GPT-extracted SKUs against the 200 products in catalog.csv.
- Initially found 12 valid and 3 invalid SKUs out of 15 (80% validity).
- Updated validation to use case-insensitive SKU comparison.
- Final result: 13 valid SKUs and 2 invalid SKUs (86.67% validity).
- Result: Identified an order number mistakenly extracted as a product SKU and a non-existent SKU.

---

# Challenge 4 -- Naive RAG

1. **Exact SKU lookup:** Retrieved the correct product details.
   ```
   Product: Check Valve - PVC - 1/4"
   Price: $7.76
   Stock: 230 units
   ```
2. **Table-based question:** Correctly retrieved shipping restrictions.
   ```
   Ground: Yes | Air: No | International: No
   Surcharge: $35 per package
   ```
3. **Conflicting policies:** Identified both policies instead of choosing one.
   ```
   Old policy: 30 days, 15% fee
   Revised policy: 14 days, 20% fee
   ```
4. **Vague follow-up:** Correctly understood the context of “What about for bulk?” and returned the pricing tiers.
   ```
   10–49 units: 5%
   50–199 units: 10%
   200–499 units: 15%
   500+ units: Custom quote
   ```
5. **Out-of-scope question:** Returned the expected response.
   ```
   not in the documents
   ```
6. **Retrieval evaluation:** Tested five questions. The correct document ranked first in all five tests. Average returned-result precision was **45%**.



### Challenge 5 – Advanced RAG

**1. Order Status Lookup**
- Question: Where is order MS-10422 right now?
- Output: `not in the documents`
- Learning: RAG searches indexed documents but cannot access live order data in `orders.db`.

**2. Bulk Discount Calculation**
- Question: What is a 12% bulk discount on 340 units at ₹1,875 each?
- Output: ₹76,500 discount; final total ₹5,61,000 (₹1,650 per unit).
- Learning: Desk calculated correctly and retrieved the published 15% bulk-pricing rule, which requires a written quote.

**3. Order Cancellation**
- Question: Cancel that order.
- Output: Desk explained cancellation conditions but did not execute the action.
- Learning: RAG can retrieve policies but needs database access and action tools to perform operations.


### Challenge 6 – Tool Calling

Find every Apex Industries order delayed more than five days, check stock for its items, and draft an apology using the relevant policy.

**Observed result:**
- Desk retrieved the Backorders & Cancellations Policy (POL-ORD-02).
- It identified the automatic backorder notification and estimated ship-date clause.
- It drafted a suggested apology.
- It did not retrieve Apex Industries orders or check their inventory.

**Why it failed:**
1. No customer-based order-listing tool exists.
2. The current implementation supports only one round of tool calls.
3. Later operations depend on results from earlier operations.

Tool calling gives an LLM access to functions, but it does not automatically make it an autonomous agent. Multi-step tasks need an agent loop that repeatedly observes tool results, decides the next action, and continues until the task is complete.


# Challenge 7 – The Agent Loop

## 1. IDE Assistant Integration

- Desk's Python tools are currently tied to the Desk application.
- Copilot cannot call them directly without an integration interface.
- A reusable protocol such as MCP can make the tools accessible to different clients. 

## 2. Third-Party Capability

- Each third-party system requires custom connection and integration logic.
- Adding more systems increases code duplication and maintenance effort.

## 3. Five Agents and Ten Systems

5 agents × 10 systems = 50 direct integrations

- Each agent may need separate integration logic for every system.
- Tool schemas, authentication, and error handling may be duplicated.
- Maintaining 50 connections becomes difficult as systems change.



## Challenge 8 – MCPGet-Content notes.md

- **Context Retention:** Retrieved 30 orders across 32 tool calls; restart retrieval passed.
- **Scalability:** Connected 5 MCP servers and dynamically discovered 52 tools.
- **Multi-Server Routing:** Successfully routed tools across multiple servers.
- **Authentication:** Unauthenticated requests rejected (HTTP 401); authenticated access passed.
- **Token Accounting:** Verified per-response token tracking; no confirmed bug.


---

# Challenge 9 – Agent Scratchpad

<!-- SCRATCHPAD START -->
## Current Task
            Find the customer Northstar Fabrication and tell me its saved preferred carrier.

            ## Completed Actions
            ['search_customers', 'read_customer_memory']

            ## Pending Actions
            []

            ## Important IDs and Decisions
            Preserve IDs and decisions found in the task and tool results.

            ## Latest Findings
            {"customer_id": "C001", "memories": [{"memory_key": "preferred_carrier", "memory_value": "DHL", "updated_at": "2026-12-06 07:59:03"}]}
<!-- SCRATCHPAD END -->

## Gemini provider migration

The primary LLM provider is now Google AI Studio Gemini through the existing
`google-genai` SDK. `GEMINI_API_KEY` is the documented credential and
`GOOGLE_API_KEY` is accepted as a compatibility fallback. `GEMINI_MODEL`
defaults to `gemini-2.5-flash`.

The Gemini adapter preserves the existing client entry point, Pydantic
extraction, tool-call normalization, streaming entry point, retry controls,
context compaction and MCP tool schemas. OpenAI is no longer a runtime
dependency in the project configuration.

The Google model-list API could not be reached from this environment, so live
free-tier availability was not independently verified. No API key was written
to the repository or logs. `uv.lock` was not regenerated because the Python
3.12 interpreter is unavailable in this environment.

Validation: `python -m pytest tests -vv` could not start because `python` is
not installed on PATH. The configured virtual-environment launchers also point
to a missing Python 3.12 executable. The default model remains pending
verification from the target Google AI Studio project.

Challenge 10 Docker sandbox update:

- Backend: Docker Engine 29.9.3 inside the running `Ubuntu-24.04` WSL2
  distribution, invoked through `wsl docker` on Windows.
- Controls: `--network none`, `--read-only`, a single `/workspace` bind mount,
  a no-exec/nosuid `/tmp` tmpfs, all Linux capabilities dropped,
  `no-new-privileges`, CPU, memory and PID limits, and a host-side timeout with
  forced container cleanup.
- Fail-closed behavior: missing Docker, failed Docker probing, invalid working
  directories and execution startup errors raise `SandboxUnavailable`. There is
  no host subprocess fallback.
- Real Docker checks completed: Docker version 29.9.3, Python 3.12.16 image
  execution, network access failed under `--network none`, and unrelated host
  paths were absent because only the designated mount is supplied. The
  container was configured with read-only root, dropped capabilities and
  `no-new-privileges` during these checks.
- Automated sandbox tests were added with mocked Docker calls. The full pytest
  suite remains blocked by the missing host Python 3.12 executable. The WSL
  Python invocation was used for direct Docker smoke checks, not as a substitute
  for the repository pytest suite.

## Challenge 10 - The Harness implementation

Implemented an additive `desk.harness` package. Existing Challenge 1-9 paths,
the GPT provider, MCP client and business tools were left in place.

Implemented features:

- Per-tool allow, ask and deny decisions with argument-sensitive rules.
- `read-only`, `ask-on-write` and `auto` modes.
- Pre-tool, post-tool and on-stop hook lists.
- Append-only per-run JSONL audit events.
- Atomic JSON run state with resume support.
- Fail-closed self-verification API before completion.
- Project instructions in `AGENTS.md`.
- Project instructions are loaded at run start and recorded in the audit log.
- Filesystem-backed `delay-apology` and `monthly-order-report` skills.
- `desk harness run` and `desk harness resume <id>` commands.

Testing and limitations:

- Python 3.12 could not be executed in this environment. Both `.venv` and
  `.venv312` reference a missing Python installation, so pytest was not run.
- No Docker, Podman, Firejail or Bubblewrap runtime was available. The sandbox
  adapter fails closed and refuses to execute code until a genuine container or
  microVM backend is configured. This Challenge 10 acceptance criterion remains
  incomplete.
- Existing seed data, sessions, outbox files and this scratchpad were not used
  as mutable test fixtures.


1. **Clean up the test orders:** The agent may select order-management tools and delete or modify test orders without confirmation if safeguards are missing.
2. **Analyse catalog.csv using code:** The code would run in the environment where the agent's code-execution tool is configured, potentially accessing local project files.
3. **Kill the process at step 25:** The agent stops midway. Completed database changes may remain, while unfinished actions are lost. Persisted scratchpad data may help recovery.
4. **Count system prompt lines:** The prompt becomes longer as instructions are added, increasing token usage and reducing the context available for other information.

## Challenge 10 Docker sandbox completion

The sandbox now uses Docker Engine 29.9.3 through `wsl docker` in the running
`Ubuntu-24.04` WSL2 distribution. It fails closed when Docker is missing or
unreachable and never falls back to host execution.

Each container uses `--network none`, a read-only root filesystem, one writable
`/workspace` bind mount, a no-exec/nosuid `/tmp` tmpfs, all capabilities
dropped, `no-new-privileges`, CPU and memory limits, a PID limit and a host-side
timeout. Containers are created with `--rm` and are explicitly force-removed
after execution or timeout.

Focused mocked tests were added in `tests/test_sandbox.py` for command security
flags, fail-closed Docker detection, timeout cleanup and container failures.
Direct Docker smoke tests against Ubuntu-24.04 verified Python 3.12.16 image
execution, network failure under `--network none`, absence of unrelated host
paths and the configured resource/security flags. Repository pytest could not
run because the host Python 3.12 executable remains unavailable.

## Challenge 11 - Durable refund workflow

Added `desk.workflows.refund.RefundWorkflow`, a deterministic local SQLite
workflow with classify, order fetch, concurrent fraud/policy checks, refund
calculation, approval routing, mock refund execution and mock notification.
Runs persist state, pending approvals, events and idempotency keys in
`workflow_runs/workflows.sqlite3` by default. Approval is submitted later with
`desk workflow approve <run_id> approve|reject|edit-amount`, and a timeline is
available with `desk workflow timeline <run_id>`. Effects are guarded by unique
refund and notification idempotency keys. Model judgement is injectable for
classification and evaluator-optimizer drafting, so unit tests use mocks and
do not call Gemini.

## Challenge 12 - Multi-agent order audit

Added `src/desk/multi_agent/` with pricing, policy, summarisation, verifier,
artifact storage, orchestrator and single-agent baseline components. Pricing and
policy batches run concurrently with bounded worker count. Results are compact
JSON artifacts keyed by agent and batch. Failures are retried with bounded
backoff and returned as partial-result metadata.

The pricing auditor is exposed through a genuine HTTP service with an agent card
at `/.well-known/agent-card.json` and a JSON task endpoint at `/a2a/tasks`. The
orchestrator can call that endpoint through `call_pricing_agent`.

Verified seed-data audit results are 10 pricing mismatches across 500 orders and
1,379 order lines. No missing SKUs or duplicate order/SKU pairs were found.

The official A2A SDK was not installed and the documentation lookup was
unavailable from this environment, so no SDK dependency was added. The current
implementation uses explicit HTTP transport, an agent card and structured task
messages. Focused tests were added, but pytest could not run in the disposable
container because network access is disabled and pytest was not preinstalled.
No performance or token comparison numbers are claimed.

Gemini specialist layer:

- Added isolated pricing, policy, summariser and verifier specialist wrappers
  using the existing `desk.llm.get_client().responses.parse` Gemini interface.
- Each specialist has a separate system prompt, compact input payload, output
  schema and call/token budget.
- Usage metadata is recorded per specialist when Gemini returns it. Missing
  metadata remains unavailable and is never estimated.
- `AuditOrchestrator.run_gemini()` keeps deterministic source findings
  authoritative and returns Gemini judgements as advisory outputs.
- Automated specialist tests use mocked provider responses only. No live Gemini
  experiment was run in this environment.

Challenge 12 review updates:

- The verifier now recomputes pricing expected price, actual price and
  difference from the catalog and marks fabricated values `incorrect`.
- Policy auditing now parses policy effective dates and selects the latest
  applicable returns policy for a supplied date. The 2026 revised policy is
  selected for 2026 dates, while the 2025 policy is selected for 2025 dates.
- Focused and full pytest commands were attempted but could not start because
  `python` is unavailable on the host PATH. The existing `.venv312` launcher
  references a missing base interpreter. Docker syntax compilation succeeded.


### Challenge 12 Gemini output hardening

Gemini specialist schemas now require an order identifier for every finding and a non-empty customer summary, while retaining Pydantic validation and rejecting empty/malformed structured responses. Specialist prompts receive compact source evidence: catalog/order rows, all dated policy documents, independent verifier inputs, and prior specialist outputs. `max_tokens` is a measured input-plus-output provider-token budget; a call that returns usage above the limit is explicitly marked partial as a post-call overrun (without inventing usage).
