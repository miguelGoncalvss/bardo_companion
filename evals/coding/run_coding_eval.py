"""Run Bardo's programming test against local models and count what really passes.

    python evals/coding/run_coding_eval.py qwen3.5:4b qwen2.5-coder:7b --num-gpu 24 20
    python evals/coding/run_coding_eval.py qwen3.5:9b --think

Each answer's code runs in a separate, isolated Python process (``-I``, empty temp folder,
no input, 20 s limit) together with the problem's tests.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from evals.coding.problems import PROBLEMS

SYSTEM = (
    "Você é um programador Python experiente. Responda com UM bloco ```python contendo o código "
    "completo pedido (com os imports). Não inclua exemplos de uso, testes nem input()."
)
FENCE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)


def entry_name(reference: str) -> str:
    match = re.search(r"^(?:def|class)\s+(\w+)", reference, re.MULTILINE)
    return match.group(1) if match else ""


def extract_code(answer: str, name: str) -> str:
    blocks = FENCE.findall(answer) or [answer]
    chosen = next((b for b in blocks if re.search(rf"^(?:def|class)\s+{name}\b", b, re.MULTILINE)), blocks[-1])
    # Drop a demo at the bottom ("if __name__ == '__main__':"), it is not part of the answer.
    return re.split(r"^if __name__\s*==", chosen, maxsplit=1, flags=re.MULTILINE)[0]


def run_tests(code: str, tests: str) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "prova.py"
        script.write_text(code + "\n\n" + tests + "\n", encoding="utf-8")
        try:
            done = subprocess.run(
                [sys.executable, "-I", str(script)],
                cwd=folder,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=20,
            )
        except subprocess.TimeoutExpired:
            return False, "passou de 20 s"
    error = (done.stderr.strip().splitlines() or [""])[-1]
    return done.returncode == 0, error[:160]


def ask(model: str, prompt: str, options: dict, think: bool) -> tuple[str, float, float]:
    body = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        "stream": False,
        "options": options,
        "keep_alive": "10m",
    }
    if think is not None:
        body["think"] = think
    started = time.perf_counter()
    response = httpx.post("http://localhost:11434/api/chat", json=body, timeout=1800)
    if response.status_code == 400 and "think" in response.text.lower():
        body.pop("think")  # the model has no thinking switch
        response = httpx.post("http://localhost:11434/api/chat", json=body, timeout=1800)
    response.raise_for_status()
    data = response.json()
    seconds = time.perf_counter() - started
    tps = data.get("eval_count", 0) / max(1e-9, data.get("eval_duration", 0) / 1e9)
    return (data.get("message") or {}).get("content", ""), seconds, tps


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="+")
    parser.add_argument("--num-gpu", nargs="*", type=int, help="layers on the GPU, one per model (optional)")
    parser.add_argument("--think", action="store_true", help="let models that can reason do it first")
    parser.add_argument("--ctx", type=int, default=8192)
    parser.add_argument("--json", help="write all results to this file")
    args = parser.parse_args()

    summary, everything = [], {}
    for index, model in enumerate(args.models):
        options: dict = {"num_ctx": args.ctx, "temperature": 0}
        if args.num_gpu and index < len(args.num_gpu) and args.num_gpu[index] >= 0:
            options["num_gpu"] = args.num_gpu[index]
        print(f"\n=== {model} {options} think={args.think} ===", flush=True)
        results: list[dict] = []
        passes: list[bool] = []
        times: list[float] = []
        speeds: list[float] = []
        for number, problem in enumerate(PROBLEMS, start=1):
            try:
                answer, seconds, tps = ask(model, problem["prompt"], options, args.think)
                ok, error = run_tests(extract_code(answer, entry_name(problem["reference"])), problem["tests"])
            except Exception as exc:
                answer, seconds, tps, ok, error = "", 0.0, 0.0, False, f"erro: {exc}"[:160]
            results.append(
                {
                    "id": problem["id"],
                    "kind": problem["kind"],
                    "ok": ok,
                    "error": error,
                    "seconds": round(seconds, 1),
                    "tps": round(tps, 1),
                    "answer": answer[:1500],
                }
            )
            passes.append(ok)
            times.append(seconds)
            if tps:
                speeds.append(tps)
            mark, detail = ("✓", "") if ok else ("✗", error)
            print(
                f"{number:2}/{len(PROBLEMS)} {mark} {problem['id']:15} {seconds:6.1f}s {tps:5.1f} tok/s  {detail}",
                flush=True,
            )
        passed = sum(passes)
        avg = sum(times) / len(times)
        mean_speed = sum(speeds) / max(1, len(speeds))
        line = f"{model:22} {passed:2}/{len(results)} passaram · {avg:5.1f} s por problema · {mean_speed:4.1f} tok/s"
        print(line, flush=True)
        summary.append(line)
        everything[model] = results
        httpx.post("http://localhost:11434/api/generate", json={"model": model, "keep_alive": 0}, timeout=60)
    print("\nRESUMO\n" + "\n".join(summary))
    if args.json:
        Path(args.json).write_text(json.dumps(everything, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
