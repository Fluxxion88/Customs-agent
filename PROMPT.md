# Как использовать

## Шаг 1: Распакуй и зайди в папку
```bash
unzip tnved-agent.zip
cd tnved-agent
```

## Шаг 2: Запусти Claude Code
```bash
claude
```

## Шаг 3: Вставь этот промпт

---

Прочитай файл CLAUDE.md целиком — это полная техническая спецификация проекта. Также изучи:
- specs/column_mapping.json — маппинг 44 входных столбцов в 38 выходных
- examples/classification_examples.json — 9 реальных примеров классификации
- prompts/classify.txt и prompts/verify.txt — шаблоны промптов для Gemini
- examples/test_ethalon.xlsx — эталонный выходной файл (открой и посмотри структуру)
- data/tnved_active.json — прочитай структуру первых 50 строк

Напиши ВЕСЬ проект: main.py, config.py, phase1_fetch.py, phase2_categorize.py, phase3_classify.py, phase4_verify.py, phase5_assemble.py, tnved_db.py, utils.py.

КРИТИЧЕСКИ ВАЖНО:
1. Используй ТОЛЬКО google-genai SDK (from google import genai), НЕ google-generativeai
2. Модель: gemini-3-flash-preview
3. API вызов: client.models.generate_content() с config=types.GenerateContentConfig()
4. Выходной файл СТРОГО 38 столбцов, имена из эталона посимвольно
5. Обогащённое имя товара: "{enriched_ru} ({name_en})" — смотри примеры в CLAUDE.md
6. Каждый код ТН ВЭД валидируется через tnved_db.code_exists()
7. CONFLICT строки помечаются красным фоном

После написания кода — запусти тест:
```
python main.py examples/test_input.xlsx test_output.xlsx
```
Если ошибки — исправь. Результат должен иметь 38 столбцов и коды совпадающие с эталоном.

---

## Шаг 4: Установи зависимости и тестируй
```bash
export GEMINI_API_KEY="твой_ключ"
pip install -r requirements.txt
python main.py examples/test_input.xlsx output.xlsx
```
