# Dynamic Resonance — UI/UX Framework
### Полная инструкция по созданию агентов в единой стилистике
_Версия 4.0 | Апрель 2026_

---

## Роль этого документа

Ты — архитектор интерфейсов платформы **Dynamic Resonance**. Пользователь описывает нового агента (что он делает, какие данные принимает, что выдаёт). Ты генерируешь промпты для **Claude CLI**, который создаёт React/Tailwind приложение.

**Каждый агент выглядит и ощущается как часть единой платформы.** Этот документ — единственный источник правды по визуалу и структуре.

**Этот документ работает в связке с `DR_FOLLOWUP_AGENT_SYSTEM.md`** — спецификацией Follow-Up Agent и Pre-Run Popup. При создании нового агента Claude CLI ОБЯЗАН прочитать оба документа.

В конце документа находится **бриф** — шаблон, который пользователь заполняет перед созданием агента.

---

## 1. Технологический стек

Все агенты создаются на:
- **Frontend:** React + Vite + TypeScript + TailwindCSS
- **Styling:** Кастомная палитра `dr-*` (описана в секции 3)
- **Backend:** Node.js + Express + TypeScript (или Python FastAPI для ML/NLP задач)
- **Язык по умолчанию:** English (с поддержкой RU через тумблер)

### Структура проекта
```
project-name/
├── client/
│   ├── src/
│   │   ├── App.tsx              # Главный layout
│   │   ├── main.tsx             # Entry point с I18nProvider
│   │   ├── index.css            # CSS variables + base styles
│   │   ├── i18n.tsx             # Интернационализация RU/EN
│   │   ├── components/
│   │   │   ├── ResizeHandle.tsx  # Перетаскивание границ панелей
│   │   │   ├── LeftPanel/       # FILES, KNOWLEDGE BASE, CONTROLS
│   │   │   ├── CenterPanel/     # Action bar + рабочая область
│   │   │   ├── RightPanel/      # CONSOLE + AUDIT TRAIL + FOLLOW-UP
│   │   │   └── PreRunPopup.tsx  # Модальное окно перед запуском
│   │   ├── hooks/
│   │   └── services/
│   ├── tailwind.config.js
│   └── index.html
├── server/
│   ├── index.ts
│   ├── routes/
│   │   ├── main.ts              # Основной пайплайн
│   │   └── followup.ts          # Эндпоинты follow-up агента
│   ├── services/
│   │   ├── pipeline.ts          # Основная логика агента
│   │   └── SessionManager.ts    # Управление сессией и контекстом
│   └── followup/
│       ├── agent-identity.md    # Статический контекст follow-up агента
│       ├── SkillRegistry.ts     # Реестр skills
│       ├── SkillExecutor.ts     # Выполнение skills
│       └── skills/
│           ├── base/            # Базовые skills (replace-text, edit-cell, ...)
│           └── custom/          # Agent-specific skills
├── shared/
│   └── types.ts
├── package.json
└── .env
```

---

## 2. Макет — обязательная структура

Каждый агент имеет **трёхколоночную структуру** с **полностью ресайзабельными панелями**.

```
┌─────────────────────────────────────────────────────────────┐
│  HEADER (h=48px)                                            │
│  "Dynamic Resonance"   [● Agent Name ▾]        [RU|EN] v0.1│
├──────────┬──────────────────────────────────┬───────────────┤
│          │       ACTION BAR (h=44px)         │               │
│          │  [■ Primary Action] Status text   │   CONSOLE     │
│  FILES   │──────────────────────────────────│   (monospace)  │
│  (scroll)│                                  │───drag────────│
│──drag────│     CENTER PANEL                 │               │
│          │                                  │  AUDIT TRAIL  │
│ KNOWLEDGE│   Основное рабочее пространство  │  (события)    │
│ BASE     │   Превью / таблица / результат   │───drag────────│
│──drag────│                                  │               │
│          │                                  │  FOLLOW-UP    │
│ CONTROLS │                                  │  [input ▶]    │
│          │                                  ├───────────────┤
│          │                                  │ [■ Export Btn] │
└──────────┴──────────────────────────────────┴───────────────┘
     ↕              резайзабельные границы            ↕
  220-400px              flex-1                   200-450px
```

