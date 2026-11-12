"""Parity study v9: offline tools. No inference, no Docker, no write into a recorded run directory.

Everything here reads a finished paired run (benchmark.headtohead layout: plan.json, results.jsonl and one
directory per arm) and derives, without changing the run or its scorer:

    receipts   one machine-readable receipt per arm (schema aljure-run-receipt-v1): configuration, versions,
               task identity, outcome, cost, tokens, latency, tools, retries, context consumption and a
               mechanical failure classification that separates infrastructure, budget-policy, harness-contract
               and model failures. Nothing is dropped: every planned arm gets a receipt.
    analyze    the pre-registered parity analysis (research/PARITY_MEMORY_V9_PROTOCOL.md): context-weighted
               paired difference, cluster bootstrap, an explicit two-one-sided-tests (TOST) result at the
               margin, the same analysis with infrastructure and budget-policy pairs excluded (sensitivity),
               and the failure taxonomy.
    power      contexts needed for the equivalence test from a recorded run's paired variance, with the
               projected spend and the reservation ceiling a plan of that size needs.

Commands:
    python3 -m benchmark.parity receipts --run <run dir> --out <file.jsonl>
    python3 -m benchmark.parity analyze  --run <run dir> [--delta 0.05]
    python3 -m benchmark.parity power    --run <run dir> [--delta 0.05] [--power 0.8] [--repeats 1]
"""
import argparse
import glob
import json
import math
from pathlib import Path
from statistics import NormalDist

from . import headtohead as h
from .oolong import digest, encoded, jsonl

RECEIPT_SCHEMA = 'aljure-run-receipt-v1'
ALPHA = 0.05
# Failure classes, in the order the classifier tests them. `infrastructure` and `budget-policy` are not the
# model's or the harness's doing; the primary analysis still scores them 0 and the sensitivity analysis
# removes the whole pair (STATISTICAL_EVALUATION_PROTOCOL.md section 2).
CLASSES = ('none', 'infrastructure', 'budget-policy', 'harness-contract', 'model')
BUDGET_TEXT = 'provider budget exhausted'


def _read_jsonl(path):
    return list(jsonl(path)) if Path(path).exists() else []


def _read_json(path):
    return json.loads(Path(path).read_text()) if Path(path).exists() else {}


def arm_dir(run, row):
    return Path(run) / f"{row['index']:03}-{row['suite']}-{row['harness']}"


