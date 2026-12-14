# Engineering instructions for HireX

## Source-of-truth before changes

- Read `README.md`, `SPEC.md`, `UI_SPEC.md`, `docs/ARCHITECTURE.md`, and `docs/API_SPEC.md` plus relevant `docs/` audit notes before changing code.
- Inspect current implementation and Git status before proposing/replacing anything. The working tree can contain user changes; preserve unrelated changes and data.
- Reuse existing components, services, schemas and helpers where appropriate.
- If implementation and documentation disagree, verify source first and update documentation only when the task authorizes documentation updates.

## No invented functionality

- Do not invent endpoints, request/response fields, models, pages, integrations, dependencies or capabilities.
- Verify route registration and authorization before using APIs. Verify model fields before database access and component props before reuse.
- Treat buttons/routes as implemented only after tracing their handler and backend behavior. Mark gaps as partial, planned/not implemented, or unknown.
- Ask for clarification when a requirement is genuinely ambiguous and cannot be safely resolved from repository context.

## Architecture and compatibility

- Keep the React client, FastAPI API, Pydantic validation and SQLAlchemy persistence boundaries intact.
- Keep business logic separate from presentation; do not duplicate service or scoring logic.
- Preserve database integrity and existing API contracts unless the user explicitly requests a contract change.
- Avoid unnecessary dependencies and unrelated refactors. SQLite is currently hard-coded; do not assume an environment DB URL works.
- No formal migration framework is present. Handle schema changes deliberately and preserve existing user data.

## Security and personal data

- Never hardcode or expose secrets. Use environment configuration and do not copy credentials into docs, code, logs, screenshots, or output.
- Enforce backend authorization and ownership; never bypass checks to make a workflow/test pass.
- Validate untrusted inputs and protect candidate personal data. Do not inspect, reproduce or publish local DB contents or uploaded candidate documents unless the task specifically requires authorized handling.
- Interview events are contextual. Do not infer emotion, dishonesty, confidence, intent, gaze, posture, disability or cheating from video/audio/page visibility.

## Testing and reporting

- Add tests for new behavior. Do not delete existing tests to obtain a pass.
- Test success, failure, boundary and authorization cases when implementation tasks ask for verification. Do not claim a test/build passed unless it ran and passed.
- Report actual verification and important limitations.

## UI/UX

- Follow `UI_SPEC.md`, preserve the existing HireX green/blue design identity and current shared tokens/components.
- Avoid arbitrary redesign, duplicated information and redundant actions.
- Every interactive control must perform its intended action; if unavailable, communicate that state rather than simulating success.
- Maintain keyboard focus visibility, clear labels, readable contrast and responsive behavior.

## Change management

- Inspect before modifying; state intended focused change when useful.
- Keep changes scoped; preserve backward compatibility where practical.
- Run relevant regression checks for code changes and document known limitations.
- Do not modify/commit the local SQLite database, uploads, build outputs, or user changes during unrelated work.
