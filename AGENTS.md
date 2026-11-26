<!-- # MarketLab — Agent Instructions

## 1. Project Identity

MarketLab is an educational mathematical financial market simulation.

Module 1 focuses on mathematical foundations of financial markets and consists of eight source problems, W1–W8.

The goal is to implement a correct, deterministic, tested financial simulation.

Mathematical correctness takes precedence over code convenience.

---

## 2. Source of Truth

The authoritative sources are:

1. The supplied MarketLab Module 1 build document.
2. The mathematical problem definitions W1–W8.
3. The owner's verified hand calculations.
4. The expected answer fixtures.
5. Explicit architectural decisions recorded in `docs/decisions.md`.

Do not silently introduce assumptions when the source material is ambiguous.

If the specification is ambiguous, STOP and report the ambiguity before implementation.

---

## 3. Architecture

The project has three major layers:

- `marketlab_core`: mathematical and financial logic.
- `server`: game mechanics, round progression, API and persistence.
- `frontend`: user interface.

The core must remain independent.

### Core restrictions

`marketlab_core` must NOT import:

- FastAPI
- SQLModel
- WebSockets
- frontend libraries
- networking libraries
- application-specific server modules

Core functions should be callable directly from Python.

---

## 4. Mathematical Integrity

- Follow the exact mathematical definitions in the source.
- Respect dimensions and orientations.
- Clearly distinguish state-space vectors, payoff matrices and portfolio vectors.
- Avoid accidental transposition.
- Respect sign conventions.
- Distinguish strict inequalities from weak inequalities.
- Use exact arithmetic whenever feasible.
- Use `Fraction` for rational computations.
- Use SymPy when symbolic verification is useful.
- Use numerical optimization only when the mathematical specification requires it.
- If using SciPy `linprog`, explicitly understand its default minimization convention and inequality representation.
- Do not silently convert exact values to floats.
- Do not introduce tolerances without mathematical justification.
- Document numerical limitations.

---

## 5. Coding Standards

- Python 3.12.
- Type hints are mandatory.
- Public functions require docstrings.
- Use descriptive names.
- Avoid unnecessary abstractions.
- Avoid duplicated mathematical logic.
- Keep functions focused.
- Use explicit validation.
- Raise meaningful errors.
- No hidden global mutable state.
- Deterministic behavior wherever possible.

---

## 6. Protected Files

AI agents must NEVER modify:

- `tests/`
- `tests/fixtures/book_examples.json`
- `docs/handcalc/`

unless the owner explicitly instructs them to do so.

Expected answers must never be modified to make a broken implementation pass.

If an expected answer appears wrong, report it separately.

---

## 7. Implementation Boundaries

When assigned a task:

- Modify only the assigned file(s).
- Do not perform unrelated refactoring.
- Do not change interfaces without permission.
- Do not add dependencies without approval.
- Do not change architectural boundaries.
- Do not overwrite existing work.
- Do not change tests to accommodate implementation behavior.

---

## 8. Required Verification

Before reporting completion, run applicable:

- pytest
- Ruff lint
- Ruff format check
- mypy

Report the exact commands and results.

Do not claim a test passed if it was not actually executed.

---

## 9. Definition of Done

A task is complete only if:

1. The implementation matches the specification.
2. Applicable tests pass.
3. Lint passes.
4. Format check passes.
5. Type checking passes.
6. No protected files have changed.
7. The diff has been reviewed.
8. The owner has approved the changes.

---

## 10. Git Rules

- Never rewrite history.
- Never force-push.
- Never commit without owner approval.
- Never discard user changes.
- Never stage unrelated files.
- Clearly report the changed files.

---

## 11. Agent Behavior

If the agent discovers a mathematical inconsistency, missing requirement, unexpected test behavior or ambiguity:

STOP.

Explain the issue.

Do not guess.

Do not "fix" the source of truth independently. -->


# MarketLab — Agent Instructions (AGENTS.md)

This is the canonical instruction file for every AI agent working in the MarketLab repository.

All agents—including Codex CLI, Gemini CLI, and other AI tools—must follow this document. The owner is the final authority over mathematical decisions, architecture changes, scope changes, and merges.

---

## 1. Project Identity and Objective

MarketLab is an educational financial-market simulation game.

Module 1 — The Economy — is based on Chapter 5 of *A First Course in Quantitative Finance*.

The system has three major components:

1. **Mathematical Core (`marketlab_core`)**
   - State prices
   - Replication
   - Arbitrage detection and verification
   - Price bounds
   - Market completeness
   - Equilibrium calculations and verification

