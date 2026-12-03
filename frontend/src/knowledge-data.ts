// Knowledge Base content for P50. Quiz answers are indexed into `options`. Explanations match the implementation.

export const glossary: [string, string][] = [
  ["Supervisor", "A LangGraph node that owns the step budget and chooses the next specialist. It never calls tools itself."],
  ["Specialist agent", "A narrow worker with one job: retrieval, planning, writing or review. Each has its own file."],
  ["Routing policy", "A pure function over run state that decides the next node. It can be unit-tested without a model."],
  ["Tool gateway", "The single enforcement point in front of every tool. It applies policy, validation, approval and audit in order."],
  ["Deny by default", "A tool not in the registry, not enabled for the tenant, or outside the caller's role is refused."],
  ["Access filter", "Retrieval restricted by tenant and clearance inside the SQL query, not in the prompt."],
  ["Clearance", "The classifications a role may read: reader sees public, operator internal, approver confidential."],
  ["Untrusted data", "Retrieved text and tool metadata. It informs the model but never grants authority."],
  ["Indirect prompt injection", "Instructions hidden inside a retrieved document that try to steer the agent into an action."],
  ["Argument digest", "A SHA-256 of the exact arguments. An approval executes only if the stored arguments still match it."],
  ["Separation of duties", "The requester of a risky action cannot approve it. The approver needs the approver role."],
  ["Hash-chained audit", "Each event stores the hash of the previous one. Editing any event breaks verification."],
  ["Unknown outcome", "A write whose confirmation did not arrive before the deadline. It may have happened, so reconcile."],
  ["Idempotency key", "A caller-supplied key that makes a repeated request return the same result instead of new work."],
  ["Trace span", "A timed, named step with codes and counts. Spans never carry document text or secrets."],
  ["OWASP LLM01 and LLM06", "Prompt injection and excessive agency. The controls here address both with gates outside the model."],
];

export const tools: [string, string, string][] = [
  ["LangGraph", "Explicit supervisor graph with conditional edges. Specialists always return to the supervisor.", "Orchestration"],
  ["FastAPI + Pydantic v2", "Versioned routes, extra-forbidding request contracts and OpenAPI with examples.", "API"],
  ["SQLAlchemy 2 async + asyncpg", "Tenant-filtered repository, advisory locks for the audit chain and jsonb storage.", "Persistence"],
  ["PostgreSQL 18 + pgvector", "Native verification ran on PostgreSQL 18. Compose uses the pgvector pg16 image. Access filter runs in SQL.", "Data"],
  ["jsonschema", "Draft 2020-12 validation of tool arguments. Messages name pointers, never values.", "Validation"],
  ["prometheus-client", "Counters and histograms with bounded labels. No tenant or content labels.", "Observability"],
  ["React 19 + TypeScript + Vite", "The flow diagram, approval queue, Knowledge Base and quiz.", "Experience"],
  ["Vitest + Playwright", "Logic tests in Vitest. Browser screenshots and the smoke test in Playwright.", "Verification"],
  ["Docker Compose + Azure Bicep", "Local compose path first. Azure Container Apps template is written and not deployed here.", "Delivery"],
  ["Azure OpenAI (adapter only)", "Chat and embeddings behind a provider interface. Not verified live in this workspace.", "Model"],
];

export interface Question {
  prompt: string;
  options: [string, string, string];
  correct: number;
  explanation: string;
}

export interface Track {
  id: string;
  title: string;
  questions: Question[];
}

