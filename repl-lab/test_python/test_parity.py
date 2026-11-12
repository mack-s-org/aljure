import json
import tempfile
import unittest
from pathlib import Path

from benchmark import parity as p


def row(index, harness, task, score, status='completed', failure=None, trial=0, suite='s'):
    return {'index': index, 'suite': suite, 'task_id': task, 'trial': trial, 'harness': harness, 'position': 1,
            'context_window_id': task, 'status': status, 'failure': failure, 'score': score,
            'usage': {'calls': 2, 'known_model_cost_usd': 0.02 if harness == 'aljure' else 0.05, 'reserved_unknown_usd': 0.0,
                      'accounting_complete': True, 'known_tokens': {'input_tokens': 5, 'output_tokens': 7}},
            'measures': {'agent_wall_ms': 1000.0, 'tool_calls': 2, 'tool_errors': 0}, 'wall_time_ms': 1200.0}


PLAN = {'plan_sha256': 'p' * 64, 'campaign': 'phase-b', 'version': 'v', 'source': {'commit': 'abc'}, 'prime_commit': 'def',
        'configs': {'aljure': {'model': 'm', 'calls_per_arm': 16, 'usd_per_arm': 4.93, 'context_window': 1000,
                               'max_output_tokens': 10, 'concurrent_requests': 1,
                               'rates': {'input': 2, 'cache-read': 0.1, 'cache-write-5m': 2.5, 'cache-write-1h': 4, 'output': 10}}}}


