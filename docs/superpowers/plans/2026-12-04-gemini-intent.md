# Gemini Intent Planning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans; track steps below.

**Goal:** Understand flexible TurtleBot commands using Gemini, validate them, and request user confirmation before dispatch.

**Architecture:** A transport-independent intent client returns strict JSON. A validator resolves only map IDs into existing VoiceCommand types. An asynchronous UI worker requests inference outside runtime admission and emits a proposal for confirmation; only the existing runtime executes it. The deterministic parser provides fallback solely for service failures.

**Tech Stack:** Python 3.10, google-genai, PyQt5, ROS 2 Humble, pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-gemini-intent-design.md`

## Global Constraints

- TurtleBot navigation and delivery only; no object manipulation or arbitrary skills.
- No secrets in source or logs; model and timeout independently configurable.
- Reject invalid, unknown, ambiguous and multi-stop plans without fallback or movement.
- Require confirmation for Gemini proposals; suppress late results on cancel/shutdown.
- Preserve existing Nav2, FSM, speech and deterministic fallback behavior.

## Review Focus

- Valid JSON with an incorrect region must not move the robot: Task 1 validator tests.
- A delivery without pickup is valid, while FROM_TO without pickup is not: Task 1 intent matrix tests.
- API timeout vs invalid output must have distinct fallback behavior: Task 2 client tests.
- Shutdown or cancellation during inference must invalidate a late result: Task 3 worker tests.
- Canceling or changing a confirmation must never dispatch a goal: Task 3 UI tests.

### Task 1: Strict intent validator

**Files:** Create `tb4_voice_control/intent_planner.py`, `test/test_intent_planner.py`.

**Interfaces:** `validate_intent(payload: object, semantic_map: SemanticMap) -> VoiceCommand`, raising typed validation error on invalid input.

- [ ] Write failing tests for each allowed intent, explicit optional delivery source, invalid schema/types/extra fields, nonexistent IDs, unsupported skills and incomplete/ambiguous outcomes.
- [ ] Run `/usr/bin/python3 -m pytest -q test/test_intent_planner.py` and confirm failures.
- [ ] Implement strict validator and typed errors; do not permit model-generated coordinates or instructions.
- [ ] Run focused tests and confirm pass.

### Task 2: Gemini client and fallback

**Files:** Modify `tb4_voice_control/intent_planner.py`, `config/voice.yaml`; extend `test/test_intent_planner.py`.

**Interfaces:** `GeminiIntentPlanner.plan(text: str, semantic_map: SemanticMap) -> VoiceCommand`; distinguish service-unavailable from invalid response.

- [ ] Add fake-client tests for bounded request, prompt map IDs, malformed output, service errors, typed fallback and no credential disclosure.
- [ ] Run tests to confirm failures; implement lazy SDK client, separate model/timeout config and fallback only on service failures.
- [ ] Run focused tests and confirm pass.

### Task 3: Async confirmation and runtime integration

**Files:** Modify `tb4_voice_control/qt_workers.py`, `tb4_voice_control/voice_app.py`, `tb4_voice_control/runtime_controller.py`; extend `test/test_voice_app.py`, `test/test_runtime_controller.py`.

**Interfaces:** Runtime accepts a validated `VoiceCommand` through a common admission and execution path; UI receives asynchronous proposal and asks user to confirm before dispatch.

- [ ] Add failing tests for voice and typed text, approved/rejected proposals, errors, fallback, cancellation and late response after shutdown.
- [ ] Run focused tests to confirm failures. Implement nonblocking inference separate from runtime admission; invalidate pending work on cancel/shutdown; never dispatch without confirmation of Gemini output.
- [ ] Run focused UI/runtime tests, then full pytest suite and `colcon build`; record live hardware/Gemini/Gazebo as pending unless actually exercised.
- [ ] Update operator documentation and project progress with commands and verified results.