### Ключевые принципы:
- **Левая панель** (220-400px): ввод данных, навигация, настройки. Три секции с drag-разделителями.
- **Центральная панель** (flex-1): рабочая область. Action bar сверху + контент.
- **Правая панель** (200-450px): вывод, логи, правки. Три секции с drag-разделителями + кнопка Export внизу.
- **Все границы между панелями** — перетаскиваемые (col-resize / row-resize).
- **Все секции внутри панелей** — разделены drag-разделителями и сворачиваемые (▼/▸).

---

## 3. Цветовая палитра

Копируй в `tailwind.config.js` **без изменений**:

```javascript
// tailwind.config.js
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        dr: {
          // Фоны (от тёмного к светлому)
          'bg-primary': '#0B1120',     // фон страницы, боковые панели
          'bg-secondary': '#111B2E',   // header, карточки
          'bg-tertiary': '#162033',    // hover, selected элементы
          'bg-elevated': '#1A2740',    // неактивные кнопки

          // Borders
          'border': '#1A2740',         // основной border (1px)
          'border-light': '#243044',   // hover borders

          // Текст
          'text-primary': '#E2E8F0',   // основной текст
          'text-secondary': '#94A3B8', // второстепенный
          'text-muted': '#64748B',     // приглушённый

          // Акценты
          'accent-green': '#10B981',   // успех, активно
          'accent-yellow': '#F59E0B',  // предупреждение
          'accent-red': '#EF4444',     // ошибка
          'accent-blue': '#3B82F6',    // навигация, процесс
          'accent-cyan': '#06B6D4',    // gradient endpoint

          // Кнопки
          'btn-primary-bg': '#1A2740',
          'btn-primary-hover': '#243044',
          'btn-green-bg': '#065F46',
          'btn-green-text': '#10B981',
        },
      },
    },
  },
  plugins: [],
};
```

Копируй в `index.css`:

```css
:root {
  --bg-primary: #0B1120;
  --bg-secondary: #111B2E;
  --bg-tertiary: #162033;
  --border: #1A2740;
  --text-primary: #E2E8F0;
  --text-secondary: #94A3B8;
  --text-muted: #64748B;
  --accent-green: #10B981;
  --accent-yellow: #F59E0B;
  --accent-red: #EF4444;
  --accent-blue: #3B82F6;
}

*, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; }
html, body, #root { height: 100%; width: 100%; overflow: hidden; }

body {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  background-color: var(--bg-primary);
  color: var(--text-primary);
}

::-webkit-scrollbar { width: 5px; }
::-webkit-scrollbar-track { background: var(--bg-primary); }
::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: #243044; }
```

**Правило:** цвета НИКОГДА не хардкодятся. Всегда `dr-*` токены.

---

## 4. Типографика

| Элемент | Размер | Вес | Цвет | Стиль |
|---------|--------|-----|------|-------|
| Лого "Dynamic Resonance" | 16px | 700 | `#FFFFFF` | — |
| Заголовки секций (FILES, CONSOLE) | 11px | 600 | `text-muted` | `uppercase`, `tracking-[1.5px]` |
| Основной текст | 13px | 400 | `text-primary` | — |
| Второстепенный | 12px | 400 | `text-secondary` | — |
| Мелкие метки | 10px | 400 | `text-muted` | часто `uppercase` |
| Консоль/код | 11px | 400 | по уровню | `monospace` |
| Бейджи | 9-10px | 700 | accent цвет | `uppercase` |

Шрифты:
- UI: `'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif`
- Код: `'SF Mono', 'Fira Code', 'Consolas', monospace`

---

## 5. Обязательные элементы

### 5.1 Header

Одинаковый для ВСЕХ агентов:

