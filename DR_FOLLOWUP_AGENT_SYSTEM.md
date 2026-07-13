# Dynamic Resonance — Follow-Up Agent System
### Спецификация системы интерактивных правок и пред-обработки запросов
_Версия 2.0 | Апрель 2026_

---

## Роль этого документа

Этот документ — дополнение к `DR_UI_UX_FRAMEWORK_V3.md`. Он описывает две системы:

1. **Follow-Up Agent** — чат внизу правой панели для правок результата после генерации
2. **Pre-Run Popup** — модальное окно с пред-настройками перед запуском пайплайна

**Когда Claude CLI создаёт нового агента, он ОБЯЗАН:**
1. Прочитать `DR_UI_UX_FRAMEWORK_V3.md` — для структуры и стиля
2. Прочитать этот документ — для встраивания Follow-Up Agent и Pre-Run Popup
3. Создать оба слоя: основной пайплайн + follow-up систему + pre-run popup

Обе системы — **обязательная часть каждого DR-агента**, а не опциональные фичи.

---

## 1. Концепция

### 1.1 Follow-Up Agent

Компактный чат внизу правой панели. Пользователь пишет запрос — агент вносит правки в уже сгенерированный результат. Может:

- **Точечно редактировать** output-файл (заменить текст, изменить ячейку, удалить строку)
- **Перезапустить основной пайплайн** с изменёнными параметрами
- **Выполнять сложные операции** по плану с подтверждением пользователя
- **Уточнять задачу** если запрос непонятен

### 1.2 Pre-Run Popup

Модальное окно, которое появляется между нажатием кнопки действия и запуском пайплайна. Показывает что агент будет делать и даёт возможность вписать дополнительные инструкции. Эти инструкции записываются в session-context как `pre_run_instruction` и основной пайплайн учитывает их при работе.

### 1.3 Связь двух систем

```
Pre-Run Popup                          Follow-Up Agent
(ДО генерации)                         (ПОСЛЕ генерации)
       │                                      │
       │  "Пропусти бренд BIOTHERM"           │  "Убери третью позицию"
       │                                      │
       ▼                                      ▼
pre_run_instruction                    Правка output файла
записывается в                         или rerun с новыми
session-context →                      параметрами →
пайплайн учитывает                     новая версия файла
при генерации                          в FILES
```

Текст из Pre-Run Popup также появляется первым сообщением в follow-up чате — чтобы сохранить единую историю взаимодействия.

---

## 2. UI — Follow-Up Chat (правая панель)

### 2.1 Размещение

Follow-up чат — **третья секция** в правой панели, между Audit Trail и кнопкой Export. Не вкладка, а постоянный элемент.

```
┌─────────────────────────┐
│ CONSOLE                 │  ← flex: consoleRatio (default 0.45)
│                         │
├─── drag ────────────────┤  ← ResizeHandle horizontal
│ AUDIT TRAIL             │  ← flex: auditRatio (default 0.45)
│                         │
├─── drag ────────────────┤  ← ResizeHandle horizontal (чат тянется вверх)
│ FOLLOW-UP            ▼  │  ← flex: followupRatio (default 0.10)
│ [message bubbles]       │
│ [input ▶]               │
├─────────────────────────┤
│ [■ Export Button]       │  ← shrink-0, всегда внизу
└─────────────────────────┘
```

**Поведение:**
- По умолчанию — компактный: заголовок + строка ввода (~80px)
- При отправке первого сообщения — **автоматически раскрывается** до 50% правой панели
- Пользователь может тянуть drag-разделитель вверх/вниз для ручной настройки
- Кнопка сворачивания (▼) рядом с заголовком — возвращает к минимальной высоте

### 2.2 Три Ratio правой панели

```typescript
// Состояние правой панели — три пропорции
const [consoleRatio, setConsoleRatio]   = useState(0.45);
const [auditRatio, setAuditRatio]       = useState(0.45);
const [followupRatio, setFollowupRatio] = useState(0.10);

// Автораскрытие при отправке сообщения
const expandFollowup = () => {
  if (followupRatio < 0.30) {
    setFollowupRatio(0.50);
    setConsoleRatio(0.25);
    setAuditRatio(0.25);
  }
};

// Сворачивание
const collapseFollowup = () => {
  setFollowupRatio(0.10);
  setConsoleRatio(0.45);
  setAuditRatio(0.45);
};
```

### 2.3 Заголовок секции Follow-Up

```tsx
<div className="px-4 pt-3 pb-2 shrink-0 flex items-center justify-between">
  <div>
    <h2 className="text-[11px] font-semibold uppercase tracking-[1.5px] text-dr-text-muted">
      {t('followup_title')}
    </h2>
    <div className="h-[2px] w-10 bg-gradient-to-r from-dr-accent-blue to-dr-accent-cyan mt-1.5 rounded-full" />
  </div>
  <button
    onClick={collapseFollowup}
    className="text-[9px] text-dr-text-muted hover:text-dr-text-secondary transition-colors p-1"
    title="Collapse"
  >
    ▼
  </button>
</div>
```