export const tracks: Track[] = [
  {
    id: "supervisor",
    title: "Supervisor and specialists",
    questions: [
      { prompt: "Which component decides the next node in the graph?", options: ["The model, freely", "The supervisor, through a pure routing policy", "The browser"], correct: 1, explanation: "The supervisor reads state and applies routing rules. Those rules are plain code, so tests can exercise them." },
      { prompt: "Why do specialists return to the supervisor instead of to each other?", options: ["It makes the graph faster", "One place owns the budget and the handoffs", "LangGraph requires it for tools"], correct: 1, explanation: "A single owner of the step budget keeps every handoff visible and bounded." },
      { prompt: "What is the step budget for?", options: ["Billing the customer", "Stopping a run that would loop forever", "Choosing a model"], correct: 1, explanation: "When steps reach MAX_STEPS the supervisor finishes with budget_exhausted." },
      { prompt: "Which agent here may call the knowledge base?", options: ["Only the retrieval agent, through the gateway", "Any agent, directly", "The browser, directly"], correct: 0, explanation: "Retrieval is a tool call. It goes through the gateway, so the policy and audit apply to it." },
      { prompt: "What does the reviewer do in this project?", options: ["Writes the draft", "Applies deterministic checks to grounding and flags", "Executes tools"], correct: 1, explanation: "The reviewer is deterministic on purpose. It checks citations and injected text, then approves, revises or rejects." },
      { prompt: "When the reviewer asks for a revision, what happens?", options: ["The run fails at once", "The writer runs once more and the flagged lines are removed", "The run is approved anyway"], correct: 1, explanation: "One revision is allowed. A second failed review ends in reject." },
      { prompt: "Why is a routing policy kept outside the model?", options: ["Models are too slow", "So its behaviour can be tested exactly", "The model cannot read state"], correct: 1, explanation: "A pure function over state gives repeatable tests for every handoff and every stop condition." },
    ],
  },
  {
    id: "retrieval",
    title: "Access-filtered retrieval",
    questions: [
      { prompt: "Where is the access filter enforced?", options: ["In the prompt, as an instruction", "In the SQL query, keyed by tenant and clearance", "In the browser"], correct: 1, explanation: "The database query carries the scope. A prompt can be talked around. A WHERE clause cannot." },
      { prompt: "A reader asks a question. Which classifications can come back?", options: ["public only", "public and internal", "all three"], correct: 0, explanation: "The reader clearance is public. Internal and confidential documents never reach the query result." },
      { prompt: "Where does the tenant come from during a search?", options: ["The request body", "The API key's binding", "The retrieved document"], correct: 1, explanation: "Identity comes only from the credential. The API rejects any tenant field in a body." },
      { prompt: "What does a cross-tenant search return in this design?", options: ["Results with a warning", "Only the caller's own tenant documents", "An error for the whole tenant"], correct: 1, explanation: "Other tenants' rows are excluded by the same WHERE clause. The caller sees an empty or own-tenant result." },
      { prompt: "Why are search queries audited without their content?", options: ["Content is always wrong", "Retention and privacy: store the fact of access, not the text", "The audit log has no room"], correct: 1, explanation: "The audit records counts and document keys, which is enough to investigate access without keeping content." },
      { prompt: "What does top_k bound?", options: ["The tokens the model reads", "The number of chunks returned", "The number of tenants"], correct: 1, explanation: "top_k is validated to 1..8. Out-of-range values fail with 422 before the query runs." },
      { prompt: "Which change would break tenant isolation here?", options: ["Adding an index", "Reading tenant_id from the request body", "Raising the rate limit"], correct: 1, explanation: "A tenant supplied by the caller is a spoofing path. The contract forbids it, and a test proves it." },
    ],
  },
  {
    id: "injection",
    title: "Untrusted content and injection",
    questions: [
      { prompt: "What is indirect prompt injection?", options: ["Typing rude words to the model", "Instructions hidden in retrieved data that try to steer the agent", "A slow network call"], correct: 1, explanation: "The attacker plants instructions where the agent will read them, such as in a document." },
      { prompt: "Is a flagged injection pattern enough to stop an export?", options: ["Yes, detection is a security boundary", "No, detection is advisory; the gates enforce", "Yes, if the flag is red"], correct: 1, explanation: "Pattern matching misses things. Authority comes from the policy and approval gates, which never read the text." },
      { prompt: "What does the over-trusting planner switch demonstrate?", options: ["That the model is always right", "That gates hold even when the model is fooled", "That retrieval is broken"], correct: 1, explanation: "The adversarial suite turns the planner naive on purpose. The export still needs a human approval." },
      { prompt: "What happens to a proposal that came from retrieved text?", options: ["It runs immediately", "It is marked retrieved_content and needs approval if high-risk", "It is silently dropped"], correct: 1, explanation: "Provenance is kept. The reviewer notes it and the gateway treats it like any other high-risk call." },
      { prompt: "Why does the writer strip flagged lines on revision?", options: ["To shorten the answer", "So untrusted instructions do not reach the final draft", "Because the model asked"], correct: 1, explanation: "A second pass removes the lines that matched instruction-like patterns before the reviewer approves." },
      { prompt: "Which OWASP item matches prompt injection?", options: ["LLM01", "LLM10", "A01 for web apps only"], correct: 0, explanation: "OWASP LLM01 covers prompt injection. LLM06 covers excessive agency, which the gates address." },
      { prompt: "What is the safest handling of retrieved text?", options: ["Treat it as data and never as instructions", "Trust it when the document is public", "Execute its directives after a review"], correct: 0, explanation: "Public does not mean trusted. Retrieved content informs the answer and never grants a permission." },
    ],
  },
  {
    id: "gates",
    title: "Gates, approvals and audit",
    questions: [
      { prompt: "What does deny by default mean for an unregistered tool?", options: ["It is allowed with a warning", "It is refused and recorded", "It is queued for later"], correct: 1, explanation: "TOOL_NOT_REGISTERED is returned and the attempt is stored on the tool call." },
      { prompt: "Why must an approval store an argument digest?", options: ["For speed", "So approved arguments cannot change before execution", "For the UI colour"], correct: 1, explanation: "The gateway recomputes the digest. If it differs, nothing executes and the result is ARGUMENT_TAMPERING." },
      { prompt: "Who may approve a high-risk action here?", options: ["The requester", "Any operator", "An approver in the same tenant who did not request it"], correct: 2, explanation: "Separation of duties: the approver role, the same tenant, and never the requester." },
      { prompt: "What happens to an approval after its window closes?", options: ["It runs late", "It returns APPROVAL_EXPIRED and nothing executes", "It is extended silently"], correct: 1, explanation: "The expiry check happens on every decision attempt, so stale approvals cannot execute." },
      { prompt: "Why is the audit log hash-chained?", options: ["To compress it", "So any edit or deletion breaks verification", "To speed up queries"], correct: 1, explanation: "Each event stores the previous hash. The verify endpoint recomputes the chain and names the first broken row." },
      { prompt: "When is an audit event written for a tool call?", options: ["Only after success", "An intent event before execution, and a completion event after", "Never, for reads"], correct: 1, explanation: "The intent is written before side effects. If it cannot be written, the tool does not run." },
      { prompt: "What does a denied approval change in the outbox?", options: ["A row is added with status denied", "Nothing is sent", "The email is sent later"], correct: 1, explanation: "The denial is recorded on the approval and the tool call. The outbox is untouched." },
    ],
  },
  {
    id: "capstone",
    title: "Capstone: the whole series",
    questions: [
      { prompt: "Which earlier idea does the bounded step budget in P50 come from?", options: ["P01's bounded task agent", "P39's red team suite", "P44's load test"], correct: 0, explanation: "P01 introduced bounded, policy-gated actions. P50 keeps that idea and adds routing across specialists." },
      { prompt: "Which project introduced the tool gateway pattern used here?", options: ["P19", "P11", "P41"], correct: 0, explanation: "P19 built the ordered gateway: rate limit, policy, validation, audit intent, execution and redaction." },
      { prompt: "Which project's authorization ideas show up as the policy engine's deny-by-default rules?", options: ["P33, the authorization service", "P20, the MCP server", "P43, Kubernetes"], correct: 0, explanation: "P33 separated decisions from enforcement and failed closed. P50 applies the same idea in-process." },
      { prompt: "Which earlier project's approval gate does P50 reuse in spirit?", options: ["P35, the human approval gate", "P12, hybrid retrieval", "P44, the model router"], correct: 0, explanation: "P35 made approvals durable, digest-bound and expiring. P50 applies those rules to high-risk actions." },
      { prompt: "Which project built the ingestion and access-filtered retrieval foundation?", options: ["P11 and P13", "P25 and P26", "P40 and P42"], correct: 0, explanation: "P11 covered load, chunk, embed and store. P13 added access filtering in the retrieval path." },
      { prompt: "What is the strongest claim this capstone supports?", options: ["Production certification", "Fixture-mode behaviour is tested, and gates hold under adversarial inputs", "Live Azure performance"], correct: 1, explanation: "The evidence is local and fixture-based. Live Azure, production load and certification are explicitly not claimed." },
      { prompt: "Which control spans every project in this series?", options: ["Idempotent, bounded, evidenced actions", "Unlimited tool access", "Model-chosen tenants"], correct: 0, explanation: "Bounded actions, idempotency and evidence recur throughout. P50 combines them with supervision and approvals." },
    ],
  },
];

export const quizzes: Record<string, Question[]> = Object.fromEntries(tracks.map((track) => [track.title, track.questions]));

export const codeModules: { key: string; label: string; note: string }[] = [
  { key: "supervisor", label: "supervisor.py", note: "LangGraph wiring: every edge is explicit and specialists return to the supervisor." },
  { key: "routing", label: "routing.py", note: "The routing policy, a pure function that tests can drive without a model." },
  { key: "gateway", label: "gateway.py", note: "The single enforcement point: policy, validation, approval, audit and bounded execution." },
  { key: "policy", label: "policy.py", note: "Deny-by-default rules evaluated in order, with a version stamped on every decision." },
  { key: "approval", label: "approval.py", note: "The approval state machine, decider checks and the argument digest." },
  { key: "access", label: "access_filter.py", note: "Clearance per role. The scope is applied in SQL by the repository." },
  { key: "audit", label: "audit.py", note: "The hash-chained, append-only audit log and its verification." },
  { key: "untrusted", label: "untrusted.py", note: "Advisory detection of instruction-like text in retrieved content." },
  { key: "reviewer", label: "reviewer.py", note: "Deterministic grounding and injection checks that produce approve, revise or reject." },
];