def write_run(root, rows, sequence=None, arm_files=None):
    root = Path(root)
    plan = {**PLAN, 'sequence': sequence or [{k: r[k] for k in ('index', 'suite', 'task_id', 'trial', 'harness', 'position')} for r in rows]}
    (root / 'plan.json').write_text(json.dumps(plan))
    (root / 'results.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
    for r in rows:
        d = p.arm_dir(root, r)
        (d / 'gateway').mkdir(parents=True)
        (d / 'agent').mkdir()
        for name, text in ((arm_files or {}).get(r['index']) or {}).items():
            (d / name).parent.mkdir(parents=True, exist_ok=True)
            (d / name).write_text(text)
    return root


def lines(*items):
    return ''.join(json.dumps(i) + '\n' for i in items)


class Classification(unittest.TestCase):
    def test_a_refused_reservation_is_budget_policy_not_a_model_failure(self):
        refused = lines({'type': 'gateway-request-intent'}, {'type': 'provider-reserved'}, {'type': 'gateway-request-intent'})
        with tempfile.TemporaryDirectory() as tmp:
            rows = [row(0, 'prime', 't0', 0.0, status='error'), row(1, 'aljure', 't0', 1.0),
                    row(2, 'prime', 't1', 0.75), row(3, 'aljure', 't1', 0.0, status='error'),
                    row(4, 'aljure', 't2', 0.0, status='error'), row(5, 'prime', 't2', 0.0, status='timeout'),
                    row(6, 'prime', 't3', 0.0, status='error', failure='DockerNotReady')]
            run = write_run(tmp, rows, arm_files={
                0: {'gateway/events.jsonl': refused}, 2: {'gateway/events.jsonl': refused},
                3: {'agent/result.json': json.dumps({'result': {'error': 'Global provider budget exhausted'}})},
                4: {'agent/result.json': json.dumps({'result': {'error': 'Command response rejected; no correction permitted'}})}})
            got = {r['task']['sequence_index']: r['failure'] for r in p.receipts(run)}
        self.assertEqual((got[0]['class'], got[0]['code']), ('budget-policy', 'reservation-refused'))
        self.assertEqual(got[1]['class'], 'none')
        # Completed despite a refused call: scored, kept, flagged.
        self.assertEqual((got[2]['class'], got[2]['degraded']), ('none', True))
        self.assertEqual(got[3]['class'], 'budget-policy')
        self.assertEqual((got[4]['class'], got[4]['code']), ('harness-contract', 'command-rejected'))
        self.assertEqual((got[5]['class'], got[5]['code']), ('model', 'wall-time-limit'))
        self.assertEqual((got[6]['class'], got[6]['code']), ('infrastructure', 'DockerNotReady'))

    def test_every_planned_arm_has_a_receipt_with_the_required_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = [row(0, 'aljure', 't0', 1.0)]
            sequence = [{'index': 0, 'suite': 's', 'task_id': 't0', 'trial': 0, 'harness': 'aljure', 'position': 1},
                        {'index': 1, 'suite': 's', 'task_id': 't0', 'trial': 0, 'harness': 'prime', 'position': 2}]
            usage = lines({'status': 'complete', 'input_tokens': 10, 'cache_read_input_tokens': 200, 'cache_creation_input_tokens': 90})
            got = p.receipts(write_run(tmp, rows, sequence, {0: {'gateway/usage.jsonl': usage}}))
        self.assertEqual(len(got), 2)
        for section in ('configuration', 'versions', 'task', 'outcome', 'cost', 'latency_ms', 'tools', 'retries', 'context', 'failure'):
            self.assertIn(section, got[0])
        self.assertEqual(got[0]['context']['peak_input_tokens'], 300)
        self.assertEqual(got[0]['context']['peak_fraction'], 0.3)
        self.assertEqual((got[1]['outcome']['status'], got[1]['failure']['class']), ('not-attempted', 'infrastructure'))


class Statistics(unittest.TestCase):
    def test_a_nonsignificant_difference_is_not_equivalence(self):
        wide = [1, -1, 0, 0, 1, -1, 0, 0, 0, 0]
        result = p.tost(wide, 0.05)
        self.assertAlmostEqual(result['mean'], 0.0)
        self.assertFalse(result['equivalent'])
        self.assertGreater(result['p_tost'], 0.05)

    def test_tight_differences_inside_the_margin_are_equivalent_and_outside_are_not(self):
        self.assertTrue(p.tost([0.01, -0.01] * 50, 0.05)['equivalent'])
        self.assertFalse(p.tost([0.09, 0.11] * 50, 0.05)['equivalent'])
        self.assertIsNone(p.tost([0.0], 0.05))

    def test_sample_size_grows_as_the_margin_shrinks_and_as_the_true_difference_nears_it(self):
        base = p.contexts_needed(0.324, 0.05, 0.8)
        self.assertEqual(base, 360)
        self.assertEqual(p.contexts_needed(0.324, 0.10, 0.8), 90)
        self.assertGreater(p.contexts_needed(0.324, 0.05, 0.9), base)
        self.assertGreater(p.contexts_needed(0.324, 0.05, 0.8, true_difference=0.02), base)
        self.assertIsNone(p.contexts_needed(0.324, 0.05, 0.8, true_difference=0.05))

    def test_sensitivity_removes_the_whole_pair_and_the_primary_keeps_it_as_zero(self):
        refused = lines({'type': 'gateway-request-intent'})
        with tempfile.TemporaryDirectory() as tmp:
            rows = []
            for n in range(6):
                rows += [row(2 * n, 'aljure', f't{n}', 1.0), row(2 * n + 1, 'prime', f't{n}', 1.0)]
            rows[1] = row(1, 'prime', 't0', 0.0, status='error')
            report = p.analyze(write_run(tmp, rows, arm_files={1: {'gateway/events.jsonl': refused}}))
        primary, sensitivity = report['primary_all_arms_failures_scored_zero'], report['sensitivity_infrastructure_and_budget_pairs_excluded']
        self.assertEqual(primary['contexts'], 6)
        self.assertAlmostEqual(primary['estimate'], 1 / 6)
        self.assertEqual((sensitivity['contexts'], sensitivity['excluded_tasks']), (5, 1))
        self.assertAlmostEqual(sensitivity['estimate'], 0.0)
        self.assertEqual(report['failure_taxonomy']['prime:budget-policy:reservation-refused'], 1)

    def test_power_projection_prices_the_plan_and_its_reservation_ceiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, index = [], 0
            for n in range(10):
                for harness, score in (('aljure', float(n % 2)), ('prime', float(n % 3 == 0))):
                    rows.append(row(index, harness, f't{n}', score))
                    index += 1
            for harness in ('aljure', 'prime'):
                rows.append(row(index, harness, 't0', 1.0, trial=1))
                index += 1
            out = p.power(write_run(tmp, rows), concurrency=1)
        first = out['table'][0]
        self.assertAlmostEqual(out['cost_per_pair_usd'], 0.07)
        self.assertEqual(first['arms'], 2 * (first['contexts'] + round(0.2 * first['contexts'])))
        self.assertAlmostEqual(first['required_ceiling_usd'], round(first['high_usd'] + out['per_arm_cap_usd'], 2), places=2)


class PilotCampaign(unittest.TestCase):
    def test_the_p1_pilot_config_admits_four_concurrent_calls_under_its_ceiling(self):
        from benchmark import headtohead as h, paired
        spec = h.CAMPAIGNS['v9-pilot-p1']
        config = json.loads((h.ROOT / spec['config']).read_text())
        paired.validate_config(config)
        h.check_reservation_policy(config)
        self.assertEqual(h.admitted_concurrency(config), 4)
        self.assertLess(config['usd_per_arm'], spec['max_spend_usd'])
        self.assertEqual(spec['repeat_fraction'], 1.0)
        self.assertIn('longbench-pro-dev', h.COST_PRIOR)


if __name__ == '__main__':
    unittest.main()
