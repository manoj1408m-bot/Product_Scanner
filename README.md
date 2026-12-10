# NIYAM 360

**Autonomous AI-Powered Packaged Commodity Compliance Investigator**  
*Scan. Investigate. Verify. Prevent.*  
Problem ID: **SIH26034** — Legal Metrology (Packaged Commodities) Rules, 2011

---

## Overview

NIYAM 360 is an evidence-driven regulatory intelligence platform built to investigate packaged commodities under the **Legal Metrology (Packaged Commodities) Rules, 2011** and sector-specific regulations (FSSAI Labelling & Display Regulations 2020, Cosmetics Rules 2020, Drugs & Cosmetics Rules 1945).

Unlike conventional single-shot barcode or OCR apps, NIYAM 360:
1. Gates incoming images for blur, glare, brightness, contrast, and resolution before OCR.
2. Uses an **Autonomous AI Inspection Agent** state machine (`OBSERVE → ANALYZE → REQUEST_EVIDENCE → CROSS_VERIFY → EVALUATE → REVIEW → COMPLETE`) to actively request missing rear/side package views and receipts.
3. Cross-verifies **four independent evidence sources** (Physical Label, Barcode Database, E-Commerce Listing, Purchase Receipt with PII redaction).
4. Evaluates compliance using a **deterministic, version-controlled Legal Rule Engine**—never an LLM making legal verdicts and never classifying unreadable text as a confirmed violation.

---

## Key Innovations Implemented

1. **Autonomous AI Inspection Agent** (`backend/app/services/autonomous_agent.py`)
2. **Interactive 3D Product Digital Twin** (`frontend/src/components/three/ProductDigitalTwin3D.tsx`) with 2D 6-face fallback
3. **Quad-Layer Verification Engine** (`backend/app/services/quad_verifier.py`)
4. **Batch Evolution Intelligence & Digital Fingerprints** (`backend/app/routers/modules_router.py`)
5. **AI Label Forensic Analysis (OpenCV ELA, sticker contours, glare, alignment)** (`backend/app/services/forensics_service.py`)
6. **Interactive Compliance Repair Studio** (`frontend/src/pages/ComplianceRepairStudioPage.tsx`)
7. **Physical Quantity Verification (Legal Metrology First Schedule MPE tolerances)** (`backend/app/services/quantity_service.py`)
8. **Regulatory Time Machine** (`frontend/src/pages/RegulatoryTimeMachinePage.tsx`)
9. **Predictive Inspection Intelligence** (`backend/app/services/analytics_service.py`)
10. **Compliance Stress Testing Laboratory** (`backend/app/services/stress_test_service.py`)

---

## Project Structure

```text
Product Scanner/
├── backend/
│   ├── alembic/                  # Database migrations
│   ├── app/
│   │   ├── routers/              # Modular FastAPI endpoints
│   │   ├── services/             # OCR, Quality, Classifier, Rule Engine, Forensics, PDF, Stress Lab
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── main.py
│   │   ├── models.py             # Normalized 24-table SQLAlchemy schema
│   │   ├── schemas.py            # Pydantic v2 schemas
│   │   └── security.py           # JWT, RBAC, SSRF guard, PII redaction, file validation
│   ├── tests/
│   │   └── test_niyam360.py      # Pytest unit & API integration suite
│   ├── alembic.ini
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── layout/           # Responsive 16-route sidebar dashboard shell
│   │   │   ├── three/            # Lazy-loaded Three.js Hero & Digital Twin
│   │   │   └── ui/               # Reusable UI primitives
│   │   ├── context/              # Auth & Theme/Reduced-Motion contexts
│   │   ├── lib/                  # API client & IndexedDB offline draft queue
│   │   └── pages/                # Landing, Auth, Overview, Scanner, Workspace & 10 Innovation views
│   ├── Dockerfile
│   └── package.json
├── .env.example
├── docker-compose.yml
├── PROJECT_STATUS.md
└── README.md
```

---

## Local Installation & Running

### 1. Backend Setup (Python + FastAPI)

```powershell
cd backend
python -m venv .venv --system-site-packages
.venv\Scripts\pip.exe install -r requirements.txt
.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

Interactive Swagger/OpenAPI docs will be available at: `http://localhost:8000/docs`

### 2. Frontend Setup (React + TypeScript + Vite)

```powershell
cd frontend
npm install --legacy-peer-deps
npm run dev
```

Open `http://localhost:5173` in your browser. The Vite dev server proxies `/api/*` requests to `http://127.0.0.1:8000`.

### 3. Optional Docker Deployment

```powershell
docker compose up --build
```

---

## Hackathon Demo Accounts & Scenarios

Clearly labeled demonstration accounts (isolated from non-demo records; password `Demo@1234`):

- **Consumer Mode:** `consumer.demo@niyam360.in`
- **Inspector Mode:** `inspector.demo@niyam360.in`
- **Manufacturer Mode:** `manufacturer.demo@niyam360.in`
- **Admin Sandbox Mode:** `admin.demo@niyam360.in`

Pre-seeded synthetic demonstration scenarios:
1. **Scenario 1 (`DEMO-INV-001`):** Passing Evaluated Checks (NutriGrain Digestive Biscuits, barcode `8901058851236`)
2. **Scenario 2 (`DEMO-INV-002`):** Potentially Non-Compliant Product (VedaPure Face Serum, barcode `8901491101837` — missing MRP, Consumer Care & Expiry)
3. **Scenario 3 (`DEMO-INV-003`):** Quad-Layer Investigation (VoltSync USB-C Cable, barcode `8906010501235` — online quantity/origin mismatch + receipt overcharging above MRP)

---

## Running Tests

### Backend Tests
```powershell
cd backend
.venv\Scripts\pytest.exe -v tests/test_niyam360.py
```

### Frontend Type-Check, Lint & Build
```powershell
cd frontend
npx tsc -b
npm run lint
npm run build
```

---

## Known Limitations & Hardware/API Notes

- **OCR Engine:** Uses RapidOCR (PaddleOCR PP-OCRv4 ONNX models) for English/Latin and regex/NLP support for Hindi/Indian label markers. Full Devanagari/Tamil neural recognition depends on installing dedicated multi-language OCR model packs (`tesseract` or PaddleOCR Indic weights).
- **Product Image Classifier:** Uses a hybrid OCR-text, keyword, barcode-metadata, and OpenCV color/brightness heuristic fallback rather than a custom-trained retail packaging CNN dataset.
- **External APIs:** Queries Open Food Facts and Open Beauty Facts live when internet access is available, with graceful offline fallback. Official GS1 India registry access requires commercial/authorized credentials.
- **Weighing Hardware:** Physical Quantity Verification supports manual scale entry cleanly; Bluetooth/ESP32/HX711 load-cell live streaming requires pairing external hardware.
- **Legal Disclaimer:** Passing evaluated automated checks does not certify full legal compliance. Automated and forensic outputs are decision-support findings requiring human verification.