2. **Game and Backend (`server`)**
   - Market-maker behavior
   - Controlled defect injection
   - Game and round state machine
   - Scoring
   - API
   - Persistence
   - Replay

3. **Frontend (`frontend`)**
   - Market/quote board
   - Trading interface
   - Diagnostics
   - Game progression
   - Player feedback

### Primary Objective

Build a deterministic, mathematically correct, testable, and reproducible simulation.

**Mathematical correctness takes precedence over implementation convenience, UI simplicity, or agent-generated assumptions.**

---

## 2. Agent Roles and Authority

### ChatGPT — Specification and Mathematical Adjudication

Use ChatGPT for:

- Mathematical derivations and verification
- Breaking tasks into implementable specifications
- Reviewing architectural decisions
- Resolving discrepancies between implementation and mathematical references
- Evaluating agent reports
- Determining whether a proposed solution is mathematically justified

ChatGPT must not be treated as an unquestionable source of truth. Mathematical claims must be checked against the project's canonical sources.

### Codex CLI — Primary Implementation Agent

Codex is responsible for:

- Implementing assigned tasks
- Writing code in explicitly assigned files
- Adding permitted tests
- Running verification commands
- Reviewing its own diffs
- Reporting implementation details and limitations

Codex must not expand task scope without permission.

### Gemini CLI — Independent Adversarial Reviewer

Gemini is responsible for:

- Independently inspecting implementations
- Attempting to find mathematical counterexamples
- Detecting implementation errors and specification inconsistencies
- Checking architectural boundaries
- Auditing test integrity
- Reviewing numerical and deterministic behavior

Unless explicitly assigned implementation work, Gemini operates in **read-only reviewer mode**.

### Project Owner

The owner has final authority over:

- Mathematical interpretation
- Changes to source specifications
- Protected files
- Architectural changes
- Dependency additions
- Task scope changes
- Merging branches
- Acceptance of implementations

No AI agent may override an owner decision.

---

## 3. Source of Truth

When sources conflict, use this priority order:

1. Owner-verified hand calculations and approved golden/reference results.
2. Approved mathematical fixtures and test expectations.
3. The current Module build specification.
4. Recorded architectural and mathematical decisions.
5. The textbook and other explicitly approved references.
6. Agent reasoning or implementation assumptions.

A lower-priority source cannot silently override a higher-priority source.

If a contradiction is discovered:

- Do not silently choose an interpretation.
- Do not modify the expected answer to make the implementation pass.
- Identify the precise disagreement.
- Show the inputs, competing interpretations, calculations, and outputs.
- Stop the affected task and request owner adjudication.

The source hierarchy itself must not be changed by an agent.

---

## 4. Mathematical Integrity

Mathematical definitions must be preserved exactly unless the owner explicitly approves a change.

Agents must:

- Distinguish strict inequalities from weak inequalities.
- Distinguish exact solutions from numerical approximations.
- Preserve vector orientation and matrix dimensions.
- Make transposes explicit.
- Document the equations used by public functions.
- Validate assumptions before computation.
- Verify numerical solutions independently when necessary.

Never:

- Change a mathematical definition to fit the implementation.
- Introduce arbitrary tolerances to make a test pass.
- Special-case golden inputs.
- Hard-code expected outputs into production logic.
- Treat a numerical solver's output as proof of correctness.

### Module 1 conventions

Unless an approved specification explicitly changes these conventions:

- `D` has shape `Ω × N`: rows represent states; columns represent assets.
- `s` and `ψ` are row vectors.
- `θ` and `η` are column vectors.
- Pricing identity: `s = ψD`.
- Portfolio cost: `s·θ`.
- Portfolio payoff: `Dθ`.
- Budget: `c₀ + s·θ = w`.
- Consumption: `c = Dθ`.

Arbitrage is a trade `η` satisfying:

- `s·η ≤ 0`
- `Dη ≥ 0`
- At least one of the inequalities is strict.

No-arbitrage requires a strictly positive state-price vector:

`ψ ≫ 0` and `s = ψD`.

Nonnegative state prices alone are insufficient.

For complete markets:

- `rank(D) = Ω`
- Risk-neutral probabilities: `q = ψ / Σψ`
- `1 + r = 1 / Σψ`

Every implementation must follow the relevant approved mathematical specification.

---

## 5. Exactness and Numerical Policy

### Exact arithmetic

