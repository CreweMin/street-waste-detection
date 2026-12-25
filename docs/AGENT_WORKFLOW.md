# Agent Workflow & Ownership Rules — Street Waste Detection (MVP)

**Status:** Finalized Governance Rules  
**Last Updated:** 2026-12-25

---

## 1. Agent Roles & Responsibilities

| Agent | Primary Responsibility | Does NOT Do |
|---|---|---|
| **Technical Lead** | Architecture, shared contracts, root config, milestone gating, change-request review, final integration oversight. | Does not delegate feature work before contracts are approved. |
| **Backend Agent** | FastAPI endpoints, SQLite/SQLAlchemy models, persistent job runner, startup recovery, retry logic, local `MediaStorage`, candidate task grouping. | Does not implement YOLO/PTS frame decoding or React UI; does not modify `contracts/`. |
| **CV Agent** | Pure Python `cv_pipeline/`: PTS-aware video reading, UTC GPS CSV interpolation, `BaseDetector` interface, `MockDetector`, `YoloDetector`, crop generation. | **Must not write directly to SQLite** or import FastAPI/SQLAlchemy; does not modify `contracts/`. |
| **Frontend Agent** | React + TypeScript + Vite SPA, Leaflet map, upload form, job status & retry UI, task detail drawer, visible `Synthetic GPS` and `Mock Mode` badges. | Does not invent undocumented API fields; does not modify `contracts/` or backend code. |
| **QA Agent** | Synthetic MP4 + UTC CSV test fixtures, contract validation tests, E2E pipeline tests, restart/retry tests, UI verification, honest accuracy reporting. | Does not edit production feature code or claim synthetic tests prove real-world accuracy. |

---

## 2. Strict File Ownership Matrix

| Path / Pattern | Exclusive Owner (Write) | Other Agents |
|---|---|---|
| `docs/*` | Technical Lead | Read-only |
| `contracts/*` | Technical Lead | Read-only |
| `.gitignore`, `.env.example`, `README.md`, `Makefile` | Technical Lead | Read-only |
| `backend/pyproject.toml`, `backend/**` | Backend Agent | Read-only |
| `cv_pipeline/**` | CV Agent | Read-only |
| `frontend/package.json`, `frontend/**` | Frontend Agent | Read-only |
| `tests/fixtures/**`, `tests/contract/**`, `tests/e2e/**` | QA Agent | Read-only |

*Rule:* If an agent needs a dependency added to a root file or another agent's package file (e.g., CV Agent needing a Python package in `backend/pyproject.toml`), it submits a **Change Request** instead of editing the file directly.

---

## 3. Shared Contract & Config Change Protocol

1. **Detect need:** Specialist agent identifies a missing field, bug, or new dependency in `contracts/` or root configs.
2. **Submit Change Request:** Agent reports to Technical Lead with:
   - Target file(s)
   - Exact proposed change
   - Justification
   - Affected agents/modules
3. **Review & Approval:**
   - Technical Lead verifies cross-module compatibility.
   - Any breaking API/data-model change or scope expansion requires **Product Owner approval**.
4. **Atomic Update:** Only the Technical Lead updates the locked file, records the change in `docs/`, and notifies affected agents to update their modules accordingly.

---

## 4. Branching & Coordination Rules

- **No parallel implementation yet:** Do not start Backend, CV, Frontend, or QA agents until Phase 0 contracts and fixtures are approved by the Product Owner.
- When implementation begins, each agent works on a dedicated branch (`feat/backend-...`, `feat/cv-...`, `feat/frontend-...`, `tests/qa-...`) and modifies only its owned directories.
- Pull requests/handoffs must include passing unit/contract test output for the agent's owned scope.
- **Zero hidden provenance:** Every agent must preserve `is_synthetic_gps`, `detection_mode`, `is_mock`, `model_name`, and `model_version` end to end.
