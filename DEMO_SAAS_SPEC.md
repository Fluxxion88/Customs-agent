# TNVED Agent — Demo SaaS Dashboard

## Overview
Web dashboard for demonstrating the TNVED classification system to СДЭК.
User uploads an Excel file → sees real-time processing log → gets ROI dashboard → downloads corrected file.

**Stack**: FastAPI backend + vanilla HTML/CSS/JS frontend (single page, no React needed for demo).
**Deployment**: Backend on Railway, Frontend served from same FastAPI (static files).
**Core pipeline**: REUSE existing Python modules (phase1-5, tnved_db, column_detector, etc.) unchanged.

---

## Demo Flow (from client's requirements)

### Step 1: File Upload
- Drag-and-drop area + file picker button
- Accept .xlsx files only
- Show filename and row count preview after upload

### Step 2: Real-Time Processing Log
This is the KEY demo feature. While the pipeline runs, stream log lines to the browser via Server-Sent Events (SSE). Each line shows what the system is doing:

```
⏳ Строка 1/9: Переход по ссылке cremedelacreme.shop...
✅ Строка 1/9: Найден бренд Ex Nihilo. Категория: парфюмерная вода. Анализ состава...
✅ Строка 1/9: Код 3303009000 — Парфюмерная вода. Подтверждено ✓
⏳ Строка 2/9: Переход по ссылке cremedelacreme.shop...
✅ Строка 2/9: Найден бренд Astier De Villatte. Категория: парфюмерная вода.
🔴 Строка 2/9: Исходный код 3303001000 (Духи) → Исправлен на 3303009000 (Парфюмерная вода)
⏳ Строка 6/9: Переход по ссылке gomez.moda...
✅ Строка 6/9: Найден бренд Michael Kors. Материал: genuine leather. Пол: женский.
🟢 Строка 6/9: Код 4202210000 — Сумка кожаная. Совпадает с исходным ✓
⏳ Строка 7/9: Переход по ссылке gomez.moda...
✅ Строка 7/9: Найден бренд Calvin Klein Jeans. Материал: текстиль.
🔴 Строка 7/9: Исходный код 4202210000 (кожа) → Исправлен на 4202229000 (текстиль)
⏳ Строка 9/9: Переход по ссылке www.cettire.com...
⚠️  Строка 9/9: Ссылка недоступна. Поиск по артикулу... Найден: Merino Wool Knitwear
🟡 Строка 9/9: Код 6110119000 — Свитер шерстяной. Требует проверки человеком.
```

Log format: emoji + row counter + what system is doing + result.
Three result types:
- 🟢 **Verified**: original code was correct
- 🔴 **Corrected**: code was wrong, replaced with correct one
- 🟡 **Flagged**: needs human review (broken URL or LLM disagreement)

### Step 3: ROI Dashboard (appears after processing completes)
Big numbers, clear visual:

```
┌──────────────────────────────────────────────────────┐
│          💰 Результат обработки                       │
│                                                       │
│  📦 Проверено позиций:          150                   │
│  🔴 Исправлено кодов:           42                    │
│  💶 Сэкономлено на кодах:       42 × 3€ = 126€       │
│                                                       │
│  📋 Уникальных деклараций:      12 (было 30)          │
│  💶 Сэкономлено на декларациях: 18 × 100€ = 1,800€   │
│                                                       │
│  ═══════════════════════════════════════              │
│  💰 ИТОГО СЭКОНОМЛЕНО:          1,926€               │
│  ⏱  Время обработки:            47 секунд             │
│  👨‍💻 Человеку потребовалось бы:  ~4.5 часа            │
│  ═══════════════════════════════════════              │
│                                                       │
│  ⚠️  Требует внимания человека:  3 позиции            │
│                                                       │
│  [📥 Скачать исправленный файл]                       │
└──────────────────────────────────────────────────────┘
```

ROI calculations:
- corrected_count × 3€ = savings on wrong codes
- (original_declarations - grouped_declarations) × 100€ = savings on declarations
- original_declarations = count of unique TNVED codes in INPUT file
- grouped_declarations = count of unique TNVED codes in OUTPUT file
- human_time = total_rows × 3 minutes (manual classification estimate)

### Step 4: Download Corrected File
The output .xlsx file has the standard 38-column ethalon format PLUS one extra column at the end:

**Column 39: "Комментарий ИИ"** — AI reasoning for each row:
- Verified: "Код 3303009000 подтверждён. Категория: парфюмерная вода (Eau de Parfum)."
- Corrected: "Исходный код 4202210000 (кожа) заменён на 4202229000 (текстиль). Бренд Calvin Klein Jeans, по данным сайта материал: текстиль."
- Flagged: "Ссылка недоступна. Код 6110119000 определён по описанию (Merino Wool). Рекомендуется ручная проверка."