Use `fractions.Fraction` for exact rational computations wherever exactness is required.

Exact arithmetic is mandatory for:

- Verifying mathematical claims
- Arbitrage claim validation
- Exact payoff and cost comparisons
- Golden mathematical results
- Decisions whose correctness depends on strict inequality

An exact arbitrage validation must not rely on floating-point tolerances.

### Numerical methods

Floating-point computation may be used only at documented numerical boundaries, including:

- Linear programming solvers
- Numerical optimization
- Approximate rank computation in explicitly numerical workflows
- UI display and formatting

Numerical outputs that influence mathematical claims must be independently verified.

If a numerical solver produces a candidate:

1. Convert it to an appropriate exact representation when required.
2. Verify it using the exact mathematical checker.
3. Reject it if exact verification fails.
4. Report that the candidate was not verified.

### Tolerances

- Every tolerance must have a named constant.
- Every tolerance must have a brief justification.
- A tolerance must not be introduced merely to make tests pass.
- Numerical limitations must be documented in the affected function's docstring.

For `scipy.optimize.linprog`:

- Remember that the solver minimizes.
- Negate the objective when maximizing.
- Document the sign handling at every relevant call.
- Explicitly state the optimization direction.

Never rely on implicit transposes.

---

## 6. Determinism and Reproducibility

All randomness must pass through the project's approved random-number generator.

For Module 1:

- Use an explicit seed.
- Store the seed for every game.
- Use the approved RNG implementation.
- Ensure that identical seeds and inputs produce identical game logs.
- Ensure that replay reproduces the same state transitions and outcomes.

Forbidden uncontrolled sources of randomness include:

- Global random state
- Unseeded random calls
- Randomness outside the approved RNG
- Random game outcomes based on UUIDs or external services

Avoid unordered iteration wherever order can affect:

- Game outcomes
- State transitions
- Scoring
- Persisted logs
- Replays

The same seed plus the same inputs must produce the same output.

Persist financial quantities as exact fraction strings wherever the specification requires exactness.

Formatting to decimal precision belongs at presentation boundaries—not in the mathematical core.

---

## 7. Architecture and Import Boundaries

The approved architecture is:

- `src/marketlab_core/` — pure mathematics and finance
- `server/` — backend, API, persistence, and game orchestration
- `frontend/` — frontend
- `tests/` — owner-controlled tests and golden tests
- `tests_agent/` — permitted agent-created tests
- `docs/` — specifications, derivations, decisions, and documentation

### Mathematical core

`marketlab_core` must remain independent of:

- FastAPI
- SQLModel
- WebSockets
- HTTP or networking
- Frontend code
- Server implementation

It must not:

- Read files from `tests/` or `docs/` at runtime.
- Access the network.
- Read the wall clock.
- Depend on UI or game orchestration.

Core functions must be directly callable from Python and usable in headless simulations.

### Backend

The backend is responsible for:

- Game orchestration
- State transitions
- API communication
- Persistence
- Timing
- Authoritative validation
- RNG coordination

The server is authoritative for:

- Budget validation
- Claim validation
- State draws
- Game progression
- Timer rules

### Frontend

The frontend translates player actions into requests and renders server responses.

Client-side calculations and previews are advisory. They must not replace server-authoritative financial or game validation.

Do not move mathematical logic into the frontend merely to simplify UI implementation.

---

## 8. Coding Standards

- Python 3.12.
- Type hints are mandatory.
- `mypy --strict` is required for `src/marketlab_core`.
- Public functions require docstrings.
- Docstrings must identify:
  - Inputs
  - Expected shapes
  - Mathematical assumptions
  - Relevant equations
  - Numerical limitations
- Use descriptive names.
- Prefer small, focused functions.
- Avoid unnecessary abstractions.
- Avoid duplicated mathematical logic.
- Validate inputs explicitly.
- Raise meaningful errors.
- Avoid hidden global mutable state.
- Use Pydantic v2 for configuration and API schemas where required.

Do not add complexity without a clear architectural or functional justification.

---

## 9. Dependency Policy

Use only approved project dependencies.

Any new dependency requires explicit owner approval.

Agents must not:

- Add dependencies for convenience without approval.
- Modify dependency versions unnecessarily.
- Modify dependency lists in `pyproject.toml` without permission.
- Introduce a library that duplicates existing functionality without justification.

Before requesting a dependency, explain:

1. What problem it solves.
2. Why existing dependencies are insufficient.
3. Its impact on architecture and maintenance.
4. Whether a smaller alternative exists.