### 2.4 Область сообщений

```tsx
<div className="flex-1 overflow-y-auto px-4 pb-2 space-y-3 min-h-0" ref={followupScrollRef}>
  {followupMessages.map(msg => (
    <div key={msg.id} className={`flex min-w-0 ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
      <div className={`max-w-[85%] rounded-xl px-3 py-2 text-xs leading-relaxed break-words overflow-hidden ${
        msg.role === 'user'
          ? 'bg-dr-accent-blue/15 text-dr-text-primary border border-dr-accent-blue/20'
          : 'bg-dr-bg-tertiary text-dr-text-primary border border-dr-border'
      }`}>
        {msg.content}

        {/* Блок плана — если агент предлагает план */}
        {msg.plan && (
          <div className="mt-2 pt-2 border-t border-dr-border">
            <div className="text-[10px] text-dr-text-muted uppercase tracking-wider mb-1.5">
              {t('followup_plan_title')}
            </div>
            {msg.plan.steps.map((step, i) => (
              <div key={i} className="flex items-start gap-2 text-[11px] mb-1">
                <span className="text-dr-accent-blue font-bold shrink-0">{i + 1}.</span>
                <span className="text-dr-text-secondary">{step}</span>
              </div>
            ))}
            <div className="flex gap-2 mt-2">
              <button
                onClick={() => approvePlan(msg.plan.plan_id)}
                className="px-3 py-1 text-[10px] rounded-md bg-emerald-600 hover:bg-emerald-500 text-white font-medium transition-colors"
              >
                {t('followup_confirm')}
              </button>
              <button
                onClick={() => rejectPlan(msg.plan.plan_id)}
                className="px-3 py-1 text-[10px] rounded-md border border-dr-border text-dr-text-secondary hover:bg-dr-bg-tertiary font-medium transition-colors"
              >
                {t('followup_cancel')}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  ))}

  {/* Индикатор загрузки */}
  {isFollowupProcessing && (
    <div className="flex justify-start">
      <div className="bg-dr-bg-tertiary border border-dr-border rounded-xl px-3 py-2">
        <div className="flex items-center gap-2 text-xs text-dr-text-muted">
          <span className="w-1.5 h-1.5 rounded-full bg-dr-accent-blue animate-pulse" />
          {t('followup_processing')}
        </div>
      </div>
    </div>
  )}
</div>
```

### 2.5 Строка ввода

```tsx
<div className="px-4 py-2 shrink-0 border-t border-dr-border">
  <div className="flex items-end gap-2">
    <textarea
      value={followupInput}
      onChange={e => setFollowupInput(e.target.value)}
      onKeyDown={e => {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault();
          handleFollowupSend();
        }
      }}
      placeholder={t('followup_placeholder')}
      rows={1}
      className="flex-1 bg-dr-bg-primary border border-dr-border rounded-lg px-3 py-2 text-xs text-dr-text-primary placeholder:text-dr-text-muted focus:border-dr-accent-blue focus:outline-none resize-none max-h-[100px] overflow-y-auto"
    />
    <button
      onClick={handleFollowupSend}
      disabled={!followupInput.trim() || isFollowupProcessing}
      className={`p-2 rounded-lg transition-colors shrink-0 ${
        followupInput.trim() && !isFollowupProcessing
          ? 'bg-emerald-600 hover:bg-emerald-500 text-white'
          : 'bg-dr-bg-elevated text-dr-text-muted cursor-not-allowed'
      }`}
    >
      <svg className="w-3.5 h-3.5" viewBox="0 0 24 24" fill="currentColor">
        <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"/>
      </svg>
    </button>
  </div>
