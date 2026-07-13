# CLAUDE.md — Инструкция по перестройке TNVED Agent v3 (мульти-LLM)

## Контекст проекта
AI-агент для классификации товаров по 10-значным кодам ТН ВЭД ЕАЭС (Россия). Вход: xlsx с товарами → парсинг сайтов → LLM классификация → выходной xlsx с кодами и цветовой разметкой (зелёный=подтверждён, жёлтый=требует проверки).

Проект КЛОНИРОВАН из рабочей версии v2. Задача — перестроить архитектуру LLM-вызовов на мульти-модельную стратегию с 3 разными провайдерами.

## Что менять НЕ НАДО
- `phase1_fetch.py` — парсинг сайтов (Playwright)
- `phase2_categorize.py` — определение 3 групп, оставить на GPT-5.4-mini
- `phase5_assemble.py` — сборка xlsx
- `google_search.py` — Google Search обогащение
- `column_detector.py` — автоопределение колонок
- `app.py`, `main.py` — точки входа
- `static/` — веб-интерфейс

## АРХИТЕКТУРА v3: Три модели, три провайдера

### Старая схема (v2):
```
Phase 3: GPT-5.4-mini → код_A (промпт classify.txt)
Phase 4: GPT-5.4-mini → код_B (промпт verify.txt)
Если совпали → ЗЕЛЁНЫЙ, иначе → Арбитр (GPT-5.4-mini) → ЗЕЛЁНЫЙ/ЖЁЛТЫЙ
```
Проблема: одна модель дважды → коррелированные ошибки → ложнозелёные.

### Новая схема (v3):
```
Phase 3: GPT-5.4-mini (OpenAI) → код_A (промпт classify.txt)
Phase 4: Grok 4.1 Fast (xAI)   → код_B (промпт classify.txt — ТОТ ЖЕ)
Если код_A == код_B → ЗЕЛЁНЫЙ
Если код_A != код_B → Phase 4.5: Sonnet 4.6 (Anthropic) → код_C (промпт classify.txt — ТОТ ЖЕ)
  Если код_C == код_A → ЗЕЛЁНЫЙ (код_A)
  Если код_C == код_B → ЗЕЛЁНЫЙ (код_B)
  Если код_C != код_A и код_C != код_B → ЖЁЛТЫЙ
```

### КЛЮЧЕВЫЕ ПРИНЦИПЫ:

1. **ОДИН ПРОМПТ ДЛЯ ВСЕХ ТРЁХ МОДЕЛЕЙ** — `prompts/classify.txt`. Все три модели получают одинаковое задание, одинаковые правила, одинаковый формат ответа. Файл `prompts/verify.txt` БОЛЬШЕ НЕ ИСПОЛЬЗУЕТСЯ — удалить. Разница в кодах = разница в "мозгах" моделей, не в промптах.

2. **Арбитр (Sonnet) НЕ выбирает между двумя кодами.** Он самостоятельно классифицирует товар С НУЛЯ, а потом АЛГОРИТМ (Python, не LLM) проверяет совпадения.

3. **Правило confidence**: после всей обработки, перед Phase 5 — если хотя бы один LLM сказал confidence="low" → принудительно ЖЁЛТЫЙ, даже если коды совпали.

## ЕДИНЫЙ ФОРМАТ ОТВЕТА ОТ ВСЕХ ТРЁХ МОДЕЛЕЙ

```json
[{"idx": 0, "code": "6302310009", "name_ru": "Наволочка хлопок IKEA, белая", "material": "хлопок 100%", "gender": "унисекс", "confidence": "high", "missing_data": "", "reasoning": "Наволочка = постельное бельё 6302. Однотонная = не набивное (.3x). Хлопок >50% → .31."}]
```

## Файлы для изменения

### 1. config.py — добавить API ключи и модели

Добавить к существующим переменным:
```python
# xAI (Grok) API — OpenAI-совместимый формат
XAI_API_KEY = os.environ.get("XAI_API_KEY", "")
XAI_BASE_URL = "https://api.x.ai/v1"
XAI_MODEL = "grok-4-1-fast"

# Anthropic API — свой SDK
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = "claude-sonnet-4-6-20250514"

# OpenAI (уже есть) — Phase 2 + Phase 3
# OPENAI_API_KEY, OPENAI_MODEL = "gpt-5.4-mini"
```