**Traffic light row coloring:**
- 🟢 Green fill (#C6EFCE): code was correct in original file, verified
- 🟡 Yellow fill (#FFEB9C): flagged for human review  
- 🔴 Red fill (#FFC7CE): code was corrected (changed from original)
- No fill: new code assigned (original had no code)

---

## Technical Architecture

```
┌─────────────────────────────────────────────┐
│  Browser (single HTML page)                  │
│  ┌─────────┐  ┌──────────┐  ┌────────────┐ │
│  │ Upload   │→ │ Log view │→ │ ROI dash   │ │
│  │ dropzone │  │ (SSE)    │  │ + download │ │
│  └─────────┘  └──────────┘  └────────────┘ │
└──────────────────┬──────────────────────────┘
                   │ HTTP + SSE
┌──────────────────▼──────────────────────────┐
│  FastAPI backend (app.py)                    │
│                                              │
│  POST /api/upload    → save file, return ID  │
│  GET  /api/process/{id}  → SSE stream        │
│  GET  /api/download/{id} → return xlsx       │
│  GET  /               → serve index.html     │
│                                              │
│  Background: runs pipeline phases 1-5        │
│  Emits SSE events for each row processed     │
└──────────────────────────────────────────────┘
```

### Backend (app.py) — Single file FastAPI app

```python
from fastapi import FastAPI, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from sse_starlette.sse import EventSourceResponse
import asyncio, uuid, json, os

app = FastAPI()

# Store jobs in memory (demo only, no database needed)
jobs = {}  # {job_id: {status, input_path, output_path, stats, log_lines}}

@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...)):
    job_id = str(uuid.uuid4())[:8]
    path = f"uploads/{job_id}_{file.filename}"
    os.makedirs("uploads", exist_ok=True)
    with open(path, "wb") as f:
        f.write(await file.read())
    
    # Quick preview: count rows
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb.active
    row_count = ws.max_row - 1  # minus header
    wb.close()
    
    jobs[job_id] = {
        "status": "uploaded",
        "input_path": path,
        "output_path": None,
        "filename": file.filename,
        "row_count": row_count,
        "stats": None,
        "log_lines": [],
    }
    return {"job_id": job_id, "filename": file.filename, "row_count": row_count}

@app.get("/api/process/{job_id}")
async def process_file(job_id: str):
    """SSE endpoint — streams processing log, then final stats."""
    job = jobs.get(job_id)
    if not job:
        return {"error": "Job not found"}
    
    async def event_generator():
        # Run pipeline with callback that emits SSE events
        job["status"] = "processing"
        
        # ... run phases 1-5 with progress callbacks ...
        # Each callback does:
        #   yield {"event": "log", "data": json.dumps({"line": "🟢 Строка 1/9: ..."})}
        
        # After completion:
        #   yield {"event": "complete", "data": json.dumps(stats)}
    
    return EventSourceResponse(event_generator())

@app.get("/api/download/{job_id}")
async def download_file(job_id: str):
    job = jobs.get(job_id)
    if not job or not job["output_path"]:
        return {"error": "File not ready"}
    return FileResponse(job["output_path"], filename=f"corrected_{job['filename']}")

# Serve frontend
app.mount("/", StaticFiles(directory="static", html=True), name="static")
```

### Frontend (static/index.html) — Single HTML file

Three screens (shown/hidden with JS, no page reloads):

**Screen 1: Upload**
- Company logo area (placeholder)
- Title: "ТН ВЭД Классификатор"
- Subtitle: "Загрузите реестр для проверки и исправления кодов"
- Drag-and-drop zone with dashed border
- "Выбрать файл" button
- After upload: show filename + "150 позиций" + "Начать проверку" button

**Screen 2: Processing**  
- Progress bar at top (fills as rows process)
- Counter: "Обработано: 42/150"
- Live log area (auto-scrolling terminal-style dark background):
  - Each line appears with typing animation (50ms per line)
  - Color-coded: green/yellow/red emoji
  - Fixed height with scroll

**Screen 3: Results**
- ROI dashboard (big cards with numbers, animate counting up)
- Stats cards: verified / corrected / flagged counts
- Total savings in big green text
- "Скачать исправленный файл" button (prominent, centered)
- "Загрузить новый файл" link below

### Design
- Clean, professional, minimal
- White background, dark text
- Blue accent color (#1a73e8)
- Font: Inter or system sans-serif
- Cards with subtle shadows
- NO frameworks needed — pure HTML/CSS/JS
- Mobile-friendly (but demo is on laptop)

---

## Changes to Pipeline for Demo Mode

The existing pipeline modules stay UNCHANGED. We add a thin wrapper:

### `pipeline_runner.py` — Wraps pipeline with progress callbacks

```python
async def run_pipeline_with_callbacks(input_path, output_path, callback):
    """
    Run the full pipeline, calling callback(event) at each step.
    callback receives: {"type": "log"|"progress"|"complete", "data": {...}}
    """
    
    # Read input
    rows, fmt = read_input(input_path)
    total = len(rows)
    await callback({"type": "log", "data": f"📦 Загружено {total} позиций"})
    
    # Phase 1: Fetch URLs
    for i, row in enumerate(rows):
        url = row.get("url", "")
        if url:
            await callback({"type": "log", "data": f"⏳ Строка {i+1}/{total}: Переход по ссылке {extract_domain(url)}..."})
        site_result = await fetch_single(row)
        
        if site_result.material:
            await callback({"type": "log", "data": f"✅ Строка {i+1}/{total}: Материал: {site_result.material}. Бренд: {row.get('brand', '?')}"})
        elif site_result.url_status == "failed":
            await callback({"type": "log", "data": f"⚠️  Строка {i+1}/{total}: Ссылка недоступна. Поиск по описанию..."})
        
        await callback({"type": "progress", "data": {"phase": 1, "current": i+1, "total": total}})
    
    # Phase 2-4: Classify + Verify (batched, so log per batch result)
    # ... emit log lines showing classification decisions ...
    
    # After classification, emit per-row results:
    for i, row in enumerate(rows):
        result = classifications[i]
        original_code = row.get("original_tnved_code")
        new_code = result["code"]
        
        if original_code and str(original_code) == new_code:
            status = "verified"
            await callback({"type": "log", "data": f"🟢 Строка {i+1}/{total}: Код {new_code} подтверждён ✓"})
        elif original_code and str(original_code) != new_code:
            status = "corrected"
            await callback({"type": "log", "data": f"🔴 Строка {i+1}/{total}: Код {original_code} → исправлен на {new_code}"})
        elif verifications[i]["status"] == "CONFLICT":
            status = "flagged"
            await callback({"type": "log", "data": f"🟡 Строка {i+1}/{total}: Код {new_code} — требует проверки"})
        else:
            status = "new"
            await callback({"type": "log", "data": f"✅ Строка {i+1}/{total}: Назначен код {new_code}"})
    
    # Phase 5: Assemble with traffic light colors + AI comment column
    # ... build output with column 39 "Комментарий ИИ" ...
    
    # Calculate ROI stats
    stats = {
        "total_rows": total,
        "verified_count": count_verified,
        "corrected_count": count_corrected,
        "flagged_count": count_flagged,
        "savings_codes": count_corrected * 3,  # euros
        "original_declarations": len(set(original_codes)),
        "grouped_declarations": len(set(new_codes)),
        "savings_declarations": (len(set(original_codes)) - len(set(new_codes))) * 100,
        "total_savings": ...,
        "processing_time_seconds": elapsed,
        "human_time_minutes": total * 3,
    }
    
    await callback({"type": "complete", "data": stats})
```

### Output File Modifications (phase5_assemble.py changes)

Add to the output:
1. **Column 39: "Комментарий ИИ"** — AI reasoning text
2. **Row colors based on status:**
   - Verified (original code matched): green fill (#C6EFCE)
   - Corrected (original code was wrong): red fill (#FFC7CE)  
   - Flagged (needs human review): yellow fill (#FFEB9C)
   - New (no original code): no fill

---

## File Structure

```
tnved-agent/
├── ... (existing pipeline files unchanged) ...
├── app.py                    # FastAPI backend
├── pipeline_runner.py        # Pipeline wrapper with callbacks
├── static/
│   ├── index.html           # Single-page frontend
│   ├── style.css            # Styles
│   └── app.js               # Frontend logic (upload, SSE, ROI display)
├── uploads/                  # Temporary upload storage
└── outputs/                  # Temporary output storage
```

## Running

```bash
pip install fastapi uvicorn sse-starlette python-multipart
uvicorn app:app --host 0.0.0.0 --port 8000
```

Open http://localhost:8000 in browser.

## Deployment (Railway)

railway.json:
```json
{
  "build": {"builder": "NIXPACKS"},
  "deploy": {
    "startCommand": "uvicorn app:app --host 0.0.0.0 --port $PORT",
    "healthcheckPath": "/api/health"
  }
}
```

requirements.txt addition:
```
fastapi
uvicorn
sse-starlette
python-multipart
```