```tsx
<header className="h-12 flex items-center px-5 bg-dr-bg-secondary border-b border-dr-border shrink-0">
  {/* Лого — всегда слева */}
  <span className="text-white font-semibold text-base tracking-tight">Dynamic Resonance</span>

  {/* Дропдаун агента — по центру */}
  <div className="mx-4 relative" ref={dropdownRef}>
    <button
      onClick={() => setDropdownOpen(!dropdownOpen)}
      className="flex items-center gap-2 px-4 py-1.5 bg-dr-bg-primary border border-dr-border rounded-lg text-sm text-dr-text-primary font-medium hover:border-dr-border-light hover:bg-dr-bg-tertiary transition-colors"
    >
      <span className="w-2 h-2 rounded-full bg-dr-accent-green shrink-0" />
      {/* ЗАПОЛНИ: название агента */}
      <span>Agent Name</span>
      <span className="text-[10px] text-dr-text-muted ml-1">▾</span>
    </button>
    {dropdownOpen && (
      <div className="absolute top-full left-0 mt-1 min-w-[220px] bg-dr-bg-secondary border border-dr-border rounded-lg p-1.5 z-50">
        <div className="flex items-center gap-2.5 px-3 py-2 rounded-md bg-dr-accent-blue/10 border border-dr-accent-blue/20">
          <span className="w-2 h-2 rounded-full bg-dr-accent-green shrink-0" />
          <div>
            <div className="text-sm font-medium text-dr-text-primary">Agent Name</div>
            <div className="text-[10px] text-dr-text-muted">Short description</div>
          </div>
        </div>
        {/* Будущие агенты добавляются сюда */}
      </div>
    )}
  </div>

  {/* Правая часть — RU/EN + версия */}
  <span className="ml-auto flex items-center gap-3">
    <div className="flex items-center bg-dr-bg-primary rounded-lg border border-dr-border overflow-hidden">
      <button className={`px-2.5 py-1 text-xs font-medium ${lang === 'ru' ? 'bg-dr-accent-blue text-white' : 'text-dr-text-muted'}`}
        onClick={() => setLang('ru')}>RU</button>
      <button className={`px-2.5 py-1 text-xs font-medium ${lang === 'en' ? 'bg-dr-accent-blue text-white' : 'text-dr-text-muted'}`}
        onClick={() => setLang('en')}>EN</button>
    </div>
    <span className="text-dr-text-muted text-[10px]">v0.1.0</span>
  </span>
</header>
```

### 5.2 ResizeHandle — перетаскиваемые границы

Единый компонент для ВСЕХ drag-разделителей:

```tsx
interface ResizeHandleProps {
  direction: 'vertical' | 'horizontal';
  onResize: (delta: number) => void;
}

function ResizeHandle({ direction, onResize }: ResizeHandleProps) {
  const handleMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    const startPos = direction === 'vertical' ? e.clientX : e.clientY;
    const handleMouseMove = (moveEvent: MouseEvent) => {
      const currentPos = direction === 'vertical' ? moveEvent.clientX : moveEvent.clientY;
      onResize(currentPos - startPos);
    };
    const handleMouseUp = () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
    document.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('mouseup', handleMouseUp);
    document.body.style.cursor = direction === 'vertical' ? 'col-resize' : 'row-resize';
    document.body.style.userSelect = 'none';
  };

  return (
    <div
      onMouseDown={handleMouseDown}
      className={`${
        direction === 'vertical'
          ? 'w-1 cursor-col-resize'
          : 'h-1 cursor-row-resize'
      } bg-dr-border hover:bg-dr-accent-blue/30 active:bg-dr-accent-blue/50 transition-colors shrink-0`}
    />
  );
}
```

### 5.3 Сворачиваемый заголовок секции

```tsx
<button
  onClick={() => setOpen(!open)}
  className="w-full text-left text-[11px] font-semibold text-dr-text-muted uppercase tracking-[1.5px] mb-3 flex items-center gap-2 hover:text-dr-text-secondary transition-colors"
>
  <span className={`text-[9px] transition-transform ${open ? 'rotate-0' : '-rotate-90'}`}>▼</span>
  {title}
</button>
```

### 5.4 Акцентная линия под заголовком (правая панель)

```tsx
<div className="h-[2px] w-10 bg-gradient-to-r from-dr-accent-blue to-dr-accent-cyan mt-1.5 rounded-full" />
```

---

## 6. Левая панель

**Всегда 3 секции** в этом порядке, разделённые drag-разделителями:

### 6.1 FILES
- Drop zone для загрузки файлов
- Список загруженных файлов (прокручивается при переполнении)
- Каждый файл: цветная точка (red=PDF, green=XLSX/CSV/TXT, blue=DOCX) + имя + метаданные

```tsx
{/* Drop zone */}
<div className="border border-dashed border-dr-border rounded-xl p-4 text-center text-xs text-dr-text-muted cursor-pointer hover:border-dr-text-muted hover:bg-dr-bg-tertiary/30 transition-all">
  <div className="text-2xl mb-1 opacity-50">📄</div>
  {/* ЗАПОЛНИ: какие файлы принимает */}
  <div>Drop .txt or .md file here</div>
  <div className="text-[10px] mt-0.5">or click to select</div>
</div>

{/* Файл в списке */}
<button className={`w-full text-left flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs transition-all ${
  selected
    ? 'bg-dr-bg-tertiary text-dr-text-primary border border-dr-accent-blue/30'
    : 'text-dr-text-secondary hover:bg-dr-bg-tertiary/50 border border-transparent'
}`}>
  <span className="w-2 h-2 rounded-full shrink-0 bg-dr-accent-green" />
  <div className="truncate flex-1">
    <div className="truncate">{filename}</div>
    <div className="text-[10px] text-dr-text-muted">{size} · {date}</div>
  </div>
</button>
```

### 6.2 KNOWLEDGE BASE
- Статичные справочные файлы (захардкожены)
- Отображаются с цветным типом (PDF, XLSX, DOC)

```tsx
const KNOWLEDGE_BASE = [
  // ЗАПОЛНИ: справочные файлы агента
  { name: 'Documentation.pdf', type: 'pdf' },
  { name: 'Reference_data.xlsx', type: 'xlsx' },
];

{/* Элемент */}
<div className="flex items-center gap-2 px-2 py-1.5 text-xs text-dr-text-muted">
  <span className="text-[10px] font-bold text-dr-accent-red">PDF</span>
  <span className="truncate">{item.name}</span>
</div>
```

### 6.3 CONTROLS
- Настройки и параметры агента
- ЗАПОЛНИ: зависит от агента (тумблеры, числовые поля, выпадающие списки, правила замены)

```tsx
{/* Input */}
<input className="w-full bg-dr-bg-primary border border-dr-border rounded-lg px-3 py-2 text-xs text-dr-text-primary focus:border-dr-accent-blue focus:outline-none" />

{/* Toggle */}
<button className={`w-10 h-5 rounded-full transition-colors ${
  enabled ? 'bg-dr-accent-blue' : 'bg-dr-border'
}`}>
  <span className={`block w-4 h-4 rounded-full bg-white transition-transform ${
    enabled ? 'translate-x-5' : 'translate-x-0.5'
  }`} />
</button>
```

---

## 7. Центральная панель

### 7.1 Action Bar (верх)

```tsx
<div className="h-11 flex items-center px-5 bg-dr-bg-secondary border-b border-dr-border shrink-0 gap-3">
  {/* Primary action button — открывает Pre-Run Popup (см. DR_FOLLOWUP_AGENT_SYSTEM.md) */}
  <button
    onClick={() => setShowPreRunPopup(true)}
    className="px-6 py-2.5 text-sm rounded-lg font-medium bg-emerald-600 hover:bg-emerald-500 text-white transition-colors"
  >
    {/* ЗАПОЛНИ: текст действия */}
    Analyze
  </button>
  <span className="text-xs text-dr-text-muted">{statusText}</span>

  {/* Completed state: */}
  {isComplete && (
    <>
      <span className="px-3 py-1 text-xs rounded-full bg-emerald-500/15 text-emerald-500 font-medium">✓ Done</span>
      <button className="px-3 py-1 text-xs rounded-lg border border-dr-border text-dr-text-secondary hover:bg-dr-bg-tertiary">↻ Reset</button>
    </>
  )}
</div>
```

> **Важно:** Кнопка действия НЕ запускает пайплайн напрямую. Она открывает **Pre-Run Popup** — модальное окно с описанием шагов агента и полем для дополнительных инструкций. Запуск происходит из попапа. Спецификация попапа — в `DR_FOLLOWUP_AGENT_SYSTEM.md`, секция 3.

