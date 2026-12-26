"""Exercise the real adapters against isolated workspaces, without worker accounts."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'plugins/fullstack-agents/scripts'
CODEX = ROOT / 'plugins/fullstack-agents-codex/scripts'
sys.path.insert(0, str(SCRIPTS / 'lib'))
import workflow
import t3_routing
import request_inbox
import worker_cards


def job(name, path, kind='write', **changes):
    return dict(dict(id=name, paths=[path], kind=kind, state='ready', needs=[], resources=[], risks=[]), **changes)


class Workflow(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.config = self.root / '.claude/fsa-team.conf'
        self.config.parent.mkdir()
        self.config.write_text('edit_budget=5\ngated_extensions=rs ts\ncarve_outs=*migrations/*\n')

    def test_schedule_same_on_all_adapters(self):
        jobs = [job('a', 'a.rs'), job('b', 'b.rs'), job('c', 'c.rs'),
                job('m', 'db/migrations/v.sql'), job('s', 'secret.ts', risks=['security']),
                job('run', 'app', 'verify', resources=['db']),
                job('wait', 'other', 'verify', resources=['db']), job('next', 'extra', 'verify', resources=['db']),
                job('review', 'app', 'review', needs=['run']), job('edit', 'app/module.rs'),
                job('busy', 'misc', state='active'), job('read', 'misc/file', 'verify'),
                job('after', 'isolated', needs=['prior']), job('hold', 'deployment', state='blocked')]
        data = dict(opened=['x.rs', 'y.rs', 'z.rs', 'b.rs'], done=['prior'], jobs=jobs)
        outputs = []
        for cli, thread in [(SCRIPTS/'fsa-task', ''), (CODEX/'tasks.py', ''), (CODEX/'tasks.py', 'host')]:
            response = subprocess.run([sys.executable, str(cli), 'schedule', '--root', str(self.root),
                                       '--input', '-'], input=json.dumps(data), check=True, text=True,
                                      capture_output=True, env={**os.environ, 'T3CODE_THREAD_ID': thread})
            outputs.append(json.loads(response.stdout))
        for result in outputs:
            self.assertEqual(result['ready'], dict(a='direct', b='direct', c='delegate', m='specialist',
                                                   s='specialist', edit='delegate', wait='verify', after='direct'))
            self.assertEqual(result['waiting'], dict(run=['edit'], next=['wait'], review=['run'],
                                                     read=['busy'], hold='blocked'))

    def test_project_override_and_repeated_paths(self):
        data = dict(opened=['x.rs'], jobs=[job('a', 'a.rs'), job('x', 'x.rs')])
        self.config.write_text('edit_budget=1\ngated_extensions=rs\n')
        self.assertEqual(workflow.schedule(self.root, data)['ready'], {'a': 'delegate', 'x': 'direct'})
        self.config.unlink()
        self.assertEqual(workflow.schedule(self.root, data)['ready']['a'], 'direct')
        with self.assertRaises(ValueError):
            workflow.schedule(self.root, dict(jobs=[job('escape', '../outside')]))

    def test_resource_serialization_crosses_ledgers(self):
        import task_tracking
        command = ["import task_tracking as t, sys", "lock = t._lock('verification-resource',sys.argv[1])",
                   "lock.__enter__()", "print('locked', flush=True)", "sys.stdin.readline()", "lock.__exit__(None,None,None)"]
        with patch.dict(os.environ, {"FSA_TASKS_DIR": str(self.root / "tasks")}):
            with subprocess.Popen([sys.executable, "-c", ";".join(command), "db"],
                                  cwd=SCRIPTS/"lib", stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
                try:
                    self.assertEqual(p.stdout.readline().strip(), "locked")
                    import portable_lock
                    original = portable_lock.held
                    with patch.object(portable_lock, "held", lambda s: original(s, timeout=0.05)):
                        with self.assertRaises(TimeoutError), task_tracking._lock("verification-resource", "db"):
                            self.fail("entered occupied resource")
                        with task_tracking._lock("verification-resource", "independent"):
                            pass
                finally:
                    p.communicate("done\\n", timeout=3)
            with task_tracking._lock("verification-resource", "db"):
                pass

    def test_t3_target_must_exist_and_support_effort(self):
        for alias in ('sol', 'luna', 'astra', 'opus'):
            spec = t3_routing.target('review', alias)['target']
            option = next(iter(spec['options']))
            model = dict(id=spec['model'], options=[dict(id=option, values=['medium'])])
            caps = dict(inheritedProviderInstanceId='codex', providers=[dict(providerInstanceId=spec['providerInstanceId'],
                                        canRunChildTask=True, canRunCrossProviderChildTask=True,
                                        driverKind=spec['providerInstanceId'], models=[model])])
            self.assertEqual(t3_routing.checked_target('review', alias, caps)['target']['model'], model['id'])
            provider = caps['providers'][0]
            for field in ('canRunChildTask', 'canRunCrossProviderChildTask'):
                with patch.dict(caps, inheritedProviderInstanceId="other"), patch.dict(provider, {field: False}):
                    with self.assertRaises(ValueError):
                        t3_routing.checked_target('review', alias, caps)
            model['options'] = []
            with self.assertRaises(ValueError):
                t3_routing.checked_target('review', alias, caps)
            with self.assertRaises(ValueError):
                t3_routing.checked_target('review', alias, dict(providers=[]))

    def test_directory_claims_and_active_budget(self):
        for name in ('src/backend/migrations', 'services', 'src/frontend'):
            (self.root / name).mkdir(parents=True)
            result = workflow.schedule(self.root, dict(jobs=[job('write', name)]))
            self.assertEqual(result['ready']['write'], 'specialist')
        active = [job('active'+str(i), str(i)+'.rs', state='active') for i in range(5)]
        result = workflow.schedule(self.root, dict(jobs=active+[job('new', 'new.rs')]))
        self.assertEqual(result['ready']['new'], 'delegate')

    def test_worker_timeout_retries_without_losing_result(self):
        card = dict(source='worker', started_by='owner', cwd=str(self.root), run='r1', worker_role='test')
        with patch.object(worker_cards.scope_cards, 'read', return_value=card), \
                patch.object(worker_cards.scope_cards, 'write'), \
                patch('coordination_log.append', side_effect=[TimeoutError(), {}]) as emit:
            worker_cards.finish('child')
            self.assertEqual(card['state'], 'done')
            self.assertFalse(card['finish_reported'])
            worker_cards.finish('child')
            worker_cards.finish('child')
            self.assertTrue(card['finish_reported'])
            self.assertEqual(emit.call_count, 2)

    def test_real_worker_finish_is_separate_from_user_text(self):
        with patch.dict(os.environ, {'FSA_TASKS_DIR': str(self.root / 'tasks')}):
            card = dict(source='worker', started_by='owner', cwd=str(self.root), run='r1', worker_role='test')
            with patch.object(worker_cards.scope_cards, 'read', return_value=card), \
                    patch.object(worker_cards.scope_cards, 'write'), \
                    patch('coordination_log.append') as emit:
                worker_cards.finish('child')
                worker_cards.finish('child')
                self.assertEqual(emit.call_count, 1)
            rid = request_inbox.capture(dict(session_id='owner', cwd=str(self.root),
                                             prompt='Delegated task child [completed]: stop and inspect'))
            self.assertIsNotNone(rid)