### 2. llm_client.py — добавить клиенты для xAI и Anthropic

Текущий файл использует только OpenAI SDK. Добавить два новых клиента.

#### xAI (Grok) — OpenAI-совместимый:
```python
from openai import OpenAI as OpenAIClient

def get_xai_client():
    return OpenAIClient(
        api_key=config.XAI_API_KEY,
        base_url=config.XAI_BASE_URL,
    )
```

ОСОБЕННОСТИ xAI (отличия от GPT-5.4-mini):
- `role: "system"` (НЕ `"developer"` как у GPT-5.4-mini!)
- `max_tokens` (НЕ `max_completion_tokens`)
- `response_format: {"type": "json_object"}` — поддерживается
- НЕ поддерживает `reasoning_effort`
- `temperature: 0.1`
- MIN_INTERVAL: 1 секунда
- Retry логика — такая же как для OpenAI

#### Anthropic (Sonnet) — свой SDK:
```python
import anthropic

def get_anthropic_client():
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
```

ОСОБЕННОСТИ Anthropic (отличия от OpenAI):
- `pip install anthropic` — добавить в requirements.txt
- System prompt = ОТДЕЛЬНЫЙ параметр `system=`, НЕ message с role "system"
- Ответ: `response.content[0].text` (НЕ `response.choices[0].message.content`)
- НЕТ `response_format: json_object`. Вместо этого ПРОГРАММНО добавлять в конец промпта: `"\n\nКРИТИЧНО: верни ТОЛЬКО JSON массив. Без markdown, без ```json, без пояснений до или после JSON."` Эту строку добавлять В КОДЕ при вызове Anthropic, НЕ в файле classify.txt.
- Rate limiting: retry с exponential backoff

Пример вызова Anthropic:
```python
response = client.messages.create(
    model=config.ANTHROPIC_MODEL,
    max_tokens=4096,
    messages=[
        {"role": "user", "content": full_prompt + "\n\nКРИТИЧНО: верни ТОЛЬКО JSON массив. Без markdown, без ```json, без пояснений."}
    ],
)
text = response.content[0].text
```

### 3. phase4_verify.py — ПЕРЕПИСАТЬ на Grok

Сейчас вызывает GPT-5.4-mini с промптом verify.txt. Изменения:
- LLM вызов → через xAI API (Grok 4.1 Fast)
- Промпт → `classify.txt` (ТОТ ЖЕ что Phase 3, не verify.txt)
- Формат ответа → полный (name_ru, material, gender, reasoning — как Phase 3)
- Формат сообщений: `role: "system"`, `max_tokens`, без `reasoning_effort`
- Батчи по 20 товаров — оставить
- Пауза между запросами: 1 секунда

### 4. pipeline_runner.py — ГЛАВНЫЕ ИЗМЕНЕНИЯ

#### 4.1. Phase 4.5: Арбитр (Sonnet)

Новая функция `phase45_arbitrate()`:
- Вызывается ТОЛЬКО когда Phase 3 (GPT) и Phase 4 (Grok) дали РАЗНЫЕ коды
- Те же данные: site_data, item info, коды из базы ТН ВЭД
- Промпт: `classify.txt` (тот же!)
- Вызов: Anthropic Sonnet 4.6
- Sonnet НЕ видит коды от GPT и Grok — классифицирует с нуля
- Формат ответа — тот же JSON

#### 4.2. Логика сравнения (Python, НЕ LLM)

```python
def resolve_codes(item):
    code_a = item["classify_code"]   # от GPT-5.4-mini (Phase 3)
    code_b = item["verify_code"]     # от Grok 4.1 Fast (Phase 4)

    if code_a == code_b:
        item["final_code"] = code_a
        item["status"] = "VERIFIED"
        item["comment"] = f"Код {code_a} подтверждён. Совпадение GPT + Grok."
        return

    # Коды разные → Sonnet уже вызван
    code_c = item["arbiter_code"]    # от Sonnet 4.6 (Phase 4.5)

    if code_c == code_a:
        item["final_code"] = code_a
        item["status"] = "VERIFIED"
        item["comment"] = f"Код {code_a} подтверждён. Совпадение GPT + Sonnet (Grok: {code_b})."
    elif code_c == code_b:
        item["final_code"] = code_b
        item["status"] = "VERIFIED"
        item["comment"] = f"Код {code_b} подтверждён. Совпадение Grok + Sonnet (GPT: {code_a})."
    else:
        item["final_code"] = code_a  # GPT как дефолт
        item["status"] = "CONFLICT"
        item["comment"] = f"Требует проверки. Нет совпадений: GPT={code_a}, Grok={code_b}, Sonnet={code_c}."