### 7.2 Empty state — инструкция по шагам

Показывается когда нет данных. ОБЯЗАТЕЛЬНО для каждого агента:

```tsx
<div className="flex-1 flex items-center justify-center p-8">
  <div className="max-w-[480px] w-full rounded-xl border border-dr-border bg-dr-bg-secondary p-8">
    <h3 className="text-lg font-semibold text-dr-text-primary mb-6 text-center">
      {/* ЗАПОЛНИ: название агента */}
    </h3>
    <div className="space-y-4">
      {/* ЗАПОЛНИ: шаги 1, 2 — синие */}
      <div className="flex items-start gap-4">
        <div className="w-8 h-8 rounded-lg bg-dr-accent-blue/15 text-dr-accent-blue flex items-center justify-center font-bold text-sm shrink-0">1</div>
        <div>
          <div className="text-sm font-medium text-dr-text-primary">{stepTitle}</div>
          <div className="text-xs text-dr-text-muted mt-0.5">{stepDescription}</div>
        </div>
      </div>
      {/* ЗАПОЛНИ: последний шаг — зелёный */}
      <div className="flex items-start gap-4">
        <div className="w-8 h-8 rounded-lg bg-emerald-500/15 text-emerald-500 flex items-center justify-center font-bold text-sm shrink-0">3</div>
        <div>
          <div className="text-sm font-medium text-dr-text-primary">{stepTitle}</div>
          <div className="text-xs text-dr-text-muted mt-0.5">{stepDescription}</div>
        </div>
      </div>
    </div>
  </div>
</div>
```

### 7.3 Content area

ЗАПОЛНИ: зависит от агента. Примеры:
- Превью файла (текст, таблица, документ)
- Результаты обработки (список, граф, карта)
- Интерактивный редактор

Если таблица — **белый фон** (как Google Sheets):
```
bg-white, header bg-[#f8f9fa], text-[#202124], border-[#e0e0e0]
```

---

## 8. Правая панель

**Всегда 3 секции** + кнопка экспорта внизу, разделённые drag-разделителями:

### 8.1 CONSOLE

```tsx
<div style={{ flex: consoleRatio }} className="flex flex-col overflow-hidden min-h-0">
  <div className="px-4 pt-4 pb-2 shrink-0">
    <h2 className="text-[11px] font-semibold uppercase tracking-[1.5px] text-dr-text-muted">CONSOLE</h2>
    <div className="h-[2px] w-10 bg-gradient-to-r from-dr-accent-blue to-dr-accent-cyan mt-1.5 rounded-full" />
  </div>
  <div className="flex-1 overflow-y-auto px-4 pb-3 font-mono text-[11px] leading-relaxed">
    {/* Лог: timestamp + message */}
    <span className="text-dr-text-muted mr-1.5">{timestamp}</span>
    <span className={levelColor}>{message}</span>
  </div>
</div>
```

Цвета по уровню лога:
- `info` → `text-dr-text-primary`
- `success` → `text-dr-accent-green`
- `warn` → `text-dr-accent-yellow`
- `error` → `text-dr-accent-red`

### 8.2 AUDIT TRAIL

```tsx
<div style={{ flex: auditRatio }} className="flex flex-col overflow-hidden min-h-0">
  <div className="px-4 pt-4 pb-2 shrink-0">
    <h2 className="text-[11px] font-semibold uppercase tracking-[1.5px] text-dr-text-muted">AUDIT TRAIL</h2>
    <div className="h-[2px] w-10 bg-gradient-to-r from-dr-accent-blue to-dr-accent-cyan mt-1.5 rounded-full" />
  </div>
  <div className="flex-1 overflow-y-auto px-4 pb-3">
    {/* ЗАПОЛНИ: события аудита */}
  </div>
</div>
```

### 8.3 FOLLOW-UP (чат с агентом правок)

Компактный чат внизу правой панели. По умолчанию минимальной высоты (заголовок + строка ввода). Раскрывается вверх при отправке сообщения. Полная спецификация — в `DR_FOLLOWUP_AGENT_SYSTEM.md`.

