# Street Waste Detection (MVP)

Lightweight modular monolith for detecting street litter from road-scene `.mp4` videos paired with **synthetic UTC GPS `.csv` tracks**, visualizing candidate cleanup tasks on a Leaflet map, and tracking cleanup status (`OPEN` → `IN_PROGRESS` → `RESOLVED` / `DISMISSED`).

> **Important MVP Disclaimers**
> - **Synthetic GPS:** MVP uses synthetic GPS CSV tracks (`is_synthetic_gps = true`, `gps_source = "synthetic_csv"`). Results must **never** be presented as real-world positioning accuracy.
> - **Mock vs. Real Mode:** `mock` mode (`is_mock = true`) is strictly for software integration and UI testing. `real` mode runs a generic pretrained YOLO baseline behind `BaseDetector`, which cannot natively enforce all litter policy exclusions (bins, pedestrians, shop displays).

---

## Project Status

- **Phase:** M0 complete — frozen contracts and root configuration ready for **Gate 1** review.
- **Implementation:** Specialist agents (`QA`, `Backend`, `CV`, `Frontend`) have not started yet.

---

## Repository Structure

```text
street-waste-detection/
├── docs/          # Architecture, data model, API contract, acceptance criteria, agent governance
├── contracts/     # Frozen machine-verifiable contracts (OpenAPI, JSON schemas, taxonomy)
├── backend/       # FastAPI, SQLite/SQLAlchemy, job runner & recovery (Backend Agent)
├── cv_pipeline/   # Pure Python PTS reader, GPS sync, BaseDetector (CV Agent)
├── frontend/      # React + TypeScript + Vite + Leaflet UI (Frontend Agent)
├── tests/         # Cross-module fixtures, contract & E2E tests (QA Agent)
├── .env.example   # Environment configuration template
└── .gitignore     # Git ignore rules
```

---

## Key Documentation

- [MVP Scope](docs/MVP_SCOPE.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [Data Model](docs/DATA_MODEL.md)
- [API Contract](docs/API_CONTRACT.md)
- [Acceptance Criteria](docs/ACCEPTANCE_CRITERIA.md)
- [Implementation Plan](docs/IMPLEMENTATION_PLAN.md)
- [Agent Workflow & Ownership Rules](docs/AGENT_WORKFLOW.md)

---

## Setup (Planned for M2–M7)

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Backend, CV, and Frontend run instructions will be updated as M2–M7 milestones land.