def gateway_signals(task_out):
    """Counts taken from the gateway's own ledger. A request intent with no reservation is a call the gateway
    refused before it reached the provider (the relay answers 429 to Prime; the Aljure controller refuses first)."""
    events = _read_jsonl(Path(task_out) / 'gateway/events.jsonl')
    kinds = [e.get('type') or e.get('event') for e in events]
    intents, reserved = kinds.count('gateway-request-intent'), kinds.count('provider-reserved')
    usage = _read_jsonl(Path(task_out) / 'gateway/usage.jsonl')
    per_call = [sum(u.get(k) or 0 for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'))
                for u in usage if u.get('status') == 'complete']
    return {'request_intents': intents, 'reserved': reserved, 'refused_intents': max(0, intents - reserved),
            'peak_input_tokens': max(per_call) if per_call else None, 'calls_with_receipt': len(per_call)}


def harness_signals(task_out, harness):
    task_out = Path(task_out)
    if harness == 'aljure':
        events = _read_jsonl(task_out / 'agent/events.jsonl')
        kinds = [e.get('type') for e in events]
        result = _read_json(task_out / 'agent/result.json')
        error = str(((result.get('result') or {}).get('error')) or '')
        return {'error_text': error, 'command_rejections': kinds.count('command-rejected'),
                'provider_turn_retries': kinds.count('provider-turn-retried'), 'provider_stop_errors': 0,
                'truncated_tool_results': sum(1 for e in events if e.get('type') == 'tool-result' and
                                              'aljure/truncated' in json.dumps(e.get('payload')))}
    stops, messages = 0, []
    for path in sorted(glob.glob(str(task_out / 'native/sessions/*.jsonl'))):
        for line in open(path, encoding='utf-8', errors='replace'):
            try:
                message = json.loads(line).get('message') or {}
            except ValueError:
                continue
            if message.get('role') == 'assistant' and message.get('stopReason') == 'error':
                stops += 1
                messages.append(str(message.get('errorMessage') or ''))
    return {'error_text': '; '.join(sorted(set(messages))), 'command_rejections': 0, 'provider_turn_retries': 0,
            'provider_stop_errors': stops, 'truncated_tool_results': None}


def classify(row, gateway, harness):
    """Mechanical failure class for one arm: (class, code, degraded). `degraded` marks an arm that completed and
    was scored but met a refused provider call on the way; it stays in every analysis and is reported."""
    refused = gateway['refused_intents'] > 0 or BUDGET_TEXT in harness['error_text'].lower()
    if row['status'] == 'completed':
        return 'none', None, refused
    if row['status'] == 'not-attempted':
        return 'infrastructure', row.get('failure') or 'not-attempted', False
    if row.get('failure') in h.INFRASTRUCTURE:
        return 'infrastructure', row['failure'], False
    if refused:
        return 'budget-policy', 'reservation-refused', False
    if row['status'] == 'timeout':
        return 'model', 'wall-time-limit', False
    if row.get('failure') == 'NativeCompletionMissing':
        return 'infrastructure', 'NativeCompletionMissing', False
    if 'rejected' in harness['error_text'].lower():
        return 'harness-contract', 'command-rejected', False
    return 'model', 'no-answer', False


def receipt(plan, row, task_out):
    config = plan['configs']['aljure']
    gateway, harness = gateway_signals(task_out), harness_signals(task_out, row['harness'])
    failure_class, code, degraded = classify(row, gateway, harness)
    usage, measures = row.get('usage') or {}, row.get('measures') or {}
    peak = gateway['peak_input_tokens']
    return {
        'schema': RECEIPT_SCHEMA,
        'configuration': {'plan_sha256': plan['plan_sha256'], 'campaign': plan.get('campaign'), 'version': plan.get('version'),
                          'config_sha256': plan.get('config_sha256'), 'protocol_sha256': plan.get('protocol_sha256'),
                          'model': config['model'], 'pinned_settings': config.get('pinned_settings'),
                          'calls_per_arm': config['calls_per_arm'], 'task_seconds': config.get('task_seconds'),
                          'usd_per_arm': config['usd_per_arm'], 'aljure_contract': config.get('aljure_contract')},
        'versions': {'source_commit': (plan.get('source') or {}).get('commit'), 'prime_commit': plan.get('prime_commit'),
                     'harness_revision': row.get('harness_revision'), 'execution_images': config.get('execution_images')},
        'task': {'suite': row['suite'], 'suite_sha256': row.get('suite_sha256'), 'task_id': row['task_id'],
                 'task_sha256': row.get('task_sha256'), 'context_window_id': row.get('context_window_id'),
                 'trial': row['trial'], 'harness': row['harness'], 'sequence_index': row['index'], 'position': row['position']},
        'outcome': {'status': row['status'], 'score': row['score'], 'parse_confidence': row.get('parse_confidence'),
                    'answer_sha256': row.get('answer_sha256'), 'answer_provenance': row.get('answer_provenance')},
        'cost': {'known_model_cost_usd': usage.get('known_model_cost_usd'), 'reserved_unknown_usd': usage.get('reserved_unknown_usd'),
                 'accounting_complete': usage.get('accounting_complete'), 'calls': usage.get('calls'), 'tokens': usage.get('known_tokens')},
        'latency_ms': {'agent_wall': measures.get('agent_wall_ms'), 'driver_wall': row.get('wall_time_ms'),
                       'first_request': measures.get('first_request_ms'), 'model_time': measures.get('model_time_ms')},
        'tools': {'calls': measures.get('tool_calls'), 'errors': measures.get('tool_errors'), 'ops': measures.get('tool_ops')},
        'retries': {'command_rejections': harness['command_rejections'], 'provider_turn_retries': harness['provider_turn_retries'],
                    'refused_provider_intents': gateway['refused_intents'], 'provider_stop_errors': harness['provider_stop_errors'],
                    'http_errors': measures.get('http_errors')},
        'context': {'peak_input_tokens': peak, 'context_window': config['context_window'],
                    'peak_fraction': round(peak / config['context_window'], 6) if peak is not None else None,
                    'truncated_tool_results': harness['truncated_tool_results']},
        'failure': {'class': failure_class, 'code': code, 'recorded_failure': row.get('failure'), 'degraded': degraded,
                    'detail': harness['error_text'][:200] or None, 'cleanup_ok': row.get('cleanup_ok')},
    }


def receipts(run):
    run = Path(run)
    plan = _read_json(run / 'plan.json')
    rows = _read_jsonl(run / 'results.jsonl')
    done = {r['index'] for r in rows}
    out = [receipt(plan, r, arm_dir(run, r)) for r in rows]
    # An arm the run never reached still gets a receipt, so the intended sample is always fully accounted for.
    for entry in plan['sequence']:
        if entry['index'] not in done:
            out.append({'schema': RECEIPT_SCHEMA, 'configuration': {'plan_sha256': plan['plan_sha256']},
                        'task': {**{k: entry[k] for k in ('suite', 'task_id', 'trial', 'harness', 'position')}, 'sequence_index': entry['index']},
                        'outcome': {'status': 'not-attempted', 'score': 0.0},
                        'failure': {'class': 'infrastructure', 'code': 'not-recorded', 'degraded': False}})
    return sorted(out, key=lambda r: r['task']['sequence_index'])


# ---------------------------------------------------------------- statistics

def tost(values, delta, alpha=ALPHA):
    """Two one-sided tests on context-level paired differences. Normal approximation to the mean (the interval
    actually used for the decision is the cluster bootstrap; this gives the explicit p-value beside it).
    Equivalence is declared only when BOTH one-sided nulls (difference <= -delta, difference >= +delta) are rejected."""
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
    se = sd / math.sqrt(n)
    if se == 0:
        p_lower = p_upper = 0.0 if abs(mean) < delta else 1.0
    else:
        p_lower = 1 - NormalDist().cdf((mean + delta) / se)
        p_upper = NormalDist().cdf((mean - delta) / se)
    return {'n': n, 'mean': mean, 'sd': sd, 'se': se, 'delta': delta, 'p_lower': p_lower, 'p_upper': p_upper,
            'p_tost': max(p_lower, p_upper), 'equivalent': max(p_lower, p_upper) < alpha}


def contexts_needed(sd, delta, power=0.8, true_difference=0.0, alpha=ALPHA):
    """Contexts for a TOST of the given power. With a true difference of zero the two tests share the type II
    error; otherwise the nearer bound dominates."""
    z = NormalDist().inv_cdf
    gap = delta - abs(true_difference)
    if gap <= 0:
        return None
    beta = 1 - power
    return math.ceil((z(1 - alpha) + z(1 - beta / 2 if true_difference == 0 else 1 - beta)) ** 2 * sd ** 2 / gap ** 2)


def per_context(rows, exclude=()):
    """Context-level paired differences, pooled across suites, repeats averaged within (task, harness)."""
    by = {}
    for r in rows:
        key = (r['suite'], r['task_id'])
        if key in exclude:
            continue
        by.setdefault((key, r['harness']), []).append(r['score'])
    out = {}
    for (key, harness), scores in by.items():
        if harness != 'aljure' or (key, 'prime') not in by:
            continue
        other = by[key, 'prime']
        context = next(f"{r['suite']}:{r['context_window_id']}" for r in rows if (r['suite'], r['task_id']) == key)
        out.setdefault(context, []).append(sum(scores) / len(scores) - sum(other) / len(other))
    return {c: sum(v) / len(v) for c, v in out.items()}


def variance_components(rows):
    """Paired-difference variance split into run-to-run noise (from the repeated tasks) and the rest. The noise
    term is what repeats can average away; the rest needs more contexts."""
    by = {}
    for r in rows:
        by.setdefault((r['suite'], r['task_id'], r['harness']), {})[r['trial']] = r['score']
    within = {'aljure': [], 'prime': []}
    for (_, _, harness), trials in by.items():
        if len(trials) >= 2:
            a, b = list(trials.values())[:2]
            within[harness].append((a - b) ** 2 / 2)
    single = [by[s, t, 'aljure'][0] - by[s, t, 'prime'][0] for (s, t, harness) in by
              if harness == 'aljure' and 0 in by[s, t, harness] and 0 in by.get((s, t, 'prime'), {})]
    mean = sum(single) / len(single)
    total = sum((d - mean) ** 2 for d in single) / (len(single) - 1)
    noise = sum(sum(v) / len(v) for v in within.values() if v) if all(within.values()) else None
    return {'single_trial_difference_variance': total, 'single_trial_difference_sd': math.sqrt(total),
            'run_to_run_noise_variance': noise, 'repeated_tasks': {k: len(v) for k, v in within.items()},
            'between_context_variance': max(0.0, total - noise) if noise is not None else None}


def analyze(run, delta=h.DELTA):
    run = Path(run)
    rows = _read_jsonl(run / 'results.jsonl')
    all_receipts = receipts(run)
    taxonomy = {}
    for r in all_receipts:
        key = f"{r['task']['harness']}:{r['failure']['class']}" + (f":{r['failure']['code']}" if r['failure'].get('code') else '')
        taxonomy[key] = taxonomy.get(key, 0) + 1
    degraded = [r['task']['sequence_index'] for r in all_receipts if r['failure'].get('degraded')]
    excluded = {(r['task']['suite'], r['task']['task_id']) for r in all_receipts
                if r['failure']['class'] in ('infrastructure', 'budget-policy') or r['failure'].get('degraded')}

    def block(differences):
        values = [differences[c] for c in sorted(differences)]
        interval = h.cluster_bootstrap(differences) if len(differences) >= h.MIN_CONTEXTS else None
        estimate = sum(values) / len(values) if values else None
        return {'contexts': len(values), 'estimate': estimate, 'cluster_bootstrap': interval,
                'decision': h.decision(estimate, interval, delta), 'tost_normal': tost(values, delta)}
    return {'run': str(run), 'delta': delta, 'arms': len(all_receipts),
            'primary_all_arms_failures_scored_zero': block(per_context(rows)),
            'sensitivity_infrastructure_and_budget_pairs_excluded': {**block(per_context(rows, excluded)), 'excluded_tasks': len(excluded)},
            'failure_taxonomy': dict(sorted(taxonomy.items())), 'degraded_completed_arms': degraded,
            'variance_components': variance_components(rows)}


def power(run, delta=h.DELTA, target_power=0.8, repeats=1, concurrency=4, repeat_fraction=0.2):
    """Sample size from a recorded run's paired variance, and what a plan of that size costs. `repeats` is the
    number of fresh-session trials of every task; it divides only the run-to-run noise term."""
    run = Path(run)
    rows = _read_jsonl(run / 'results.jsonl')
    plan = _read_json(run / 'plan.json')
    config = dict(plan['configs']['aljure'])
    components = variance_components(rows)
    noise, between = components['run_to_run_noise_variance'], components['between_context_variance']
    if noise is None or repeats == 1:
        # Same design as the recorded run (one trial, a seeded fraction repeated and averaged): plan with the
        # context-level standard deviation that design actually produced.
        observed = list(per_context(rows).values())
        sd = tost(observed, delta)['sd']
    else:
        # Depends on the variance split, which rests on few repeated tasks; treat as a planning range only.
        sd = math.sqrt(between + noise / repeats)
    cost = {harness: sum(float(r['usage']['known_model_cost_usd'] or 0) for r in rows if r['harness'] == harness) /
            max(1, sum(1 for r in rows if r['harness'] == harness)) for harness in h.HARNESSES}
    pair = cost['aljure'] + cost['prime']
    config['concurrent_requests'] = concurrency
    cap = h.required_per_arm_cap(config, concurrency)
    out = {'basis': str(run), 'delta': delta, 'alpha': ALPHA, 'repeats_per_task': repeats, 'difference_sd_used': sd,
           'variance_components': components, 'cost_per_pair_usd': round(pair, 5), 'per_arm_cap_usd': cap, 'table': []}
    for assumed in (0.0, 0.02):
        for wanted in sorted({target_power, 0.9}):
            n = contexts_needed(sd, delta, wanted, assumed)
            pairs = n * repeats + (round(repeat_fraction * n) if repeats == 1 else 0)
            expected = pairs * pair
            out['table'].append({'true_difference': assumed, 'power': wanted, 'contexts': n, 'arms': 2 * pairs,
                                 'expected_usd': round(expected, 2), 'high_usd': round(1.8 * expected, 2),
                                 'required_ceiling_usd': round(1.8 * expected + cap, 2)})
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['receipts', 'analyze', 'power'])
    parser.add_argument('--run', required=True)
    parser.add_argument('--out')
    parser.add_argument('--delta', type=float, default=h.DELTA)
    parser.add_argument('--power', type=float, default=0.8)
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--concurrency', type=int, default=4)
    args = parser.parse_args(argv)
    if args.command == 'receipts':
        value = receipts(args.run)
        target = Path(args.out).resolve()
        if Path(args.run).resolve() in target.parents:
            raise SystemExit('Refusing to write inside the recorded run directory')
        with target.open('xb') as stream:
            for item in value:
                stream.write(encoded(item) + b'\n')
        print(json.dumps({'receipts': len(value), 'sha256': digest(target.read_bytes()), 'out': str(target)}, indent=2))
    elif args.command == 'analyze':
        print(json.dumps(analyze(args.run, args.delta), indent=2))
    else:
        print(json.dumps(power(args.run, args.delta, args.power, args.repeats, args.concurrency), indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