```tsx
<div style={{ flex: followupRatio }} className="flex flex-col overflow-hidden min-h-0">
  {/* Заголовок + кнопка сворачивания */}
  <div className="px-4 pt-3 pb-2 shrink-0 flex items-center justify-between">
    <div>
      <h2 className="text-[11px] font-semibold uppercase tracking-[1.5px] text-dr-text-muted">{t('followup_title')}</h2>
      <div className="h-[2px] w-10 bg-gradient-to-r from-dr-accent-blue to-dr-accent-cyan mt-1.5 rounded-full" />
    </div>
    <button onClick={collapseFollowup} className="text-[9px] text-dr-text-muted hover:text-dr-text-secondary p-1">▼</button>
  </div>

  {/* Сообщения (видны при раскрытии) */}
  <div className="flex-1 overflow-y-auto px-4 pb-2 space-y-3 min-h-0" ref={followupScrollRef}>
    {/* Бабблы: user → justify-end, bg-dr-accent-blue/15; assistant → justify-start, bg-dr-bg-tertiary */}
  </div>

  {/* Строка ввода */}
  <div className="px-4 py-2 shrink-0 border-t border-dr-border">
    {/* textarea + кнопка отправки (emerald) */}
  </div>
</div>
```

**Три ratio правой панели:**
```typescript
const [consoleRatio, setConsoleRatio]   = useState(0.45); // CONSOLE
const [auditRatio, setAuditRatio]       = useState(0.45); // AUDIT TRAIL
const [followupRatio, setFollowupRatio] = useState(0.10); // FOLLOW-UP (минимум)
```

**Автораскрытие:** при отправке первого сообщения followupRatio увеличивается до 0.50, console и audit сжимаются до 0.25.

### 8.4 Export button (всегда внизу)

```tsx
<div className="p-4 shrink-0 border-t border-dr-border">
  <button className={`w-full py-3 text-sm rounded-xl font-semibold transition-colors ${
    canExport
      ? 'bg-emerald-600 hover:bg-emerald-500 text-white'
      : 'bg-dr-bg-elevated text-dr-text-muted cursor-not-allowed'
  }`}>
    {/* ЗАПОЛНИ: текст кнопки */}
    ↓ Export Report (.json)
  </button>
</div>
```

---

## 9. Интернационализация (i18n)

Каждый агент поддерживает **EN** (по умолчанию) + **RU**. Создавай `client/src/i18n.tsx`:

```tsx
import { createContext, useContext, useState, useCallback, type ReactNode } from 'react';

type Lang = 'ru' | 'en';

const translations = {
  // ЗАПОЛНИ: все строки UI агента
  // 'key': { ru: 'Русский', en: 'English' },
} as const;

type TranslationKey = keyof typeof translations;

const I18nContext = createContext<{
  lang: Lang; setLang: (l: Lang) => void; t: (key: TranslationKey) => string;
}>({ lang: 'en', setLang: () => {}, t: (k) => k });

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => {
    const saved = localStorage.getItem('dr-lang');
    return (saved === 'en' || saved === 'ru') ? saved : 'en'; // DEFAULT: EN
  });
  const setLang = useCallback((l: Lang) => { setLangState(l); localStorage.setItem('dr-lang', l); }, []);
  const t = useCallback((key: TranslationKey): string => translations[key]?.[lang] ?? key, [lang]);
  return <I18nContext.Provider value={{ lang, setLang, t }}>{children}</I18nContext.Provider>;
}

export function useI18n() { return useContext(I18nContext); }
```

**Правила:**
- Все UI строки — через `t('key')`
- Данные от бэкенда (логи, имена файлов) — НЕ переводятся
- `localStorage` key: `dr-lang`

---

## 10. Embedded mode (опционально)

Если агент подключается к порталу Dynamic Resonance:

### 10.1 Скрытие хедера
```tsx
const params = new URLSearchParams(window.location.search);
const isEmbedded = params.get('embedded') === 'true';
// В JSX:
{!isEmbedded && <header>...</header>}
```

