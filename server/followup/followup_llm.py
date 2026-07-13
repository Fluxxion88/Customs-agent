"""Follow-Up Agent LLM client using GPT-5.4-mini via OpenAI API."""

import json
import os
from openai import OpenAI

FOLLOWUP_MODEL = "gpt-5.4-mini"


def call_followup_agent(
    agent_identity: str,
    session_context: str,
    skill_manifest: str,
    chat_history: list,
    user_message: str,
) -> dict:
    """Call GPT-5.4-mini to process a follow-up message."""
    api_key = os.environ.get("OPENAI_API_KEY", "")
    client = OpenAI(api_key=api_key)

    system_prompt = f"""{agent_identity}

## Available Skills
{skill_manifest}

## Current Session Context
{session_context}

## Response Format

Respond with a JSON object ONLY (no markdown, no backticks):

{{
  "reply": "Text message to show the user",
  "action": null | {{
    "type": "executed" | "plan" | "clarify",
    "skill": "skill-id" | null,
    "params": {{}} | null,
    "plan": {{
      "plan_id": "unique-id",
      "steps": ["Step 1", "Step 2"],
      "description": "What this plan will do"
    }} | null
  }}
}}

## Decision Rules — CRITICAL: read carefully
1. SIMPLE task (change one cell, mark one row, set code for 1-5 rows) → type="executed", action REQUIRED
2. MEDIUM task (multiple rows, bulk mark verified/flagged, set_code for all_flagged) → type="executed", action REQUIRED
3. COMPLEX/DESTRUCTIVE ONLY (delete_rows, replace_in_column, rerun full pipeline) → type="plan"
4. UNCLEAR — missing row number or code → type="clarify", action=null

IMPORTANT: When user asks to change a code or edit the file, you MUST return action with type="executed".
Do NOT return action=null when user asks to change, edit, set, update, or mark anything.
Do NOT return type="plan" for simple code changes — only for delete_rows and replace_in_column.
The skill MUST be set: use "change-code" for single row, "bulk-edit-xlsx" for multi-row or conditional.
NEVER return a plain reply without action when the user is asking for a file edit.

## IMPORTANT: Using column names from the file
The session context above contains an "Output File Structure" section with EXACT column names.
You MUST use those exact column names in params — never guess or invent column names.
Example: if the file shows Col 3: "Код ТН ВЭД", use "column": "Код ТН ВЭД" in params.

## Finding rows by value (NOT by row number)
When the user references a row by a cell value (like order number, tracking number, name, or any content)
instead of a row number — e.g. "в строке 1601243-1 замени код" or "для заказа ABC-99 поставь код 1234":
- Look at the sample data in the "Output File Structure" section of the session context
- Find which row contains that value
- Use the ROW NUMBER (1-based) in params, NOT the value itself
- Example: user says "в строке 1601243-1 замени код на 5757" → find that 1601243-1 is in row 4 → use "rows": [4]
- If you can find the row from the sample data, use it directly with set_code or set_cell
- If the value is NOT visible in the sample (file may have more rows than shown), use bulk-edit-xlsx with
  operation=set_code (or set_cell) AND add "find_row_by": {{"column": "EXACT column name", "value": "the value"}}
  Example: {{"operation": "set_code", "find_row_by": {{"column": "Номер отправления ИМ", "value": "1601243-1"}}, "value": "5757"}}

## Skill Param Formats
- change-code: {{"row": int (1-based), "new_code": "string"}}
- mark-verified: {{"rows": [int, ...] or "all_flagged"}}
- mark-flagged: {{"rows": [int, ...] or "all_verified"}}
- edit-cell: {{"row": int, "col": "EXACT column name from file", "value": "new_value"}}
- rerun-with-changes: {{"overrides": {{"code_base": "ru"}}}}
- bulk-edit-xlsx operations (always include "operation" key):
  set_code for specific rows or all_flagged:
    {{"operation": "set_code", "rows": [1,3,7] or "all_flagged" or "all" or "range:1-5", "value": "6302310009"}}
  set_code by value search (when row number unknown — search by cell content):
    {{"operation": "set_code", "find_row_by": {{"column": "EXACT column name", "value": "1601243-1"}}, "value": "6302310009"}}
  set_all_in_column — set EVERY row in a column to a value (USE THIS for "замени все X на Y" or "set all codes to N"):
    {{"operation": "set_all_in_column", "column": "EXACT column name", "value": "new_value"}}
  set_cell (edit a specific cell):
    {{"operation": "set_cell", "rows": [5], "column": "EXACT column name", "value": "Проверено вручную"}}
  replace_in_column (find specific value and replace, ALWAYS generate plan first):
    {{"operation": "replace_in_column", "column": "EXACT column name", "find": "9403890000", "replace": "9403900009"}}
  delete_rows (ALWAYS generate plan first — destructive):
    {{"operation": "delete_rows", "rows": [3,7,12]}}
  mark_verified (bulk confirm — executed immediately):
    {{"operation": "mark_verified", "rows": [1,2,3] or "all_flagged"}}
  mark_flagged (bulk flag — executed immediately):
    {{"operation": "mark_flagged", "rows": [1,2,3] or "range:1-5"}}

When user says "замени все ТН ВЭД коды на X" or "set all codes to X":
→ use bulk-edit-xlsx with operation=set_all_in_column and the EXACT code column name from the file.
"""

    messages = []
    for msg in chat_history[-20:]:
        if isinstance(msg, dict):
            messages.append({"role": msg.get("role", "user"), "content": msg.get("content", "")})

    messages.append({"role": "user", "content": user_message})

    try:
        response = client.chat.completions.create(
            model=FOLLOWUP_MODEL,
            messages=[
                {"role": "developer", "content": system_prompt},
                *messages
            ],
            max_completion_tokens=2048,
            response_format={"type": "json_object"},
            temperature=0.2,
        )

        text = response.choices[0].message.content
        result = json.loads(text)

        if "reply" not in result:
            result["reply"] = "Done."
        if "action" not in result:
            result["action"] = None

        return result

    except json.JSONDecodeError:
        return {"reply": "I understood your request but had a formatting issue. Could you rephrase?", "action": None}
    except Exception as e:
        return {"reply": f"Error: {str(e)[:100]}", "action": None}
