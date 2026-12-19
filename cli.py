#!/usr/bin/env python3
"""Lightweight CLI runner for DeepTech & Climate Pre-Seed/Seed VC Evaluator.

Examples:
    # Run built-in Demo Mode (no API key needed)
    python3 cli.py --demo

    # Run live Gemini evaluation on a pitch deck PDF + datasheet
    python3 cli.py --name "Helios Grid" --stage pre-seed --sector energy_engineering \
        --files deck.pdf datasheet.pdf --founders "Jane Doe, John Smith" --out memo.md
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from deeptech_vc_eval.models import StartupInput
from deeptech_vc_eval.pipeline import evaluate_startup, get_sample_startup
from deeptech_vc_eval.report import render_json_memo, render_markdown_memo


def main() -> None:
    parser = argparse.ArgumentParser(
        description="DeepTech & Climate Pre-Seed/Seed VC Evaluation Engine"
    )
    parser.add_argument("--demo", action="store_true", help="Run sample startup in Demo Mode (no API key required)")
    parser.add_argument("--name", type=str, default="", help="Startup name")
    parser.add_argument("--stage", type=str, default="pre-seed", help="Stage: pre-seed or seed")
    parser.add_argument(
        "--sector",
        type=str,
        default="energy_engineering",
        help="sustainability | electronic_engineering | energy_engineering | general_tech",
    )
    parser.add_argument("--summary", type=str, default="", help="Short technical summary")
    parser.add_argument("--founders", type=str, default="", help="Comma-separated founder names")
    parser.add_argument("--files", nargs="*", default=[], help="Paths to pitch deck PDFs, papers, datasheets, BOMs")
    parser.add_argument("--iterations", type=int, default=5000, help="Monte Carlo TEA iterations")
    parser.add_argument("--offline-prior-art", action="store_true", help="Skip live OpenAlex API calls")
    parser.add_argument("--out", type=str, default="", help="Save Markdown IC memo to this path")
    parser.add_argument("--json-out", type=str, default="", help="Save JSON report to this path")
    args = parser.parse_args()

    if args.demo and not args.name:
        startup = get_sample_startup()
    else:
        if not args.name:
            parser.error("Provide --name or use --demo")
        startup = StartupInput(
            name=args.name,
            stage=args.stage,
            sector_hint=args.sector,
            summary=args.summary,
            founders=[f.strip() for f in args.founders.split(",") if f.strip()],
            document_paths=list(args.files),
        )

    report = evaluate_startup(
        startup=startup,
        api_key=os.environ.get("GEMINI_API_KEY"),
        tea_iterations=args.iterations,
        demo_mode=args.demo,
        offline_prior_art=args.offline_prior_art,
    )

    md = render_markdown_memo(report)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"Saved Markdown IC Memo to {args.out}")
    else:
        print(md)

    if args.json_out:
        Path(args.json_out).write_text(render_json_memo(report), encoding="utf-8")
        print(f"Saved JSON report to {args.json_out}")


if __name__ == "__main__":
    main()