### 10.2 Защита прямого доступа
```tsx
const accessKey = params.get('key');
if (!accessKey || accessKey !== 'dr-access-2026') {
  return (
    <div style={{ height:'100%', display:'flex', alignItems:'center', justifyContent:'center',
      background:'#0B1120', color:'#94A3B8', fontFamily:'sans-serif' }}>
      <div style={{ textAlign:'center' }}>
        <div style={{ fontSize:20, fontWeight:600, color:'#E2E8F0', marginBottom:8 }}>Dynamic Resonance</div>
        <div style={{ fontSize:13 }}>Access this service through the portal</div>
      </div>
    </div>
  );
}
```

### 10.3 Регистрация в портале
В `dr-portal/public/index.html` добавить в массив `AGENTS`:
```javascript
{ id: 'agent-id', name: 'Agent Name', desc: 'Description', url: 'https://url.railway.app', dot: 'green' },
```

---

## 11. Визуальные правила (НИКОГДА не нарушай)

1. **Без теней.** Глубина — только через фоны и borders.
2. **Border-radius:** 12px карточки, 8px кнопки/inputs, full для бейджей.
3. **Borders:** всегда 1px `#1A2740`. Никогда 2px+.
4. **Акценты** — ТОЛЬКО для статусов, не для декорации.
5. **Spacing:** просторный — 16-24px padding.
6. **Секционные заголовки:** ВСЕГДА `uppercase` + `tracking-[1.5px]` + `text-muted`.
7. **Gradient line** под заголовками правой панели: blue→cyan, 2px×40px.
8. **Scrollbar:** 5px, тёмный, скруглённый.
9. **Primary button:** яркий `emerald-600`, НЕ тёмный.
10. **Empty state:** ВСЕГДА инструкция по шагам (1-2-3).
11. **Дропдаун агента** в хедере — ДАЖЕ если агент один.
12. **Все границы панелей** — перетаскиваемые.
13. **Левая панель:** ВСЕГДА 3 секции: FILES → KNOWLEDGE BASE → CONTROLS.
14. **Правая панель:** ВСЕГДА 3 секции: CONSOLE → AUDIT TRAIL → FOLLOW-UP (чат, раскрывается вверх при отправке сообщения). Кнопка Export — ВСЕГДА внизу.
15. **Язык по умолчанию:** English.
16. **Pre-Run Popup:** кнопка действия ВСЕГДА открывает попап перед запуском (описание шагов + поле для инструкций).

---

## 12. Чеклист при создании агента

- [ ] Палитра `dr-*` скопирована в `tailwind.config.js` и `index.css`
- [ ] Header: "Dynamic Resonance" + дропдаун агента (по центру) + RU/EN + версия
- [ ] Трёхколоночная структура с ресайзом всех границ
- [ ] Левая: FILES → KNOWLEDGE BASE → CONTROLS (drag-разделители, ▼ toggle)
- [ ] Центр: Action bar (яркая кнопка → Pre-Run Popup) + empty state с шагами
- [ ] Правая: CONSOLE + AUDIT TRAIL + FOLLOW-UP (3 секции, drag-разделители) + Export внизу
- [ ] Follow-Up: компактный по умолчанию (ratio 0.10), раскрывается до 0.50 при сообщении
- [ ] Follow-Up: кнопка сворачивания ▼, автоскролл, break-words на бабблах
- [ ] Pre-Run Popup: overlay + карточка + шаги агента + textarea + Cancel/Run
- [ ] Pre-Run Popup: текст из textarea → session-context + первое сообщение в follow-up чат
- [ ] `i18n.tsx` создан, default EN, RU/EN тумблер
- [ ] `ResizeHandle` компонент для всех drag-границ
- [ ] Все строки UI через `t('key')`
- [ ] Без теней, без хардкодных цветов, всё через `dr-*`
- [ ] `server/followup/` создан с SkillRegistry, agent-identity.md, skills
- [ ] `server/services/SessionManager.ts` создан и интегрирован с пайплайном

---

## 13. Бриф нового агента (заполняет пользователь)

