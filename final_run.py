#!/usr/bin/env python3
"""Final pipeline run — full dataset on updated prompts (phases 1+5+3prep+4+6a).

Usage:
    python3 final_run.py \\
        --input  "outputs/test/run_1_3270965e__Реестр кодирован на проверку 30.04 (3).xlsx" \\
        --output "outputs/test/final_run_v5.xlsx" \\
        --code-base eu
"""

import argparse
import os
import sys
import threading
import time

# ── Load .env if present ──────────────────────────────────────────────────────
try:
    import dotenv
    dotenv.load_dotenv(".env")
except ImportError:
    pass


def health_check_env() -> None:
    required = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY"]
    grok_keys = ["XAI_API_KEY", "GROK_API_KEY"]
    missing = [k for k in required if not os.getenv(k)]
    if not any(os.getenv(k) for k in grok_keys):
        missing.append("XAI_API_KEY (or GROK_API_KEY)")
    if missing:
        print(f"❌ Missing env vars: {missing}")
        print("   Set them in .env and source it before running.")
        sys.exit(1)
    print("✅ Env vars OK")


def health_check_grok() -> None:
    try:
        import openai
        from config import XAI_API_KEY, XAI_BASE_URL, XAI_MODEL
        client = openai.OpenAI(api_key=XAI_API_KEY, base_url=XAI_BASE_URL, timeout=30)
        resp = client.chat.completions.create(
            model=XAI_MODEL,
            messages=[
                {"role": "system", "content": "You are a health-check assistant."},
                {"role": "user", "content": "Reply with just: OK"},
            ],
            max_tokens=10,
            temperature=0.1,
        )
        text = resp.choices[0].message.content.strip()
        if not text:
            raise ValueError("empty response")
        print(f"✅ Grok OK  (response: {text!r})")
    except Exception as e:
        print(f"❌ Grok health-check FAIL: {e}")
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Final full pipeline run on updated prompts."
    )
    parser.add_argument("--input",     required=True,  help="Path to input Excel")
    parser.add_argument("--output",    required=True,  help="Path for output Excel")
    parser.add_argument("--code-base", default="eu",   choices=["eu", "ru"],
                        help="Customs code base: eu (default) or ru")
    args = parser.parse_args()

    # ── Pre-flight checks ────────────────────────────────────────────────────
    health_check_env()
    health_check_grok()

    if not os.path.isfile(args.input):
        print(f"❌ Input file not found: {args.input}")
        sys.exit(1)

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)

    print(f"\n🚀 Starting full pipeline run")
    print(f"   Input:     {args.input}")
    print(f"   Output:    {args.output}")
    print(f"   Code base: {args.code_base}")
    print()

    start_time = time.time()

    # ── Heartbeat thread (every 30 s) ────────────────────────────────────────
    stop_heartbeat = threading.Event()

    def _heartbeat() -> None:
        while not stop_heartbeat.wait(30):
            elapsed = int(time.time() - start_time)
            print(
                f"[heartbeat] alive, elapsed {elapsed // 60}m {elapsed % 60}s",
                flush=True,
            )

    hb_thread = threading.Thread(target=_heartbeat, daemon=True)
    hb_thread.start()

    # ── Callback: pipe pipeline events to stdout ─────────────────────────────
    def callback(event: dict) -> None:
        if event.get("type") == "log":
            print(event["line"], flush=True)

    # ── Run pipeline ─────────────────────────────────────────────────────────
    try:
        import pipeline_runner
        pipeline_runner.run_pipeline_with_callbacks(
            input_path=args.input,
            output_path=args.output,
            callback=callback,
            mode="fill",
            code_base=args.code_base,
        )
    except Exception as exc:
        stop_heartbeat.set()
        elapsed = int(time.time() - start_time)
        print(f"\n❌ Pipeline failed after {elapsed // 60}m {elapsed % 60}s: {exc}")
        raise
    finally:
        stop_heartbeat.set()

    elapsed = int(time.time() - start_time)
    print(f"\n✅ Pipeline complete in {elapsed // 60}m {elapsed % 60}s")
    print(f"📄 Output: {args.output}")
    print(f"\nNext step:")
    print(
        f'   python3 final_run_analyze.py \\\n'
        f'     --our-output "{args.output}" \\\n'
        f'     --igor-file  "<path/to/igor_corrections.xlsx>" \\\n'
        f'     --baseline-output "{args.input}"'
    )


if __name__ == "__main__":
    main()
