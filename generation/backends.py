"""Model backends. Each exposes set_seed(seed), grammar(registry) and
generate(messages, grammar=None) -> {"text", "reasoning", "prompt_tokens",
"completion_tokens", "latency_s"}.

HFBackend runs a real model (Qwen3-8B on GPU, or a small Qwen3 on CPU for smoke
tests). MockBackend returns canned outputs so the pipeline can be tested
without any model; its results are fake and carry a different config_hash.
"""
import json
import time

from generation.config import sampling_params
from generation.prompts import render_prompt


class HFBackend:
    """Hugging Face Transformers model with optional XGrammar logits processor."""

    THINK_END = "</think>"

    def __init__(self, cfg, device_map="auto"):
        """Load tokenizer and model, set up the grammar cache, and run one warm-up call."""
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        from generation.grammar import GrammarCache

        self.torch = torch
        self.cfg = cfg
        self.tok = AutoTokenizer.from_pretrained(cfg["model_name"])
        self.model = AutoModelForCausalLM.from_pretrained(
            cfg["model_name"], dtype=getattr(torch, cfg["dtype"]), device_map=device_map)
        self.model.eval()
        eos = self.model.generation_config.eos_token_id
        self.eos = eos if isinstance(eos, list) else [eos]
        self.think_end_id = self.tok.convert_tokens_to_ids(self.THINK_END)
        self.grammars = GrammarCache(self.tok, vocab_size=self.model.config.vocab_size,
                                     stop_token_ids=self.eos,
                                     any_whitespace=cfg["grammar_any_whitespace"],
                                     max_whitespace=cfg["grammar_max_whitespace"])
        # Warm-up so CUDA init cost does not land on whichever condition runs first.
        self._generate_ids(self.tok("Hello", return_tensors="pt").input_ids.to(self.model.device),
                           None, self.eos, 4)

    def set_seed(self, seed):
        """Seed Python, NumPy and torch RNGs (called before every prompt)."""
        from transformers import set_seed
        set_seed(seed)

    def grammar(self, registry):
        """Compiled (cached) grammar for this home."""
        return self.grammars.get(registry)

    def _generate_ids(self, input_ids, compiled_grammar, eos_ids, max_new_tokens):
        """One model.generate call; returns only the newly generated token ids."""
        from transformers import LogitsProcessorList
        procs = None
        if compiled_grammar is not None:
            import xgrammar as xg
            procs = LogitsProcessorList([xg.contrib.hf.LogitsProcessor(compiled_grammar)])
        params = sampling_params(self.cfg)
        params["max_new_tokens"] = max_new_tokens
        with self.torch.no_grad():
            out = self.model.generate(input_ids, attention_mask=self.torch.ones_like(input_ids),
                                      logits_processor=procs, eos_token_id=eos_ids,
                                      pad_token_id=self.tok.pad_token_id or self.eos[0], **params)
        return out[0, input_ids.shape[1]:]

    def generate(self, messages, grammar=None):
        """Generate one answer. In thinking mode the <think> block is unconstrained:
        stage 1 runs freely until </think>, stage 2 continues under the grammar."""
        cfg = self.cfg
        budget = sampling_params(cfg)["max_new_tokens"]
        prompt = render_prompt(self.tok, messages, cfg["thinking"])
        ids = self.tok(prompt, return_tensors="pt").input_ids.to(self.model.device)
        self._sync()
        t0 = time.perf_counter()
        if not cfg["thinking"]:
            new = self._generate_ids(ids, grammar, self.eos, budget)
            reasoning, answer_ids = None, new
        else:
            think = self._generate_ids(ids, None, self.eos + [self.think_end_id], budget)
            rest = budget - len(think)
            if len(think) and think[-1].item() == self.think_end_id and rest > 0:
                ids2 = self.torch.cat([ids, think.unsqueeze(0)], dim=1)
                answer_ids = self._generate_ids(ids2, grammar, self.eos, rest)
                reasoning = self.tok.decode(think[:-1], skip_special_tokens=True)
            else:   # never closed the reasoning block within budget: no answer
                answer_ids, reasoning = think[:0], self.tok.decode(think, skip_special_tokens=True)
            new = self.torch.cat([think, answer_ids])
        self._sync()
        return {"text": self.tok.decode(answer_ids, skip_special_tokens=True).strip(),
                "reasoning": reasoning.strip() if reasoning is not None else None,
                "prompt_tokens": ids.shape[1],
                "completion_tokens": len(new),   # batch size 1: no padding
                "latency_s": time.perf_counter() - t0}

    def _sync(self):
        """Wait for all GPUs (the model may be split across several) before timing."""
        if self.torch.cuda.is_available():
            for i in range(self.torch.cuda.device_count()):
                self.torch.cuda.synchronize(i)


class MockBackend:
    """Canned outputs built from the gold annotations; exercises every code path.

    Non-adversarial items: B -> gold rule; A -> invented entity on even items,
    fenced gold on odd items; C -> invented entity first, then gold.
    Adversarial items: B -> abstention; A -> prose (syntax error) on even items,
    abstention on odd; C -> prose first, then abstention.
    Token counts are len(text)//4 and latency is 0: NOT real measurements.
    """

    def __init__(self, items, condition):
        """items: the prompt records (with gold rules); condition: 'A', 'B' or 'C'."""
        self.items = {it["command"]: (i, it) for i, it in enumerate(items)}
        self.condition = condition

    def set_seed(self, seed):
        pass

    def grammar(self, registry):
        return registry["home_id"]   # stand-in; any non-None value means "constrained"

    def generate(self, messages, grammar=None):
        """Canned answer for the item whose command is in the first user turn."""
        command = messages[1]["content"].rsplit("Request: ", 1)[1]
        idx, item = self.items[command]
        is_retry = len(messages) > 2
        abst = json.dumps({"unsupported": {"reason": "Mock: the home lacks this device."}})
        if item["abstain"]:
            good, bad = abst, "I am not sure this home can do that."
        else:
            good = json.dumps(item["gold_rule"])
            broken = json.loads(good)
            broken["actions"][0]["target"]["entity_id"] = "light.mock_invented_entity"
            bad = json.dumps(broken)
        if self.condition == "B" or is_retry:
            text = good
        elif self.condition == "C":
            text = bad
        elif idx % 2 == 0:
            text = bad
        else:
            text = good if item["abstain"] else f"```json\n{good}\n```"
        return {"text": text, "reasoning": None, "prompt_tokens": sum(len(m["content"]) for m in messages) // 4,
                "completion_tokens": len(text) // 4, "latency_s": 0.0}