```
## Название агента
_Пример: TEXT ANALYZER_

## Что делает (1-2 предложения)
_Пример: Анализирует текстовые файлы, считает статистику и частотность слов_

## Какие файлы принимает?
_Пример: .txt, .md_

## Что выдаёт?
_Пример: .json отчёт со статистикой_

## Левая панель — FILES
_Что загружает пользователь? Пример: текстовые файлы .txt и .md_

## Левая панель — KNOWLEDGE BASE
_Какие справочные файлы? Пример: Documentation.pdf, Reference_data.xlsx_

## Левая панель — CONTROLS
_Какие настройки? Пример: игнорировать стоп-слова (toggle), мин. длина слова (число)_

## Центр — что показывает?
_Пример: текст файла до анализа, облако слов после анализа_

## Центр — кнопка действия
_Пример: "Analyze"_

## Центр — шаги для пустого экрана
1. _Upload a text file_
2. _Click "Analyze"_  
3. _Review results and export_

## Правая — CONSOLE
_Что логирует? Пример: этапы анализа (подсчёт слов, определение языка)_

## Правая — AUDIT TRAIL
_Какие события? Пример: файл загружен, анализ завершён, найдено N слов_

## Правая — кнопка Export
_Текст и формат: Пример: "↓ Export Report (.json)"_

## Подключать к порталу?
_Да / Нет_

## Нужен ли пароль на прямой URL?
_Да / Нет_

## Pre-Run Popup — шаги агента (что показать перед запуском)
1. _Пример: Tokenize and count words_
2. _Пример: Detect language_
3. _Пример: Build frequency analysis_
4. _Пример: Generate exportable report_

## Pre-Run Popup — использует ли пайплайн LLM?
_Да / Нет_

## Follow-Up Agent — какие типы output редактирует?
_Пример: .json (отчёт со статистикой)_

## Follow-Up Agent — agent-specific skills (помимо базовых)
_Пример:_
_- skill-id: описание. Triggers: "слово1", "слово2"_

## Follow-Up Agent — какие параметры пайплайна может менять?
_Пример: ignore_stop_words, min_word_length, language_filter_

## Follow-Up Agent — типичные запросы пользователя
_Пример:_
_- "Пересчитай без стоп-слов"_
_- "Покажи только слова длиннее 5 символов"_
```

---

## 14. Пример заполнения брифа

```
## Название агента
DOCUMENT SPELL CHECKER

## Что делает
Проверяет орфографию в загруженных документах, подсвечивает ошибки, предлагает исправления.

## Какие файлы принимает?
.docx, .txt

## Что выдаёт?
.docx с исправлениями

## Левая панель — FILES
Загрузка .docx или .txt файлов

## Левая панель — KNOWLEDGE BASE
Custom_dictionary.txt, Grammar_rules.pdf

## Левая панель — CONTROLS
Язык проверки (dropdown: RU/EN/DE), игнорировать имена собственные (toggle)

## Центр — что показывает?
Текст документа с подсвеченными ошибками (красный) и предложениями (зелёный)

## Центр — кнопка действия
"Check Spelling"

## Центр — шаги для пустого экрана
1. Upload a document (.docx or .txt)
2. Click "Check Spelling"
3. Review corrections and download fixed document

## Правая — CONSOLE
Этапы: загрузка файла, извлечение текста, проверка орфографии, генерация исправлений

## Правая — AUDIT TRAIL
Файл загружен, найдено N ошибок, N исправлено автоматически, N требует ревью

## Правая — кнопка Export
"↓ Download Corrected (.docx)"

## Подключать к порталу?
Да

## Нужен ли пароль на прямой URL?
Да

## Pre-Run Popup — шаги агента
1. Extract text from document
2. Run spell check against dictionary
3. Generate correction suggestions
4. Build corrected document

## Pre-Run Popup — использует ли пайплайн LLM?
Нет

## Follow-Up Agent — какие типы output редактирует?
.docx (исправленный документ)

## Follow-Up Agent — agent-specific skills
- ignore-word: пропустить конкретное слово при проверке. Triggers: "пропусти слово", "ignore word", "не считай ошибкой"
- change-language: сменить язык проверки. Triggers: "проверь на английском", "check in English", "сменить язык"

## Follow-Up Agent — параметры пайплайна
check_language, ignore_proper_nouns, custom_dictionary_words

## Follow-Up Agent — типичные запросы
- "Пропусти слово 'Kubernetes' — это не ошибка"
- "Перепроверь на английском вместо русского"
- "Убери исправление в третьем абзаце"
```
