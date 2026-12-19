# Review lenses

A lens is an extra checklist for a risk area (`profile.risk[].lenses`). `ravend next` lists the lenses a review of this code must cover; the reviewer reports which ones it checked in `"lenses"`. Each item below is a question to answer against the diff, with a concrete failure scenario when the answer is "no". Unknown lens names: review for the risk the name describes.

## money
- Amounts as integers in the minor unit (cents) or a decimal type — never float/double; rounding rule explicit and identical on every side of a split.
- Every operation that creates or moves money is idempotent (idempotency key derived from the operation, not random per retry).
- State transitions follow an explicit table; an out-of-order or late provider event is recorded, not applied blindly.
- A refund/void/chargeback path exists for each capture path; reconciliation data is persisted with the operation.

## concurrency
- Two replicas or two retries running the same handler/job: is the effect applied once? (dedup key, unique constraint, optimistic lock, `SELECT … FOR UPDATE SKIP LOCKED`).
- No external call (HTTP, broker, provider) while a DB transaction is open.
- Message consumers: duplicate, out-of-order and replayed messages handled; transient vs permanent errors distinguished (retry with backoff vs dead-letter).
- Timers/jobs persisted, not in-memory schedulers; time read from an injectable clock.
- Paths throttled by time (periodic refresh, on-demand refresh, retry pause) keep their own window: one path resetting the other's timer delays the urgent one (a key published right after a periodic read refused until the pause ends).
- A pause or circuit triggered by one dependency stops only the work that calls it (per queue/handler), unless the story asks for a global stop.

## security
- AuthN/AuthZ on every new endpoint, including admin routes and object ownership checks (IDOR). Authorization fails closed: an endpoint missing the role annotation (and not marked public) is refused, never open to every authenticated caller.
- Framework-specific detection is checked against the framework's documented trigger, not inferred from JVM tests: an annotation read only through reflection the native build never registered passes every JVM test and opens or closes routes in production.
- Input validation at the boundary; no injection (SQL, command, template, header).
- Secrets only from the secret store; none in code, logs, test fixtures or error messages.
- Rate limits / abuse paths on login, OTP and other enumerable endpoints — and only those the story or the architecture lists: a limit or block nobody asked for that can refuse legitimate users (many clients behind one carrier NAT) is a finding asking for a decision.
- Defensive reactions (reused token revoking a session, lockout, refused forgery) leave a trace — a log with ids only, or a metric — or production cannot tell an attack from a buggy client. Per-request refusals of input anyone can send stay at DEBUG or in a metric: at INFO/WARN the attacker controls the log volume.
- Request body size bounded on public endpoints: framework defaults are megabytes, read into memory before any validation or limit.
- Signed tokens are verified with the published key their `kid` names (key rotation keeps both published); anything derived from a session or grant (access token, link, code) expires no later than it.

## privacy
- No personal data in logs, metrics labels, traces or events that do not need it.
- New personal data has an owner, a retention rule and is covered by deletion/anonymization flows.
- Exports and admin views return only the subject's data.

## contract
- API and event changes are additive; a breaking change gets a new version published in parallel.
- Consumers ignore unknown fields; producers keep required fields.
- Request fields declare upper bounds in the schema from the first version (`maxLength`, `maxItems`, `maximum`, `pattern`, `enum`): compatibility checkers treat a bound added later as breaking. Lower bounds and content rules may stay in the description when the server answers its own error code.
- Every response that tells the client to retry (429, 503) declares `Retry-After`, so clients don't retry in lockstep.
- Contract tests (golden fixtures / OpenAPI) updated on both producer and consumer sides.
- Every concept shared with another service (identifier format, enum codes, address/money/error shapes, error types and codes, the owner of a number) matches the other services' contracts on the default branch and on open PRs, and what shared libraries actually answer. A difference the spec does not list as an observation is a P1.
- Multi-repo spec: each repo can be deployed alone and in any order — consumers accept the old and the new shape, producers keep fields still read; versions/coordinates of the shared artifact consistent across repos.

## migration
- Expand/contract: the previous app version still works against the new schema (no rename/drop in the same release).
- Long operations are safe online (`CREATE INDEX CONCURRENTLY`, `lock_timeout`, batched backfills).
- Forward-only; rollback = previous app version, not a down migration.

## infra
- Blast radius: what existing resources does the change replace or destroy? (`-/+`, `destroy` in the plan, renamed resources without `moved` blocks).
- Least privilege: IAM policies scoped to resources of this environment; no `*` actions/resources without reason.
- Stateful resources protected (`prevent_destroy`, deletion protection, backups, versioning); public access blocked by default.
- Environment isolation: names/tags carry the environment; staging cannot read production secrets or queues.
- CI/CD: actions pinned (version or SHA), minimal `permissions:`, OIDC instead of long-lived keys, no secrets echoed.