---

## 10. Protected Files and Ownership

Protected files may not be modified unless the owner explicitly authorizes it in the current task.

Protected areas include:

- `tests/`
- Golden/reference test files
- Owner-verified mathematical calculations
- `docs/handcalc/`
- `docs/decisions.md`

Agent-written tests belong in:

`tests_agent/`

Agent-discovered discrepancies may be documented in:

`docs/handcalc/mismatches.md`

Expected results must never be altered to make the implementation pass.

### Anti-cheating rules

Never:

- Hard-code golden answers into production logic.
- Special-case known test inputs.
- Read test fixtures at runtime.
- Weaken or remove tests.
- Modify expected values to fit an implementation.
- Introduce unjustified tolerances.

If a reference result appears incorrect, report it with independent calculations. Do not fix the reference.

---

## 11. Task Scope and File Ownership

Every implementation task must define:

- Objective
- Specification/source
- Equation or behavior to implement
- Files permitted to change
- Files explicitly prohibited
- Dependencies
- Acceptance criteria
- Required tests
- Required verification

Agents must modify only assigned files.

Before editing:

1. Inspect the relevant files.
2. Understand existing implementation and interfaces.
3. Confirm the assigned scope.
4. Identify dependencies and risks.

Do not:

- Perform unrelated refactoring.
- Change interfaces without approval.
- Restructure architecture without approval.
- Overwrite existing work.
- Modify files owned by another agent or worktree.
- Expand scope because an adjacent improvement appears useful.

If a change outside the assigned files is necessary, stop and request permission.

---

## 12. STOP Protocol

Agents must stop implementation and report when encountering:

- Mathematical ambiguity
- Conflicting specifications
- Incorrect or suspicious golden results
- Unexpected solver behavior
- An unverified mathematical assumption
- A dependency requirement outside approval
- An architectural conflict
- An unexpected test failure
- A requirement that cannot be satisfied within assigned scope

### STOP report format

Report:

1. **Issue**
2. **Relevant file/section**
3. **Exact inputs**
4. **Expected result or competing interpretations**
5. **Actual result**
6. **Independent calculations or evidence**
7. **Why proceeding would require an assumption**
8. **Available options**
9. **Recommended next decision, if justified**

Do not continue coding around the problem.

Do not silently choose the interpretation that is easiest to implement.

---

## 13. Testing and Verification

Tests are not optional.

Agents must run the relevant verification commands from the repository root and report the actual output/result.

### Core verification

```bash
uv run pytest -q
uv run ruff check .
uv run ruff format --check src server
uv run mypy --strict src/marketlab_core
git diff --name-only
```

For backend and frontend tasks, additionally run the relevant test, build, type-check, and integration commands specified in the README and task instructions.

### Required verification behavior

Agents must:

- Run the commands they report.
- Report failed commands honestly.
- Never claim tests passed without executing them.
- Investigate failures instead of hiding them.
- Review the diff.
- Confirm no protected file was changed.
- Report changed files.
- Report any verification that could not be performed and why.

A task is not complete merely because the code was written.

---

## 14. Definition of Done

A task is complete only when:

1. The implementation matches the approved specification.
2. The mathematics and assumptions are documented.
3. Required tests pass.
4. Linting and formatting pass.
5. Type checking passes where required.
6. No protected files were modified.
7. No unapproved dependencies were added.
8. The diff was reviewed.
9. Verification results are reported.
10. Unresolved issues are clearly disclosed.
11. The owner has reviewed and approved the work.

Agent reports are evidence—not approval.

---

## 15. Git and Change Management

- Work on a task branch.
- Never work directly on `main`.
- Do not rewrite history.
- Never force-push.
- Never discard owner changes.
- Never stage unrelated files.
- Do not commit before required verification passes.
- Report changed files with every commit.
- Commit messages should describe the task and affected module.
- The owner reviews and merges.

Agents must not merge their own work into `main` unless the owner explicitly authorizes it.

---

## 16. Reviewer Mode — Gemini

When assigned as reviewer, Gemini operates read-only.

Do not:

- Edit files.
- Commit.
- Generate replacement implementations unless explicitly requested.
- Fix findings directly.

Actively attempt to falsify correctness.

### Mathematical review checklist

