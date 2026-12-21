"""Bardo's quality test: ~30 Portuguese questions against the real model and your data.

Runs on a COPY of your database (nothing is written to your conversations or reminders)
and prints accuracy per category plus speed. Use it before and after a change:

    python evals/run_eval.py                    # the model in your settings
    python evals/run_eval.py --model qwen3.5:2b --num-gpu 24  # another model
    python evals/run_eval.py --only kb-enoque gen-math
"""

from __future__ import annotations

import argparse
import functools
import json
import shutil
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config.settings import SettingsStore, resolve_database_path  # noqa: E402
from core.orchestrator import BardoOrchestrator  # noqa: E402

# Only harmless tools may run during the test (reminders go to the database copy).
APPROVED = {"set_reminder"}


def _record_tool(used: list[str], name: str, _args: object) -> None:
    used.append(name)


def fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in plain if not unicodedata.combining(ch))


def check(case: dict, answer: str, tools_used: list[str], saved: int) -> list[str]:
    """Reasons the answer fails (empty = pass)."""
    problems: list[str] = []
    text = fold(answer)
    if case.get("tools") and not set(case["tools"]) & set(tools_used):
        problems.append(f"não usou {case['tools']} (usou {tools_used or 'nada'})")
    if case.get("no_tools") and tools_used:
        problems.append(f"usou ferramenta sem precisar: {tools_used}")
    if case.get("any") and not any(fold(k) in text for k in case["any"]):
        problems.append(f"faltou algum de {case['any']}")
    for word in case.get("all", []):
        if fold(word) not in text:
            problems.append(f"faltou '{word}'")
    if case.get("saves_memory") and not saved:
        problems.append("não salvou a memória")
    return problems


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", help="model to test (default: the one in your settings)")
    parser.add_argument("--only", nargs="*", help="question ids to run")
    parser.add_argument("--num-gpu", type=int, help="layers on the GPU (e.g. from a calibration of --model)")
    parser.add_argument("--json", help="write the full results to this file")
    args = parser.parse_args()

    cases = json.loads((Path(__file__).parent / "questions.json").read_text(encoding="utf-8"))
    if args.only:
        cases = [c for c in cases if c["id"] in args.only]

    real_store = SettingsStore()
    settings = real_store.load()
    work = Path(tempfile.mkdtemp(prefix="bardo-eval-"))
    db_copy = work / "bardo.db"
    shutil.copy2(resolve_database_path(settings.database_path), db_copy)
    store = SettingsStore(path=work / "settings.json")
    store.save(settings.model_copy(update={"database_path": str(db_copy)}))
    orch = BardoOrchestrator(settings_store=store, db_path=db_copy)
    if args.model:
        orch.model_manager.set_active_model(args.model)
    model = orch.model_manager.active_model
    print(f"Modelo: {model} · contexto {orch.settings.context_window} · {len(cases)} perguntas\n", flush=True)

    results = []
    for number, case in enumerate(cases, start=1):
        orch.context.create_conversation(persist=False)
        route = orch.route(case["question"])
        options = orch.chat_options_for(model, case["question"])
        if args.num_gpu is not None:
            options = options.model_copy(update={"num_gpu": args.num_gpu})
        tools_used: list[str] = []
        started = time.perf_counter()
        first: list[float] = []

        def on_chunk(chunk, _first=first, _started=started) -> None:
            if chunk.content and not _first:
                _first.append(time.perf_counter() - _started)

        try:
            reply = orch.assistant.generate_reply(
                case["question"],
                options=options,
                model=model if args.model else route.model,
                on_chunk=on_chunk,
                on_tool_start=functools.partial(_record_tool, tools_used),
                confirmation_callback=lambda request: request.tool_name in APPROVED,
            )
            answer, saved = reply.content, len(reply.saved_memories)
            stats = reply.stats
        except Exception as exc:  # a crash is a failed question, not a failed run
            answer, saved, stats = f"ERRO: {exc}", 0, None
        seconds = time.perf_counter() - started
        problems = check(case, answer, tools_used, saved)
        tps = stats.tokens_per_second if stats and stats.tokens_per_second else 0.0
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "ok": not problems,
                "problems": problems,
                "seconds": round(seconds, 1),
                "first_token": round(first[0], 1) if first else None,
                "tokens_per_second": round(tps, 1),
                "tools": tools_used,
                "answer": answer[:600],
            }
        )
        mark = "✓" if not problems else "✗"
        print(
            f"{number:2}/{len(cases)} {mark} {case['id']:16} {seconds:5.1f}s  {tps:5.1f} tok/s  {'; '.join(problems)}",
            flush=True,
        )

    passed = sum(r["ok"] for r in results)
    print(f"\nAcertos: {passed}/{len(results)} ({100 * passed / max(1, len(results)):.0f}%)")
    by_category: dict[str, list[bool]] = {}
    for r in results:
        by_category.setdefault(r["category"], []).append(r["ok"])
    for category, oks in by_category.items():
        print(f"  {category:12} {sum(oks)}/{len(oks)}")
    times = [r["seconds"] for r in results]
    firsts = [r["first_token"] for r in results if r["first_token"] is not None]
    speeds = [r["tokens_per_second"] for r in results if r["tokens_per_second"]]
    print(f"Tempo médio por resposta: {sum(times) / len(times):.1f}s")
    if firsts:
        print(f"Tempo médio até a primeira palavra: {sum(firsts) / len(firsts):.1f}s")
    if speeds:
        print(f"Velocidade média: {sum(speeds) / len(speeds):.1f} tok/s")
    if args.json:
        Path(args.json).write_text(
            json.dumps({"model": model, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    orch.shutdown()
    shutil.rmtree(work, ignore_errors=True)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
