"""Count plain text only, directly from the deployed Qwen4 BPE and split pattern."""

import ast
import json
import os
from pathlib import Path
import sys


def encoder(model):
    import tiktoken
    from tiktoken.load import load_tiktoken_bpe

    os.environ["TIKTOKEN_CACHE_DIR"] = ""
    module = ast.parse((model / "tokenization_qwen4.py").read_text())
    tokenizer = next(
        n
        for n in module.body
        if isinstance(n, ast.ClassDef) and n.name == "Qwen4Tokenizer"
    )
    pattern = next(
        ast.literal_eval(n.value)
        for n in tokenizer.body
        if isinstance(n, ast.Assign)
        and isinstance(n.targets[0], ast.Name)
        and n.targets[0].id == "pat_str"
    )
    return tiktoken.Encoding(
        name="qwen4-text",
        pat_str=pattern,
        mergeable_ranks=load_tiktoken_bpe(str(model / "tiktoken.model")),
        special_tokens={},
    )


def samples(root):
    out = {}
    for key in ("first", "second", "retained"):
        if not (root / key).exists():
            continue
        out[key + "_source"] = (root / key / "history.md").read_text()
        out[key + "_candidate"] = (root / key / "out/summary.md").read_text().strip()
    fixed = root / "with-terms.md"
    if fixed.exists():
        out["with_terms_candidate"] = fixed.read_text().strip()
    return out


if __name__ == "__main__":
    if sys.argv[1] == "samples":
        print(json.dumps(samples(Path(sys.argv[2])), ensure_ascii=False))
    elif sys.argv[1] == "count":
        model = Path(sys.argv[2])
        tokenizer = encoder(model)
        from tokenizers import Tokenizer

        other = Tokenizer.from_file(str(model / "tokenizer-compat/tokenizer.json"))
        results = {}
        for key, chunk in json.load(sys.stdin).items():
            first = tokenizer.encode_ordinary(chunk)
            second = other.encode(chunk, add_special_tokens=False).ids
            results[key] = dict(
                chars=len(chunk), tokens=len(first), compat_equal=first == second
            )
        print(json.dumps(results, indent=2))
    else:
        raise SystemExit("Choose samples or count")