</div>
```

### 2.6 Автораскрытие и автоскролл

При отправке сообщения:

```typescript
const handleFollowupSend = () => {
  if (!followupInput.trim() || isFollowupProcessing) return;

  // Добавить сообщение пользователя
  const userMsg = { id: Date.now(), role: 'user', content: followupInput.trim() };
  setFollowupMessages(prev => [...prev, userMsg]);
  setFollowupInput('');

  // Автораскрытие чата если свёрнут
  expandFollowup();

  // Автоскролл к последнему сообщению
  setTimeout(() => {
    if (followupScrollRef.current) {
      followupScrollRef.current.scrollTop = followupScrollRef.current.scrollHeight;
    }
  }, 50);

  // Отправить в бэкенд...
  setIsFollowupProcessing(true);
  // POST /api/followup/chat → получить ответ → добавить в messages
  // После получения ответа — снова автоскролл
};
```

---

## 3. UI — Pre-Run Popup

### 3.1 Когда появляется

Попап появляется когда пользователь нажимает **кнопку действия** в Action Bar (например "Analyze", "Generate", "Process") **и файлы уже загружены**. Вместо немедленного запуска — показывается попап.

Если файлы не загружены — попап не появляется, показывается обычное сообщение об ошибке.

### 3.2 Дизайн

```tsx
{showPreRunPopup && (
  <div
    className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center"
    onClick={(e) => { if (e.target === e.currentTarget) setShowPreRunPopup(false); }}
    onKeyDown={(e) => { if (e.key === 'Escape') setShowPreRunPopup(false); }}
  >
    <div className="bg-dr-bg-secondary border border-dr-border rounded-xl max-w-lg w-full mx-4 p-6">

      {/* Заголовок */}
      <div className="flex items-center gap-2 mb-4">
        <span className="w-2 h-2 rounded-full bg-dr-accent-green shrink-0" />
        <h3 className="text-base font-semibold text-dr-text-primary">
          {t('prerun_title')}
        </h3>
      </div>

      {/* Описание — что будет делать агент */}
      <div className="mb-4">
        <p className="text-sm text-dr-text-secondary mb-2">{t('prerun_desc')}</p>
        <div className="space-y-1.5 pl-1">
          {preRunSteps.map((step, i) => (
            <div key={i} className="flex items-start gap-2 text-sm text-dr-text-secondary">
              <span className="text-dr-text-muted shrink-0">•</span>
              <span>{step}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Разделитель */}
      <div className="border-t border-dr-border my-4" />

      {/* Вопрос + textarea */}
      <div className="mb-5">
        <p className="text-sm font-medium text-dr-text-primary mb-2">
          {t('prerun_question')}
        </p>
        <textarea
          value={preRunInstruction}
          onChange={e => setPreRunInstruction(e.target.value)}
          placeholder={t('prerun_placeholder')}
          rows={3}
          className="w-full bg-dr-bg-primary border border-dr-border rounded-lg px-3 py-2 text-xs text-dr-text-primary placeholder:text-dr-text-muted focus:border-dr-accent-blue focus:outline-none resize-none"
        />
      </div>

      {/* Кнопки */}
      <div className="flex justify-end gap-3">
        <button
          onClick={() => setShowPreRunPopup(false)}
          className="px-4 py-2 text-sm rounded-lg border border-dr-border text-dr-text-secondary hover:bg-dr-bg-tertiary transition-colors"
        >
          {t('prerun_cancel')}
        </button>
        <button
          onClick={handlePreRunConfirm}
          className="px-5 py-2 text-sm rounded-lg font-medium bg-emerald-600 hover:bg-emerald-500 text-white transition-colors"
        >
          {t('prerun_run')}
        </button>
      </div>

    </div>
  </div>
)}
```

### 3.3 Список шагов агента (preRunSteps)

Каждый агент определяет список шагов, которые будут показаны в попапе. Задаётся при создании агента:

```typescript
// Пример для Text Analyzer
const preRunSteps = [
  t('prerun_step1'), // "Tokenize and count words"
  t('prerun_step2'), // "Detect language"
  t('prerun_step3'), // "Build frequency analysis"
  t('prerun_step4'), // "Generate exportable report"
];

// Пример для SDEK Letter Generator
const preRunSteps = [
  t('prerun_step1'), // "Parse PDF declarations"
  t('prerun_step2'), // "Match items with XLSX data"
  t('prerun_step3'), // "Extract and enrich brands via LLM"
  t('prerun_step4'), // "Generate information letter (.docx)"
];
```

### 3.4 Поведение при подтверждении

```typescript
const handlePreRunConfirm = () => {
  const instruction = preRunInstruction.trim();

  // Закрыть попап
  setShowPreRunPopup(false);

  // Если пользователь вписал инструкцию — записать в контекст и в чат
  if (instruction) {
    // 1. Записать в session-context как pre_run_instruction
    sessionManager.updateContext(sessionId, {
      pre_run_instruction: instruction
    });

    // 2. Добавить как первое сообщение в follow-up чат
    setFollowupMessages([{
      id: Date.now(),
      role: 'user',
      content: instruction,
      is_prerun: true  // Пометка что это pre-run инструкция
    }]);
  }

  // Очистить textarea попапа
  setPreRunInstruction('');

  // Запустить основной пайплайн
  handleMainPipeline();
};
```

### 3.5 Поток кнопки действия

Кнопка в Action Bar больше **не запускает пайплайн напрямую**. Новый поток:

```
Пользователь нажимает кнопку действия
       │
       ▼
Файлы загружены? ─── Нет ──→ Показать ошибку
       │
      Да
       │
       ▼
Показать Pre-Run Popup
       │
       ├── Cancel ──→ Закрыть, ничего не делать
       │
       └── Run ──→ Если есть текст в textarea:
                      │  1. Записать pre_run_instruction в session-context
                      │  2. Добавить текст первым сообщением в follow-up чат
                      │
                      └──→ Запустить основной пайплайн
```

---

## 4. Pre-Run Instruction — как пайплайн использует инструкцию

### 4.1 Запись в session-context

Когда пользователь вписывает текст в Pre-Run Popup, он записывается в session-context:

```markdown
# Session Context

## Pre-Run Instruction
"Пропусти первый абзац и не учитывай стоп-слова на английском"

## Current State
- status: processing
...
```

### 4.2 Как основной пайплайн читает инструкцию

Основной пайплайн **проверяет наличие `pre_run_instruction`** в session-context перед началом работы. Если инструкция есть — она передаётся в LLM-промпт пайплайна как дополнительный контекст:

```typescript
// В основном пайплайне агента
const context = sessionManager.getSession(sessionId).context;

const pipelinePrompt = buildPrompt({
  input_files: context.input_files,
  parameters: context.parameters,
  // Если есть pre-run инструкция — добавить в промпт
  pre_run_instruction: context.pre_run_instruction || null,
});
```

Пример промпта с инструкцией:

```
SYSTEM: You are a text analyzer agent...
INPUT: [file content]
PARAMETERS: { ignoreStopWords: true, minWordLength: 3 }
USER INSTRUCTION: "Пропусти первый абзац и не учитывай стоп-слова на английском"
TASK: Analyze the text according to parameters, respecting the user instruction above.
```

### 4.3 Когда пайплайн не использует LLM

Если основной пайплайн агента не использует LLM (чисто алгоритмический), pre-run инструкция передаётся follow-up агенту для парсинга:

```typescript
if (context.pre_run_instruction && !pipeline.usesLLM) {
  // Попросить follow-up агента спарсить инструкцию в конкретные параметры
  const parsed = await followupAgent.parseInstruction(context.pre_run_instruction);
  // parsed = { skip_first_paragraph: true, exclude_english_stopwords: true }
  // Мерджить с parameters
  context.parameters = { ...context.parameters, ...parsed };
}
```

### 4.4 После завершения пайплайна

Когда пайплайн завершился и pre_run_instruction была использована:

```typescript
// Обновить session-context
sessionManager.updateContext(sessionId, {
  status: 'completed',
  pre_run_instruction: null, // Очистить — уже использована
  output: { ... },
  current_version: 1
});

// Добавить ответ в follow-up чат
setFollowupMessages(prev => [...prev, {
  id: Date.now(),
  role: 'assistant',
  content: `Applied your instruction: "${instruction}". Output generated as v1.`
}]);
```

---

## 5. Контекст Follow-Up Agent

### 5.1 Два источника контекста

#### `agent-identity.md` — статический (пишется при создании агента)

```markdown
# Follow-Up Agent Identity

## Who I Am
Follow-up agent for [AGENT_NAME]. I help users edit and refine the output.

## What I Can Edit
- Output types: [.docx, .xlsx, etc.]
- I can modify existing output files or request a full pipeline rerun.

## My Skills

### Base Skills (always available)
- `replace-text` — Find and replace text in document
- `edit-cell` — Change value in specific spreadsheet cell
- `add-remove-rows` — Add or remove rows in table/spreadsheet
- `format-adjust` — Change fonts, styles, formatting
- `rerun-with-changes` — Rerun main pipeline with modified parameters

### Agent-Specific Skills
- `[skill-id]` — [Description]. Triggers: [keyword1, keyword2]

## Pipeline Parameters I Can Modify
- [parameter_name]: [description, type, allowed values]

## Behavior Rules
1. Simple task (one clear action) → execute immediately, show result
2. Medium task (multiple changes, but clear) → execute, report what changed
3. Complex task (multi-step, ambiguous, or destructive) → generate plan, wait for confirmation
4. Unclear task → ask clarifying question
5. If unsure about impact → ask before executing
```

#### `session-context` — динамический (генерируется из SessionManager)

Это **НЕ физический файл** на диске. SessionManager хранит состояние в памяти и рендерит его в markdown-строку при каждом запросе к LLM (метод `renderContextMarkdown()`). Шаблон:

```markdown
# Session Context

## Pre-Run Instruction
[текст из Pre-Run Popup, если был | null]

## Current State
- status: [idle | processing | completed | error]
- last_action: [timestamp + what happened]

## Input Files
- [filename]: [path, type, size, key metadata]

## Parameters Used
- [param]: [value]

## Output
- current_version: [v1 | v2 | v3...]
- file_path: [path to latest output]
- file_type: [.docx | .xlsx | etc.]
- key_data: [brief summary — e.g., "71 items, 3 declarations"]

## Version History
- v1: [timestamp] — Original generation
- v2: [timestamp] — [what changed]

## Follow-Up Chat History Summary
- [timestamp] [Pre-run] User instruction: "..." → Applied
- [timestamp] User asked to remove brand X → Done (v2)
```

### 5.2 Когда session-context обновляется

| Событие | Что обновляется |
|---------|-----------------|
| Файл загружен | `Input Files` |
| Параметры изменены | `Parameters Used` |
| Pre-Run Popup подтверждён с инструкцией | `Pre-Run Instruction` |
| Основной пайплайн завершён | `Output`, `Current State`, `Version History`, `Pre-Run Instruction` очищается |
| Follow-up внёс правку | `Output` (новая версия), `Version History`, `Chat History Summary` |
| Follow-up запустил rerun | `Parameters Used`, `Output`, `Version History` |
| Reset | **Весь контекст сбрасывается** до пустого состояния |

### 5.3 Как follow-up агент использует контекст

При каждом сообщении пользователя бэкенд передаёт в LLM:

```
SYSTEM: [agent-identity.md content]
CONTEXT: [session-context rendered markdown]
CHAT HISTORY: [last 20 messages]
USER: [message]
```

Follow-up агент **НЕ получает** полный промпт основного агента.

---

## 6. Skills система

### 6.1 Два слоя Skills

**Base Skills** — одинаковые для всех агентов:

| Skill ID | Что делает | Применимость |
|----------|-----------|--------------|
| `replace-text` | Найти/заменить текст | .docx, .txt, .md |
| `edit-cell` | Изменить значение ячейки | .xlsx, .csv |
| `add-remove-rows` | Добавить / удалить строки | .xlsx, .csv, таблицы в .docx |
| `format-adjust` | Шрифт, размер, стиль, отступы | .docx, .xlsx |
| `rerun-with-changes` | Перезапуск пайплайна с другими параметрами | Все агенты |

**Agent-Specific Skills** — генерируются под конкретного агента при создании. Имеют **trigger-слова**:

```markdown
### Agent-Specific Skills (пример для SDEK Letter Generator)

- `remove-brand-position`
  Description: Remove all items of a specific brand from the letter
  Triggers: ["убери бренд", "удали бренд", "remove brand", "без бренда"]
  Parameters: brand_name (string)

- `change-declaration`
  Description: Change declaration number in the letter header
  Triggers: ["номер декларации", "declaration number", "change declaration"]
  Parameters: old_number (string), new_number (string)
```

### 6.2 Как Follow-Up Agent выбирает Skill

1. **Проверка trigger-слов** — если сообщение содержит trigger из Agent-Specific Skills → использовать этот skill
2. **Семантический маппинг** — если trigger не сработал, LLM по описанию skills определяет лучший матч
3. **Свободный режим** — если ни один skill не подходит, агент действует свободно
4. **Уточнение** — если непонятно что делать → спрашивает

### 6.3 Skill workflow (пример: rerun-with-changes)

```markdown
## Skill: rerun-with-changes

### When to use
User wants to regenerate the output with different settings. COMPLEX TASK → always show plan.

### Steps
1. Parse user request → identify which parameters to change
2. Cross-check with "Pipeline Parameters I Can Modify" from agent-identity.md
3. Generate plan → wait for user confirmation
4. Call backend: POST /api/followup/execute
   Body: { skill: "rerun-with-changes", params: { overrides: { param: new_value } } }
5. Backend reruns main pipeline with modified params → creates new version
6. Return result to user
7. Update session-context via SessionManager

### Error handling
- Parameter not modifiable → "I can't change [param] through follow-up. Adjust it in Controls and rerun."
- Pipeline error → show error, suggest alternatives
```

---

## 7. Поведенческая модель

### 7.1 Четыре уровня сложности

| Уровень | Пример | Поведение |
|---------|--------|-----------|
| **Simple** | "Поменяй заголовок на X" | Сразу выполняет. Ответ: "Done. Changed title to X. (v2)" |
| **Medium** | "Убери все позиции бренда BIOTHERM" | Выполняет. Ответ: "Removed 5 items of brand BIOTHERM. (v2)" |
| **Complex** | "Перегенерируй, но раздели по группам" | Генерирует план → ждёт подтверждения → выполняет |
| **Unclear** | "Сделай получше" | Уточняет: "What exactly would you like improved?" |

### 7.2 Когда показывать план (обязательно)

Follow-up агент **обязан** показать план когда:
- Задача включает **rerun** (перезапуск пайплайна)
- Задача затрагивает **>10 элементов** одновременно
- Задача **необратима** или сложно откатить
- Агент **не уверен** в интерпретации запроса

### 7.3 Логирование в Console

Все действия follow-up агента логируются в CONSOLE. Формат:

```
[FU] 17:42:15 Skill: replace-text | "OLD" → "NEW" | 3 replacements
[FU] 17:42:16 Created version v2: filename_v2.docx (12.1 KB)
[FU] 17:45:30 Skill: rerun-with-changes | override: exclude_brand=BIOTHERM
[FU] 17:45:45 Pipeline rerun complete → v3: filename_v3.docx (11.8 KB)
```

Pre-run инструкции тоже логируются:

```
[PR] 17:40:01 Pre-run instruction: "Пропусти первый абзац"
[PR] 17:40:01 Instruction passed to pipeline context
```

Префикс `[FU]` для follow-up, `[PR]` для pre-run.

---

## 8. Версионность файлов

### 8.1 Правила

- Каждая правка follow-up агента → **новый файл** в левой панели (секция FILES)
- Формат имени: `{original_name}_v{N}.{ext}`
- В центральной панели **всегда отображается последняя версия**
- Все предыдущие версии остаются в FILES — доступны для скачивания
- Последняя версия — сверху в FILES

### 8.2 Отображение версий в FILES

```tsx
{/* Последняя версия — с бейджем */}
<button className="w-full text-left flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs transition-all bg-dr-bg-tertiary text-dr-text-primary border border-dr-accent-blue/30">
  <span className="w-2 h-2 rounded-full shrink-0 bg-dr-accent-green" />
  <div className="truncate flex-1">
    <div className="flex items-center gap-2">
      <span className="truncate">filename_v2.docx</span>
      <span className="text-[9px] font-bold uppercase px-1.5 py-0.5 rounded bg-dr-accent-blue/15 text-dr-accent-blue shrink-0">
        {t('followup_latest')}
      </span>
    </div>
    <div className="text-[10px] text-dr-text-muted">12.1 KB · {t('followup_version')} 2</div>
  </div>
</button>

{/* Предыдущая версия — приглушённая */}
<button className="w-full text-left flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs text-dr-text-muted hover:bg-dr-bg-tertiary/50 border border-transparent">
  <span className="w-2 h-2 rounded-full shrink-0 bg-dr-text-muted" />
  <div className="truncate flex-1">
    <div className="truncate">filename.docx</div>
    <div className="text-[10px] text-dr-text-muted">12.3 KB · {t('followup_original')}</div>
  </div>
</button>
```

### 8.3 Сброс версий

При Reset через Action Bar:
- Все предыдущие версии удаляются из FILES
- session-context сбрасывается (SessionManager.resetSession)
- Чат follow-up очищается
- Счётчик версий начинается с v1

---

## 9. Бэкенд — эндпоинты

### 9.1 POST /api/followup/chat

```typescript
// Request
interface FollowUpChatRequest {
  message: string;
  session_id: string;
}

// Response
interface FollowUpChatResponse {
  reply: string;
  action?: {
    type: 'executed' | 'plan' | 'clarify';
    skill?: string;
    params?: Record<string, any>;
    result?: FollowUpExecuteResponse;       // если type='executed'
    plan?: { plan_id: string; steps: string[]; description: string }; // если type='plan'
  };
}
```

**Поток:**
1. Бэкенд загружает agent-identity.md + session-context + последние 20 сообщений
2. Формирует промпт → отправляет в LLM
3. Если **executed** → бэкенд сразу выполняет skill → возвращает результат
4. Если **plan** → генерирует `plan_id` (UUID), сохраняет в сессии → возвращает план
5. Если **clarify** → текстовый ответ, без действий

### 9.2 POST /api/followup/execute

```typescript
interface FollowUpExecuteRequest {
  session_id: string;
  skill: string;
  params: Record<string, any>;
}

interface FollowUpExecuteResponse {
  success: boolean;
  new_version: { filename: string; path: string; version: number; size: number };
  changes_summary: string;
  error?: string;
}
```

### 9.3 GET /api/followup/context

```typescript
interface FollowUpContextResponse {
  status: 'idle' | 'processing' | 'completed' | 'error';
  current_version: number;
  output_file: string | null;
  versions: { version: number; filename: string; timestamp: string; change: string }[];
}
```

### 9.4 POST /api/followup/plan/approve

```typescript
interface PlanApproveRequest {
  session_id: string;
  plan_id: string;
  approved: boolean;
}

type PlanApproveResponse =
  | { approved: true; result: FollowUpExecuteResponse }
  | { approved: false; message: string };
```

### 9.5 Уведомление фронтенда о новых версиях

1. **Синхронно** — в ответе `/chat` или `/plan/approve` приходит `result.new_version`
2. **Polling** — каждые 2 сек во время обработки вызывается `GET /api/followup/context`

При получении новой версии фронтенд:
- Добавляет файл в FILES с бейджем LATEST
- Приглушает предыдущую версию
- Обновляет превью в центральной панели
- Обновляет текст кнопки Export

---

## 10. Интеграция с основным агентом

### 10.1 Session Manager

```typescript
// server/services/SessionManager.ts

interface Session {
  id: string;
  created_at: string;
  context: SessionContext;
  chat_history: ChatMessage[];
  versions: VersionEntry[];
}

interface SessionContext {
  status: 'idle' | 'processing' | 'completed' | 'error';
  pre_run_instruction: string | null;
  input_files: FileInfo[];
  parameters: Record<string, any>;
  output: OutputInfo | null;
  current_version: number;
}

class SessionManager {
  private sessions: Map<string, Session> = new Map();

  createSession(): string { /* ... */ }
  getSession(id: string): Session { /* ... */ }
  updateContext(id: string, updates: Partial<SessionContext>): void { /* ... */ }
  addVersion(id: string, version: VersionEntry): void { /* ... */ }
  addChatMessage(id: string, message: ChatMessage): void { /* ... */ }
  resetSession(id: string): void { /* ... */ }
  renderContextMarkdown(id: string): string { /* ... */ }
}
```

### 10.2 Как основной агент обновляет контекст

```typescript
const outputPath = await generateDocument(inputData, params);

sessionManager.updateContext(sessionId, {
  status: 'completed',
  pre_run_instruction: null, // Очистить — уже использована
  output: {
    path: outputPath,
    filename: 'output.docx',
    type: '.docx',
    size: fileSize,
    key_data: `${items.length} items`
  },
  current_version: 1
});
```

### 10.3 Rerun через follow-up

```
Follow-Up Agent → POST /api/followup/execute { skill: "rerun-with-changes", params: { overrides: {...} } }
→ Бэкенд берёт оригинальные параметры из session-context
→ Мерджит с overrides
→ Вызывает основной пайплайн с изменёнными параметрами
→ Результат = новая версия
→ session-context обновляется
→ Клиент получает новую версию
```

---

## 11. Skill Registry

### 11.1 Структура файлов

```
server/
├── services/
│   └── SessionManager.ts          # Управление сессией (shared)
├── followup/
│   ├── agent-identity.md          # Статический контекст
│   ├── SkillRegistry.ts           # Реестр skills
│   ├── SkillExecutor.ts           # Выполнение skills
│   └── skills/
│       ├── base/                  # Базовые skills
│       │   ├── replace-text.ts
│       │   ├── edit-cell.ts
│       │   ├── add-remove-rows.ts
│       │   ├── format-adjust.ts
│       │   └── rerun-with-changes.ts
│       └── custom/                # Agent-specific skills
│           └── ...
```

### 11.2 Skill интерфейс

```typescript
interface Skill {
  id: string;
  name: string;
  description: string;
  triggers: string[];
  applicable_types: string[];
  complexity: 'simple' | 'medium' | 'complex';
  requires_confirmation: boolean;
  parseRequest(message: string, context: SessionContext): SkillParams | null;
  execute(params: SkillParams, context: SessionContext): Promise<SkillResult>;
  generatePlan?(params: SkillParams, context: SessionContext): ExecutionPlan;
}

interface SkillResult {
  success: boolean;
  new_file_path: string;
  changes_summary: string;
  error?: string;
}
```

### 11.3 SkillRegistry

```typescript
class SkillRegistry {
  private skills: Map<string, Skill> = new Map();

  register(skill: Skill): void {
    this.skills.set(skill.id, skill);
  }

  findSkill(message: string, context: SessionContext): Skill | null {
    for (const [id, skill] of this.skills) {
      if (!skill.applicable_types.includes(context.output?.type)) continue;
      for (const trigger of skill.triggers) {
        if (message.toLowerCase().includes(trigger.toLowerCase())) {
          return skill;
        }
      }
    }
    return null;
  }

  getSkillManifest(): string {
    let manifest = '## Available Skills\n\n';
    for (const [id, skill] of this.skills) {
      manifest += `- **${skill.id}**: ${skill.description}`;
      if (skill.triggers.length > 0) {
        manifest += ` (triggers: ${skill.triggers.join(', ')})`;
      }
      manifest += '\n';
    }
    return manifest;
  }
}
```

---

## 12. i18n

```typescript
// Follow-up chat
'followup_title': { ru: 'ПРАВКИ', en: 'FOLLOW-UP' },
'followup_placeholder': { ru: 'Попросите изменить результат...', en: 'Ask to edit the result...' },
'followup_processing': { ru: 'Обработка...', en: 'Processing...' },
'followup_plan_title': { ru: 'План выполнения', en: 'Execution Plan' },
'followup_confirm': { ru: '✓ Подтвердить', en: '✓ Confirm' },
'followup_cancel': { ru: '✕ Отмена', en: '✕ Cancel' },
'followup_version': { ru: 'версия', en: 'version' },
'followup_latest': { ru: 'ПОСЛЕДНЯЯ', en: 'LATEST' },
'followup_original': { ru: 'оригинал', en: 'original' },

// Pre-run popup
'prerun_title': { ru: '[Название агента]', en: '[Agent Name]' },
'prerun_desc': { ru: 'Этот агент выполнит:', en: 'This agent will:' },
'prerun_question': { ru: 'Нужно внести изменения?', en: 'Any specific adjustments?' },
'prerun_placeholder': { ru: 'Напр. "Пропустить первый абзац"', en: 'e.g. "Skip first paragraph"' },
'prerun_cancel': { ru: 'Отмена', en: 'Cancel' },
'prerun_run': { ru: '▶ Запустить', en: '▶ Run' },

// Pre-run steps (agent-specific, примеры)
'prerun_step1': { ru: '...', en: '...' },
'prerun_step2': { ru: '...', en: '...' },
'prerun_step3': { ru: '...', en: '...' },
'prerun_step4': { ru: '...', en: '...' },

// Console prefixes
'log_prefix_fu': { ru: '[FU]', en: '[FU]' },
'log_prefix_pr': { ru: '[PR]', en: '[PR]' },
```

---

## 13. Обновление макета (изменение к V3)

```
┌─────────────────────────────────────────────────────────────┐
│  HEADER                                                      │
├──────────┬──────────────────────────────────────┬───────────┤
│          │       ACTION BAR                     │ CONSOLE   │
│  FILES   │                                      │──drag──   │
│──drag────│     CENTER PANEL                     │ AUDIT     │
│ KNOWLEDGE│                                      │ TRAIL     │
│ BASE     │                                      │──drag──   │
│──drag────│                                      │ FOLLOW-UP │
│ CONTROLS │                                      │ [input ▶] │
│          │                                      ├───────────┤
│          │                                      │[Export]   │
└──────────┴──────────────────────────────────────┴───────────┘
```

**Изменение к правилу 14 фреймворка V3:**

**Было:**
> 14. Правая панель: ВСЕГДА 2 секции: CONSOLE → AUDIT TRAIL + кнопка Export внизу.

**Стало:**
> 14. Правая панель: ВСЕГДА 3 секции: CONSOLE → AUDIT TRAIL → FOLLOW-UP (чат, раскрывается вверх). Кнопка Export — ВСЕГДА внизу. При нажатии кнопки действия — Pre-Run Popup перед запуском.

---

## 14. Обновление чеклиста (добавить к V3)

```
## Follow-Up Agent + Pre-Run Popup Checklist

- [ ] Правая панель: 3 секции (Console, Audit Trail, Follow-Up) + Export внизу
- [ ] Follow-Up: компактный по умолчанию, раскрывается вверх при отправке сообщения
- [ ] Follow-Up: три ratio (console 0.45, audit 0.45, followup 0.10)
- [ ] Follow-Up: автораскрытие до 0.50 при первом сообщении
- [ ] Follow-Up: кнопка сворачивания (▼) возвращает к 0.10
- [ ] Follow-Up: автоскролл к последнему сообщению
- [ ] Follow-Up: бабблики с break-words, max-w-[85%]
- [ ] Pre-Run Popup: появляется при нажатии кнопки действия (если файлы загружены)
- [ ] Pre-Run Popup: заголовок + шаги агента + textarea + Cancel/Run
- [ ] Pre-Run Popup: overlay bg-black/50, закрытие по ESC и клику вне попапа
- [ ] Pre-Run Popup: текст из textarea → pre_run_instruction в session-context
- [ ] Pre-Run Popup: текст из textarea → первое сообщение в follow-up чат
- [ ] Кнопка Export видна всегда, обновляется при новой версии
- [ ] `server/followup/agent-identity.md` создан и заполнен
- [ ] SessionManager интегрирован с основным пайплайном
- [ ] SessionManager.context содержит pre_run_instruction
- [ ] Base skills зарегистрированы в SkillRegistry
- [ ] Agent-specific skills зарегистрированы с trigger-словами
- [ ] Эндпоинты: /api/followup/chat, /execute, /context, /plan/approve
- [ ] Логи follow-up [FU] и pre-run [PR] в CONSOLE
- [ ] Версионность: _v2, _v3... + бейдж LATEST в FILES
- [ ] Сброс при Reset: чат, версии, контекст
- [ ] i18n: все строки через t()
```

---

## 15. Обновление брифа (добавить к V3)

```
## Follow-Up Agent + Pre-Run Popup

### Какие типы output редактирует?
_Пример: .docx (информационные письма)_

### Agent-specific skills (помимо базовых)
_Пример:_
_- remove-brand-position: Triggers: "убери бренд", "remove brand"_
_- change-declaration: Triggers: "номер декларации", "declaration number"_

### Какие параметры пайплайна может менять follow-up?
_Пример: exclude_brands, declaration_filter, output_format_

### Pre-Run Popup — шаги агента (что показать пользователю)
_Пример:_
_1. Parse PDF declarations_
_2. Match items with XLSX data_
_3. Extract and enrich brands via LLM_
_4. Generate information letter (.docx)_

### Pre-Run Popup — использует ли пайплайн LLM?
_Да / Нет (влияет на способ парсинга pre-run инструкции)_

### Типичные pre-run инструкции
_Пример:_
_- "Пропусти бренд BIOTHERM"_
_- "Только товары группы 33"_
_- "Не обогащать бренды через LLM"_

### Типичные follow-up запросы
_Пример:_
_- "Убери все позиции бренда BIOTHERM"_
_- "Поменяй номер декларации на 12345"_
_- "Перегенерируй, но раздели по товарным группам"_
```

---

## 16. Безопасность и ограничения

- Follow-up агент **не может** создавать файлы вне директории output
- Follow-up агент **не может** удалять оригинальные input файлы
- Follow-up агент **не может** менять Knowledge Base файлы
- Pre-run инструкция передаётся только в контекст текущего пайплайна, не сохраняется между сессиями
- При rerun — используется тот же пайплайн с теми же ограничениями
- Максимальная длина чата в сессии: 50 сообщений (после — предложение начать заново)
- LLM вызовы ограничены rate limiting бэкенда