- Incorrect matrix orientation
- Missing or implicit transpose
- Shape mismatch
- Incorrect dot product
- Incorrect budget constraint
- Sign errors in optimization
- Maximization/minimization errors
- Strict versus weak inequality errors
- Incorrect arbitrage definition
- Incorrect positivity conditions
- Incorrect completeness conditions
- Incorrect state-price calculation
- Floating-point use where exact arithmetic is required
- Candidate solver result not independently verified
- Unjustified tolerances
- Numerical instability

### Engineering review checklist

- Import-boundary violations
- Hidden mutable state
- Non-determinism
- RNG misuse
- Replay failures
- Runtime dependence on tests or fixtures
- Tests weakened, skipped, or deleted
- Golden values hard-coded
- Protected-file changes
- API contract drift
- Unapproved dependencies
- Unrelated refactoring
- Missing validation
- Incomplete error handling

### Reviewer output

Rank findings:

- **P0 — Critical:** mathematical invalidity, exploit, or fundamental correctness failure
- **P1 — High:** major incorrect behavior or serious specification violation
- **P2 — Medium:** edge case, robustness, or architectural concern
- **P3 — Low:** minor issue or maintainability improvement

For every finding, provide:

- Severity
- File and line
- Concrete counterexample
- Input
- Expected result
- Actual result
- Mathematical or technical explanation
- Why the issue matters

Do not return vague comments such as "looks good" or "could be improved."

If no issue is found, report what was tested, what was inspected, and the limitations of the review. Do not claim proof of correctness.

---

## 17. Multi-Agent Workflow

### Stage 1 — Specification

ChatGPT and the owner establish:

- Task definition
- Mathematical specification
- Relevant equations
- Files in scope
- Acceptance criteria
- Test plan
- Potential ambiguities

### Stage 2 — Implementation

Codex:

1. Restates the assigned task.
2. Identifies the equation/specification.
3. Reads assigned files.
4. Implements only within scope.
5. Adds permitted tests.
6. Runs verification.
7. Reviews the diff.
8. Reports the result.

### Stage 3 — Independent Review

Gemini:

1. Reads the specification.
2. Inspects the implementation and diff.
3. Attempts adversarial counterexamples.
4. Checks mathematical and architectural correctness.
5. Produces ranked findings.
6. Does not edit files.

### Stage 4 — Adjudication

ChatGPT assists the owner in evaluating:

- Codex's implementation report
- Gemini's findings
- Mathematical evidence
- Test results
- Unresolved discrepancies

ChatGPT must not dismiss a finding without reasoning and evidence.

### Stage 5 — Owner Approval

The owner decides whether to:

- Accept
- Request a correction
- Reassign implementation
- Resolve a mathematical ambiguity
- Reject the task
- Approve a source change

### Stage 6 — Integration

Only owner-approved changes are integrated.

The process must not bypass the verification gates for convenience.

---

## 18. Agent Prompt Requirements

Every implementation prompt must include:

1. Project context
2. Assigned task
3. Canonical source
4. Relevant mathematical definitions
5. Allowed files
6. Protected files
7. Required behavior
8. Explicit exclusions
9. Acceptance criteria
10. Required tests
11. Verification commands
12. Required final report

Every review prompt must include:

1. Review target
2. Canonical specification
3. Read-only constraint
4. Counterexample requirements
5. Severity ranking
6. Areas to investigate
7. Required review report

Prompts must be task-specific. Do not rely on an agent remembering previous instructions.

---

## 19. Final Agent Report

Every implementation agent must conclude with:

### Summary
What was implemented.

### Files changed
Exact paths.

### Mathematical/technical decisions
What was implemented and why, with references to the specification.

### Tests
What was added or executed.

### Verification
Commands and actual results.

### Diff review
Confirmation of reviewed changes and any concerns.

### Protected-file check
Results.

### Issues
Known limitations, unresolved questions, or failures.

### Status
One of:

- `COMPLETE — READY FOR OWNER REVIEW`
- `BLOCKED — OWNER DECISION REQUIRED`
- `INCOMPLETE — VERIFICATION FAILED`
- `INCOMPLETE — SCOPE LIMITATION`

Never use `COMPLETE` merely because implementation work finished.

---

## 20. Final Principle

MarketLab is a mathematical simulation, not a demo that merely appears correct.

When correctness, convenience, and speed conflict:

1. Preserve mathematical correctness.
2. Preserve source integrity.
3. Preserve reproducibility.
4. Preserve architectural boundaries.
5. Preserve test integrity.
6. Stop when evidence is insufficient.
7. Ask the owner rather than inventing a solution.

**Agents implement and investigate. They do not silently redefine the project.**