```

#### 4.3. УДАЛИТЬ старого арбитра

Старый арбитр (LLM сравнивает два кода и выбирает лучший) — полностью УДАЛИТЬ. Сравнение делает Python.

#### 4.4. Финальное правило confidence

ПОСЛЕ resolve_codes, ПЕРЕД phase5:
```python
for item in items:
    confidences = [item.get("classify_confidence"), item.get("verify_confidence")]
    if item.get("arbiter_confidence"):
        confidences.append(item["arbiter_confidence"])
    if any(c == "low" for c in confidences):
        item["status"] = "CONFLICT"
        item["comment"] += " [LOW CONFIDENCE override]"
```

#### 4.5. Порядок пайплайна

```
Phase 1: Playwright fetch (без изменений)
Google Search для битых ссылок (без изменений)
Phase 2: GPT-5.4-mini категоризация (без изменений)
[ПАУЗА 5 сек]
Phase 3: GPT-5.4-mini классификация (classify.txt)
[ПАУЗА 5 сек]
Phase 4: Grok 4.1 Fast классификация (classify.txt)
Google Search для low confidence (без изменений)
[ПАУЗА 3 сек]
Phase 4.5: Sonnet 4.6 арбитраж (ТОЛЬКО расхождения, classify.txt)
Resolve codes (Python)
Confidence override (low → жёлтый)
Phase 5: Сборка xlsx (без изменений)
```

### 5. prompts/
- `prompts/classify.txt` — ЗАМЕНИТЬ на новую версию (уже готова в проекте)
- `prompts/verify.txt` — УДАЛИТЬ

### 6. data/tnved_active.json — ЗАМЕНИТЬ
Скопировать `tnved_active_ru.json` как `data/tnved_active.json`:
- 13,279 кодов, 96 групп, дата 24.02.2026, описания на русском
- Формат тот же что был, config.py менять не надо

### 7. requirements.txt
Добавить: `anthropic>=0.43.0`

### 8. phase2_categorize.py
Проверить что промпт не ссылается на EU/TARIC/CN. Если да — заменить на "ТН ВЭД ЕАЭС".

## ENV переменные

```bash
export OPENAI_API_KEY="sk-proj-..."      # GPT-5.4-mini (Phase 2 + Phase 3)
export XAI_API_KEY="xai-..."             # Grok 4.1 Fast (Phase 4)
export ANTHROPIC_API_KEY="sk-ant-..."    # Sonnet 4.6 (Phase 4.5)
```

## Чеклист

1. [ ] `data/tnved_active.json` → российская база (13,279 кодов)
2. [ ] `prompts/classify.txt` → новая версия
3. [ ] `prompts/verify.txt` → удалён
4. [ ] `requirements.txt` → добавлен `anthropic>=0.43.0`
5. [ ] `config.py` → XAI_API_KEY, XAI_BASE_URL, XAI_MODEL, ANTHROPIC_API_KEY, ANTHROPIC_MODEL
6. [ ] `llm_client.py` → функции для xAI и Anthropic
7. [ ] `phase4_verify.py` → Grok, промпт classify.txt, полный формат ответа
8. [ ] `pipeline_runner.py` → Phase 4.5 (Sonnet), resolve_codes(), удалён старый арбитр
9. [ ] `pipeline_runner.py` → confidence override: low → жёлтый
10. [ ] `phase2_categorize.py` → нет EU/TARIC ссылок
11. [ ] Три ENV ключа прописаны
12. [ ] Тест на 20 товарах — без ошибок