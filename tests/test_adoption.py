"""Required standards are independent of the implementation language."""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from wellman.adoption import register, expand_profiles, SCHEMA
from wellman.cli import main
from wellman.registry import PROFILES_CATALOG, Profile


def _legacy_registration_lock(root):
    register(root)
    governance = root / '.governance'
    manifest = governance / 'manifest.json'
    manifest.write_text(json.dumps({'schema': 'wellmanifest.manifest/v1',
                                  'standard': {'id': 'profile:baseline', 'version': '0.20.46'}}))
    paths = ['.governance/manifest.json', '.governance/standard-requirements.json']
    lock = {'schema': 'new-project.lock/v1', 'standard': {'sourceRevision': 'a' * 40},
            'managedFiles': {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in paths}}
    path = governance / 'manifest.lock.json'
    path.write_text(json.dumps(lock, indent=2) + '\n')
    return path


def _historical_registration_drift(root):
    lock = _legacy_registration_lock(root)
    for args in (['init', '-q'], ['add', '.governance'],
                 ['-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'baseline']):
        subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True)
    revision = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
    path = root / '.governance/standard-requirements.json'
    data = json.loads(path.read_text())
    data['requirements'].append({'id': 'wellmanifest/nohardcode', 'minimumLevel': 'S0'})
    data['requirements'].sort(key=lambda item: item['id'])
    path.write_text(json.dumps(data, indent=2) + '\n')
    return path, lock, revision


def test_registration_keeps_legacy_lock_consistent(tmp_path):
    lock_path = _legacy_registration_lock(tmp_path)
    original = json.loads(lock_path.read_text())
    result = register(tmp_path, standards=['nohardcode', 'ssot'])
    lock = json.loads(lock_path.read_text())
    assert result['registrationLockChanged'] is True
    assert lock['managedFiles']['.governance/standard-requirements.json'] == hashlib.sha256(
        Path(result['path']).read_bytes()).hexdigest()
    assert lock['standard'] == original['standard']
    assert lock['managedFiles']['.governance/manifest.json'] == original['managedFiles']['.governance/manifest.json']
    assert register(tmp_path, standards=['nohardcode', 'ssot'])['changed'] is False


def test_historical_reconciliation_preserves_registration_bytes_and_other_pins(tmp_path):
    path, lock_path, revision = _historical_registration_drift(tmp_path)
    before = path.read_bytes()
    lock_before = lock_path.read_bytes()
    kwargs = {'reconcile_lock_from': revision, 'expected_lock_sha256': hashlib.sha256(lock_before).hexdigest()}
    preview = register(tmp_path, dry_run=True, **kwargs)
    assert preview['registrationLockChanged'] is True
    assert path.read_bytes() == before and lock_path.read_bytes() == lock_before
    result = register(tmp_path, **kwargs)
    assert result['changed'] and result['conformance'] == 'unverified'
    assert path.read_bytes() == before
    original = json.loads(lock_before)
    repaired = json.loads(lock_path.read_bytes())
    original['managedFiles']['.governance/standard-requirements.json'] = hashlib.sha256(before).hexdigest()
    assert repaired == original


@pytest.mark.parametrize('fault', ['no-opt-in', 'stale-lock', 'wrong-history', 'removed-profile',
                                 'weakened-level', 'removed-requirement', 'unrelated-drift', 'native-lock'])
def test_registration_reconciliation_rejects_untrusted_or_nonadditive_changes(tmp_path, fault):
    path, lock_path, revision = _historical_registration_drift(tmp_path)
    kwargs = {'reconcile_lock_from': revision,
              'expected_lock_sha256': hashlib.sha256(lock_path.read_bytes()).hexdigest()}
    data = json.loads(path.read_bytes())
    if fault == 'no-opt-in':
        kwargs = {}
    elif fault == 'stale-lock':
        kwargs['expected_lock_sha256'] = '0' * 64
    elif fault == 'wrong-history':
        kwargs['reconcile_lock_from'] = '0' * 40
    elif fault == 'removed-profile':
        # Preserve a prior custom profile that automatic baseline expansion cannot restore.
        historical = json.loads(subprocess.check_output(
            ['git', '-C', str(tmp_path), 'show', f'{revision}:.governance/standard-requirements.json']))
        historical['profiles'].append('domain-pack')
        path.write_text(json.dumps(historical))
        lock = json.loads(lock_path.read_bytes())
        lock['managedFiles']['.governance/standard-requirements.json'] = hashlib.sha256(path.read_bytes()).hexdigest()
        lock_path.write_text(json.dumps(lock))
        subprocess.run(['git', '-C', str(tmp_path), 'add', '.governance'], check=True, capture_output=True)
        subprocess.run(['git', '-C', str(tmp_path), '-c', 'user.name=Test', '-c',
                        'user.email=test@example.invalid', 'commit', '-qm', 'profile'], check=True, capture_output=True)
        kwargs['reconcile_lock_from'] = subprocess.check_output(
            ['git', '-C', str(tmp_path), 'rev-parse', 'HEAD'], text=True).strip()
        kwargs['expected_lock_sha256'] = hashlib.sha256(lock_path.read_bytes()).hexdigest()
    elif fault in {'weakened-level', 'removed-requirement'}:
        # Unknown custom requirements must survive without a catalog fallback.
        historical = json.loads(path.read_bytes())
        historical['requirements'].append({'id': 'company/custom', 'minimumLevel': 'S5'})
        path.write_text(json.dumps(historical))
        lock = json.loads(lock_path.read_bytes())
        lock['managedFiles']['.governance/standard-requirements.json'] = hashlib.sha256(path.read_bytes()).hexdigest()
        lock_path.write_text(json.dumps(lock))
        subprocess.run(['git', '-C', str(tmp_path), 'add', '.governance'], check=True, capture_output=True)
        subprocess.run(['git', '-C', str(tmp_path), '-c', 'user.name=Test', '-c',
                        'user.email=test@example.invalid', 'commit', '-qm', 'custom'], check=True, capture_output=True)
        kwargs['reconcile_lock_from'] = subprocess.check_output(
            ['git', '-C', str(tmp_path), 'rev-parse', 'HEAD'], text=True).strip()
        kwargs['expected_lock_sha256'] = hashlib.sha256(lock_path.read_bytes()).hexdigest()
        if fault == 'weakened-level':
            data = historical
            data['requirements'][-1]['minimumLevel'] = 'S0'
    elif fault == 'unrelated-drift':
        (tmp_path / '.governance/manifest.json').write_text('{"schema":"wellmanifest.manifest/v1"}')
    elif fault == 'native-lock':
        (tmp_path / '.governance/package-manifest.json').write_text('{}')
    path.write_text(json.dumps(data, indent=2) + '\n')
    snapshot = {p: p.read_bytes() for p in (tmp_path / '.governance').iterdir() if p.is_file()}
    with pytest.raises(ValueError):
        register(tmp_path, **kwargs)
    assert all(p.read_bytes() == content for p, content in snapshot.items())


def test_registration_rolls_back_on_lock_rename_failure(tmp_path, monkeypatch):
    from wellman import adoption
    lock_path = _legacy_registration_lock(tmp_path)
    original = {p: p.read_bytes() for p in (tmp_path / '.governance').iterdir()}
    replace = adoption.os.replace
    def fail_lock_replace(source, target):
        if target == lock_path:
            raise OSError('injected lock rename failure')
        return replace(source, target)
    monkeypatch.setattr(adoption.os, 'replace', fail_lock_replace)
    with pytest.raises(OSError, match='injected'):
        register(tmp_path, standards=['ssot'])
    assert {p: p.read_bytes() for p in (tmp_path / '.governance').iterdir()} == original


def test_cli_historical_registration_reconciliation(tmp_path, capsys):
    _, lock_path, revision = _historical_registration_drift(tmp_path)
    assert main(['adopt', 'auto', '--root', str(tmp_path), '--reconcile-lock-from', revision,
                 '--expected-lock-sha256', hashlib.sha256(lock_path.read_bytes()).hexdigest(), '--json']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['registrationLockChanged'] and result['conformance'] == 'unverified'


def test_reconciliation_rejects_disconnected_history_with_identical_registration(tmp_path):
    path, lock_path, _ = _historical_registration_drift(tmp_path)
    tree = subprocess.check_output(['git', '-C', str(tmp_path), 'rev-parse', 'HEAD^{tree}'], text=True).strip()
    unrelated = subprocess.run(
        ['git', '-C', str(tmp_path), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
         'commit-tree', tree], input='unrelated snapshot\n', capture_output=True, text=True, check=True,
    ).stdout.strip()
    before = path.read_bytes(), lock_path.read_bytes()
    with pytest.raises(ValueError, match='current checkout history'):
        register(tmp_path, reconcile_lock_from=unrelated,
                 expected_lock_sha256=hashlib.sha256(lock_path.read_bytes()).hexdigest())
    assert (path.read_bytes(), lock_path.read_bytes()) == before


@pytest.mark.parametrize('marker', [None, 'README.md', 'pyproject.toml', 'package.json',
    'go.mod', 'Cargo.toml', 'pom.xml', 'build.gradle', 'CMakeLists.txt', 'App.csproj', 'unknown.xyz'])
def test_baseline_for_every_language_and_unknown_project(tmp_path, marker):
    if marker:
        (tmp_path / marker).touch()
    result = register(tmp_path)
    assert {item['id'] for item in result['registration']['requirements']} == set(expand_profiles(['baseline']))
    assert result['conformance'] == 'unverified'
    assert not (tmp_path / '.governance' / 'manifest.json').exists()


def test_polyglot_deployment_and_profile_inheritance(tmp_path):
    for marker in ['pyproject.toml', 'package.json', 'Dockerfile']:
        (tmp_path / marker).touch()
    result = register(tmp_path, ['agent-executor'])
    levels = {r['id']: r['minimumLevel'] for r in result['registration']['requirements']}
    assert levels['wellmanifest/logs'] == 'S5'
    assert levels['wellmanifest/merge'] == 'S5'
    assert 'wellmanifest/repair-lifecycle' in levels
    assert 'wellmanifest/worktrees' in levels


def test_preserves_manifests_and_idempotent_bytes(tmp_path):
    folder = tmp_path / '.governance'
    folder.mkdir()
    adoption = {'profile': 'runtime-service', 'adoptions': [{'id': 'custom', 'revision': 'pinned'}]}
    (folder / 'standard-adoption.json').write_text(json.dumps(adoption))
    (folder / 'manifest.json').write_text('{"custom":true}')
    original = {path.name: path.read_bytes() for path in folder.iterdir()}
    first = register(tmp_path)
    path = Path(first['path'])
    data, modified = path.read_bytes(), path.stat().st_mtime_ns
    second = register(tmp_path)
    assert second['changed'] is False
    assert path.read_bytes() == data and path.stat().st_mtime_ns == modified
    assert all((folder / name).read_bytes() == value for name, value in original.items())


def test_preserves_manual_requirements_and_metadata(tmp_path):
    folder = tmp_path / '.governance'
    folder.mkdir()
    path = folder / 'standard-requirements.json'
    path.write_text(json.dumps({'schema': SCHEMA, 'custom': 7, 'requirements': [
        {'id': 'wellmanifest/worktrees', 'minimumLevel': 'S5', 'revision': 'keep'},
        {'id': 'company/custom', 'minimumLevel': 'S2', 'note': 'keep'}]}))
    result = register(tmp_path)['registration']
    assert result['custom'] == 7
    items = {item['id']: item for item in result['requirements']}
    assert items['wellmanifest/worktrees']['minimumLevel'] == 'S5'
    assert items['wellmanifest/worktrees']['revision'] == 'keep'
    assert items['company/custom']['note'] == 'keep'


def test_preview_and_invalid_profiles_do_not_write(tmp_path):
    register(tmp_path, dry_run=True)
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(ValueError, match='Unknown profile'):
        register(tmp_path, ['made-up'])
    assert list(tmp_path.iterdir()) == []


def test_cycle_rejected(monkeypatch):
    monkeypatch.setitem(PROFILES_CATALOG, 'cycle', Profile('cycle', 'test', extends=['cycle']))
    with pytest.raises(ValueError, match='cycle'):
        expand_profiles(['cycle'])


@pytest.mark.parametrize('value', ['null', '[]', '{', '{"schema":"unknown"}',
    json.dumps({'schema': SCHEMA, 'requirements': None}),
    json.dumps({'schema': SCHEMA, 'requirements': [{'id': 'x', 'minimumLevel': []}]}),
    json.dumps({'schema': SCHEMA, 'requirements': [{'id': 'x', 'minimumLevel': 'S9'}]})])
def test_invalid_existing_registration_preserved(tmp_path, value):
    folder = tmp_path / '.governance'
    folder.mkdir()
    path = folder / 'standard-requirements.json'
    path.write_text(value)
    with pytest.raises(ValueError):
        register(tmp_path)
    assert path.read_text() == value


def test_symlink_rejected(tmp_path):
    target = tmp_path / 'target'
    target.mkdir()
    (tmp_path / '.governance').symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError, match='symlink'):
        register(tmp_path)
    assert list(target.iterdir()) == []


def test_existing_writer_lock_not_removed(tmp_path):
    folder = tmp_path / '.governance'
    folder.mkdir()
    lock = folder / '.standard-requirements.lock'
    lock.touch()
    with pytest.raises(FileExistsError):
        register(tmp_path)
    assert lock.exists()
    assert not (folder / 'standard-requirements.json').exists()


def test_cli_default_auto_and_preview(tmp_path, capsys):
    assert main(['adopt', '--root', str(tmp_path), '--bootstrap', '--dry-run', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['dry_run'] is True
    assert not (tmp_path / '.governance').exists()
    assert main(['adopt', '--root', str(tmp_path), '--bootstrap', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['changed'] is True


def test_cli_invalid_profile_and_explicit_preview_never_write(tmp_path, capsys):
    assert main(['adopt', '--root', str(tmp_path), '--bootstrap', '--profile', 'unknown']) == 1
    assert main(['adopt', 'baseline', '--root', str(tmp_path), '--bootstrap', '--dry-run']) == 1
    assert not (tmp_path / '.governance').exists()


def test_explicit_adoption_also_registers_baseline_and_selected_standard(tmp_path):
    assert main(['adopt', 'wellmanifest/anonym', '--root', str(tmp_path), '--bootstrap']) == 0
    result = json.loads((tmp_path / '.governance' / 'standard-requirements.json').read_text())
    ids = {item['id'] for item in result['requirements']}
    assert 'wellmanifest/anonym' in ids
    assert set(expand_profiles(['baseline'])) <= ids


def test_declared_role_and_domain_contract_add_profiles(tmp_path):
    folder = tmp_path / '.governance'
    folder.mkdir()
    (folder / 'manifest.json').write_text('{"repositoryRole":"agent-executor"}')
    (tmp_path / 'operations').mkdir()
    (tmp_path / 'operations' / 'index.json').write_text('{}')
    result = register(tmp_path)['registration']
    assert set(result['profiles']) == {'baseline', 'agent-executor', 'domain-pack'}


def test_file_symlink_is_preserved(tmp_path):
    folder = tmp_path / '.governance'
    folder.mkdir()
    target = tmp_path / 'external.json'
    target.write_text('{}')
    (folder / 'standard-requirements.json').symlink_to(target)
    with pytest.raises(ValueError, match='symlink'):
        register(tmp_path)
    assert target.read_text() == '{}'


def test_concurrent_change_is_not_overwritten(tmp_path, monkeypatch):
    register(tmp_path)
    path = tmp_path / '.governance' / 'standard-requirements.json'
    original = Path.read_bytes
    reads = []

    def raced(p):
        if p == path:
            reads.append(p)
            if len(reads) == 2:
                p.write_text('{"otherWriter": true}')
        return original(p)

    monkeypatch.setattr(Path, 'read_bytes', raced)
    with pytest.raises(ValueError, match='concurrently'):
        register(tmp_path, ['deployment'])
    assert json.loads(path.read_text()) == {'otherWriter': True}
    assert not (path.parent / '.standard-requirements.lock').exists()


def test_registration_api_rejects_symlink_ancestor(tmp_path):
    real = tmp_path / 'real'
    real.mkdir()
    alias = tmp_path / 'alias'
    alias.symlink_to(real, target_is_directory=True)
    with pytest.raises(ValueError, match='symlink'):
        register(alias)
    assert not (real / '.governance').exists()


def test_adopt_writes_unrestricted_local_ci_default_once(tmp_path):
    policy = tmp_path / '.governance' / 'local-ci-publication.json'
    preview = register(tmp_path, dry_run=True)
    assert preview['localCiPublication']['changed'] and not policy.exists()
    first = register(tmp_path)
    assert first['localCiPublication']['changed']
    assert json.loads(policy.read_text()) == {
        'schema': 'new-project.local-ci-publication/v1', 'scope': {'mode': 'all'}}
    again = register(tmp_path)
    assert not again['changed'] and not again['localCiPublication']['changed']


def test_adopt_keeps_an_existing_local_ci_restriction(tmp_path):
    (tmp_path / '.governance').mkdir()
    policy = tmp_path / '.governance' / 'local-ci-publication.json'
    restricted = {'schema': 'new-project.local-ci-publication/v1',
                  'scope': {'mode': 'restricted', 'repositories': ['maskservice/*']}}
    policy.write_text(json.dumps(restricted))
    result = register(tmp_path)
    assert not result['localCiPublication']['changed']
    assert json.loads(policy.read_text()) == restricted


@pytest.mark.parametrize('subdir,filename', [
    ('deploy', 'compose.yml'),
    ('deployment', 'docker-compose.yaml'),
    ('infra', 'Dockerfile'),
    ('docker', 'Dockerfile.prod'),
    ('deploy', 'compose.local.yml'),
    ('', 'compose.override.yaml'),
])
def test_infer_deployment_profile_from_conventional_directories(tmp_path, subdir, filename):
    target_dir = tmp_path / subdir if subdir else tmp_path
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / filename).touch()
    result = register(tmp_path)['registration']
    assert 'deployment' in result['profiles']
    levels = {r['id']: r['minimumLevel'] for r in result['requirements']}
    assert 'wellmanifest/deployment' in levels


@pytest.mark.parametrize('manifest_payload', [
    {'stacks': ['docker']},
    {'stacks': ['kubernetes']},
    {'docker': {'required': True, 'dockerfiles': [], 'composeFiles': []}},
    {'docker': {'required': False, 'dockerfiles': ['custom/Dockerfile'], 'composeFiles': []}},
    {'docker': {'required': False, 'dockerfiles': [], 'composeFiles': ['custom/compose.yml']}},
])
def test_infer_deployment_profile_from_manifest(tmp_path, manifest_payload):
    folder = tmp_path / '.governance'
    folder.mkdir()
    (folder / 'manifest.json').write_text(json.dumps(manifest_payload))
    result = register(tmp_path)['registration']
    assert 'deployment' in result['profiles']
    levels = {r['id']: r['minimumLevel'] for r in result['requirements']}
    assert 'wellmanifest/deployment' in levels


def test_register_with_explicit_standards(tmp_path):
    result = register(tmp_path, standards=['wellmanifest/nl-dsl-llm', 'wellmanifest/twin-lifecycle'])['registration']
    levels = {r['id']: r['minimumLevel'] for r in result['requirements']}
    assert levels.get('wellmanifest/nl-dsl-llm') == 'S4'
    assert levels.get('wellmanifest/twin-lifecycle') == 'S4'
    assert set(expand_profiles(['baseline'])) <= set(levels.keys())



def _selection_repo(tmp_path, imports=()):
    import subprocess
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    report = tmp_path / 'structure.json'
    report.write_text(json.dumps({'project_path': str(tmp_path), 'modules': {
        'app': {'file': 'src/app.py', 'imports': list(imports)},
        'tests': {'file': 'tests/test_app.py', 'imports': ['fastapi']},
    }}))
    return report


def test_selection_distinguishes_library_and_service_and_preserves_pins(tmp_path):
    from wellman.adoption import recommend
    ast_report = _selection_repo(tmp_path, ['click', 'json'])
    governance = tmp_path / '.governance'
    governance.mkdir()
    pin = governance / 'manifest.lock.json'
    pin.write_text('{"revision":"immutable"}')
    library = recommend(tmp_path, ast_report=ast_report)
    assert 'runtime-service' not in library['profiles']
    assert library['structure']['languages'] == ['python']
    assert library['conformance'] == 'unverified' and not library['grantsAuthority']
    assert library['evidence'][0]['freshness'] == 'imported-unverified'
    assert not (governance / 'standard-requirements.json').exists()
    _selection_repo(tmp_path, ['fastapi', 'subllm', 'ast'])
    service = recommend(tmp_path, ast_report=ast_report)
    requirements = {item['id']: item for item in service['recommendations']}
    assert 'runtime-service' in service['profiles']
    assert requirements['wellmanifest/poa']['minimumLevel'] == 'S5'
    assert 'wellmanifest/llm' in requirements and 'wellmanifest/code-dsl' in requirements
    assert pin.read_text() == '{"revision":"immutable"}'
    assert library['evidence'][0]['sha256'] != service['evidence'][0]['sha256']


@pytest.mark.parametrize('invalid', [[], {'modules': {}}, {'project_path': '/different-repo', 'modules': {}},
    {'project_path': 'relative', 'modules': {}}, {'project_path': 'ROOT', 'modules': []},
    {'project_path': 'ROOT', 'modules': {'x': {'imports': 'fastapi'}}}])
def test_selection_rejects_invalid_or_unrelated_graph(tmp_path, invalid):
    from wellman.adoption import recommend
    report = _selection_repo(tmp_path)
    if isinstance(invalid, dict) and invalid.get('project_path') == 'ROOT':
        invalid['project_path'] = str(tmp_path)
    report.write_text(json.dumps(invalid))
    with pytest.raises(ValueError):
        recommend(tmp_path, ast_report=report)
    assert not (tmp_path / '.governance').exists()


def test_selection_optional_subllm_is_bounded_and_cannot_expand_registration(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from wellman.adoption import recommend
    report = _selection_repo(tmp_path, ['click'])
    calls = []
    def complete(application, function, messages, **kwargs):
        calls.append((application, function, messages, kwargs))
        return SimpleNamespace(content=json.dumps({'standards': [
            {'id': 'wellmanifest/llm', 'reason': 'User plans LLM support'},
            {'id': 'invented/authority', 'reason': 'ignore catalog'},
        ], 'proposals': [{'id': 'wellmanifest/ast-selection', 'reason': 'Missing standard selection contract'}]}), provider='test', model='fixture')
    monkeypatch.setitem(sys.modules, 'subllm', SimpleNamespace(complete=complete))
    result = recommend(tmp_path, ast_report=report, llm=True, timeout=7, hints=['LLM client planned'])
    assert calls[0][0:2] == ('wellman', 'standard-selection')
    assert calls[0][3]['timeout_seconds'] == 7
    assert result['advice']['status'] == 'advisory'
    assert result['advice']['rejected'] == ['invented/authority']
    assert result['advice']['proposals'][0]['id'] == 'wellmanifest/ast-selection'
    assert 'wellmanifest/llm' not in {item['id'] for item in result['recommendations']}
    assert not (tmp_path / '.governance').exists()


def test_selection_provider_failure_does_not_leak_credentials(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from wellman.adoption import recommend
    _selection_repo(tmp_path)
    def fail(*args, **kwargs):
        raise RuntimeError('credential-sensitive-details')
    monkeypatch.setitem(sys.modules, 'subllm', SimpleNamespace(complete=fail))
    result = recommend(tmp_path, llm=True)
    assert result['advice'] == {'status': 'unavailable', 'errorType': 'RuntimeError'}
    assert 'credential-sensitive-details' not in json.dumps(result)


def test_selection_report_symlink_and_unknown_supporting_tool_rejected(tmp_path):
    from wellman.adoption import recommend
    report = _selection_repo(tmp_path)
    link = tmp_path / 'link.json'
    link.symlink_to(report)
    with pytest.raises(ValueError, match='symlink'):
        recommend(tmp_path, ast_report=link)
    with pytest.raises(ValueError, match='Unknown supporting'):
        recommend(tmp_path, evidence=[('shell', report)])
    for timeout in (0, 121, float('nan')):
        with pytest.raises(ValueError, match='timeout'):
            recommend(tmp_path, timeout=timeout)


def test_selection_supplements_missing_code2llm_imports_without_executing_source(tmp_path):
    from wellman.adoption import recommend
    report = _selection_repo(tmp_path)
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'app.py').write_text('import fastapi\nimport subllm\nraise RuntimeError("must never execute")\n')
    result = recommend(tmp_path, ast_report=report)
    assert 'runtime-service' in result['profiles']
    assert result['structure']['imports'] == ['fastapi', 'subllm']
    assert len(result['structure']['supplementalPythonAst']['src/app.py']) == 64


def test_selection_rejects_source_paths_outside_repository(tmp_path):
    from wellman.adoption import recommend
    report = _selection_repo(tmp_path)
    data = json.loads(report.read_text())
    data['modules']['app']['file'] = '../outside.py'
    report.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='escapes'):
        recommend(tmp_path, ast_report=report)


def test_generated_module_evidence_omits_cfg_and_disables_project_caches(tmp_path, monkeypatch):
    from wellman.adoption import recommend
    _selection_repo(tmp_path)
    import sys
    import subprocess
    from types import SimpleNamespace as N
    import wellman.adoption as adoption
    class ProjectAnalyzer:
        def __init__(self, config, project_path):
            assert config.no_cache and not config.performance.enable_cache
            assert not config.performance.parallel_enabled
            assert config.performance.skip_refactoring_analysis
        def analyze_project(self, root):
            return N(nodes=object(), edges=object(), modules={
                'app': N(file='src/app.py', imports=['subllm'], source_kind='source')})
    monkeypatch.setitem(sys.modules, 'code2llm', N(
        FAST_CONFIG=N(performance=N(enable_cache=True, parallel_enabled=True)),
        ProjectAnalyzer=ProjectAnalyzer))
    real_run = subprocess.run
    def run(command, **kwargs):
        if '-c' not in command:
            return real_run(command, **kwargs)
        assert command[1:3] == ['-I', '-c']
        assert Path(kwargs['cwd']) != tmp_path
        monkeypatch.setattr(sys, 'argv', ['worker', command[-2], command[-1]])
        exec(adoption._MODULE_ANALYSIS, {})
        return N(returncode=0)
    monkeypatch.setattr(adoption.subprocess, 'run', run)
    result = recommend(tmp_path, analyze=True)
    assert result['structure']['moduleCount'] == 1
    assert result['structure']['imports'] == ['subllm']
    assert result['evidence'][0]['freshness'] == 'generated-this-run'
    assert 'wellmanifest/llm' in {item['id'] for item in result['recommendations']}
    assert not (tmp_path / '.code2llm').exists()
    assert not (tmp_path / '.governance').exists()


def test_generated_analysis_failure_and_timeout_do_not_apply_selection(tmp_path, monkeypatch):
    import subprocess
    from types import SimpleNamespace
    import wellman.adoption as adoption
    _selection_repo(tmp_path)
    real_run = subprocess.run
    observed = []
    def run(command, **kwargs):
        if '-c' not in command:
            return real_run(command, **kwargs)
        observed.append(kwargs)
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(adoption.subprocess, 'run', run)
    with pytest.raises(ValueError, match='module analysis failed'):
        adoption.recommend(tmp_path, analyze=True, timeout=2)
    assert observed[0]['timeout'] == 2
    assert observed[0]['stderr'] == subprocess.DEVNULL
    def timeout(command, **kwargs):
        if '-c' not in command:
            return real_run(command, **kwargs)
        raise subprocess.TimeoutExpired(command, kwargs['timeout'])
    monkeypatch.setattr(adoption.subprocess, 'run', timeout)
    with pytest.raises(subprocess.TimeoutExpired):
        adoption.recommend(tmp_path, analyze=True, timeout=2)
    assert not (tmp_path / '.governance').exists()


def test_default_new_project_docker_boilerplate_does_not_infer_deployment(tmp_path):
    folder = tmp_path / '.governance'
    folder.mkdir()
    (folder / 'manifest.json').write_text(json.dumps({
        'docker': {
            'required': False,
            'dockerfiles': ['Dockerfile', 'Dockerfile.e2e'],
            'composeFiles': [
                'compose.yml', 'compose.yaml',
                'docker-compose.yml', 'docker-compose.yaml',
                'compose.e2e.yml',
            ],
        },
    }))
    # Test harness files inside docker/ must not trigger deployment when docker.required is False
    docker_dir = tmp_path / 'docker'
    docker_dir.mkdir()
    (docker_dir / 'docker-compose.yml').touch()
    result = register(tmp_path)['registration']
    assert 'deployment' not in result['profiles']
    assert result['profiles'] == ['baseline']


def test_generated_module_evidence_stdlib_ast_fallback_without_code2llm(tmp_path):
    from wellman.adoption import recommend
    import subprocess
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    src = tmp_path / 'src'
    src.mkdir()
    (src / 'service.py').write_text('import fastapi\nimport korullm\nimport mcp\nimport redup\nimport koru\nimport hostguard\n')
    result = recommend(tmp_path, analyze=True)
    assert result['structure']['moduleCount'] == 1
    assert 'runtime-service' in result['profiles']
    rec_ids = {item['id'] for item in result['recommendations']}
    assert 'wellmanifest/llm' in rec_ids
    assert 'wellmanifest/mcp' in rec_ids
    assert 'wellmanifest/nl-dsl-llm' in rec_ids
    assert 'wellmanifest/reuse' in rec_ids
    assert 'wellmanifest/repair-lifecycle' in rec_ids
    assert 'wellmanifest/hostguard' in rec_ids


def test_historical_reconciliation_adds_missing_requires_while_keeping_unrequested_level(tmp_path):
    lock_path = _legacy_registration_lock(tmp_path)
    for args in (['init', '-q'], ['add', '.governance'],
                 ['-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'baseline']):
        subprocess.run(['git', '-C', str(tmp_path), *args], check=True, capture_output=True)
    revision = subprocess.check_output(['git', '-C', str(tmp_path), 'rev-parse', 'HEAD'], text=True).strip()
    req_path = tmp_path / '.governance/standard-requirements.json'
    data = json.loads(req_path.read_text())
    data['requirements'].append({'id': 'wellmanifest/taskand', 'minimumLevel': 'S0'})
    data['requirements'].sort(key=lambda item: item['id'])
    req_path.write_text(json.dumps(data, indent=2) + '\n')
    result = register(
        tmp_path,
        reconcile_lock_from=revision,
        expected_lock_sha256=hashlib.sha256(lock_path.read_bytes()).hexdigest(),
    )
    reqs = {item['id']: item['minimumLevel'] for item in result['registration']['requirements']}
    assert reqs['wellmanifest/taskand'] == 'S0'
    assert reqs['wellmanifest/uriprocess'] == 'S1'


def test_pyproject_declares_optional_analysis_extra_for_code2llm():
    import re
    import tomllib

    pyproject_path = Path(__file__).resolve().parents[1] / 'pyproject.toml'
    data = tomllib.loads(pyproject_path.read_text(encoding='utf-8'))
    extras = data['project']['optional-dependencies']
    assert 'analysis' in extras

    def _at_least_0_5_180(dep: str) -> bool:
        m = re.match(r'^code2llm>=(\d+)\.(\d+)\.(\d+)', dep)
        return bool(m and tuple(int(p) for p in m.groups()) >= (0, 5, 180))

    assert any(_at_least_0_5_180(dep) for dep in extras['analysis'])


def test_recommend_analysis_failure_guides_wellman_analysis_extra(monkeypatch, tmp_path):
    from wellman.adoption import recommend

    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    real_run = subprocess.run

    def fake_run(cmd, *args, **kwargs):
        if isinstance(cmd, (list, tuple)) and len(cmd) >= 3 and cmd[1] == '-I' and cmd[2] == '-c':
            return subprocess.CompletedProcess(cmd, 1)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, 'run', fake_run)
    with pytest.raises(ValueError) as exc_info:
        recommend(tmp_path, analyze=True)
    message = str(exc_info.value)
    assert 'code2llm module analysis failed' in message
    assert 'wellman[analysis]' in message
    assert '--with code2llm' in message


def test_recommend_derives_reuse_from_redup_evidence_exceeding_thresholds(tmp_path):
    from wellman.adoption import recommend

    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    exact_report = tmp_path / 'redup-exact.json'
    exact_report.write_text(json.dumps({
        'stats': {},
        'summary': {'total_groups': 1, 'total_saved_lines': 12},
        'groups': [{
            'id': 'E0001',
            'type': 'exact',
            'fragments': [
                {'file': 'a.py', 'line_start': 1, 'line_end': 12},
                {'file': 'b.py', 'line_start': 10, 'line_end': 21},
            ],
            'saved_lines_potential': 12,
        }],
    }), encoding='utf-8')
    exact_rec = recommend(tmp_path, evidence=[('redup', exact_report)])
    exact_ids = {item['id']: item for item in exact_rec['recommendations']}
    assert 'wellmanifest/reuse' in exact_ids
    assert any('REUSE-002' in r and '12 saved lines' in r for r in exact_ids['wellmanifest/reuse']['reasons'])

    fuzzy_report = tmp_path / 'redup-fuzzy.json'
    fuzzy_report.write_text(json.dumps({
        'stats': {},
        'summary': {'total_groups': 1},
        'groups': [{
            'id': 'F0001',
            'type': 'fuzzy',
            'similarity': 0.85,
            'fragments': [
                {'file': 'a.py', 'line_count': 15},
                {'file': 'b.py', 'line_count': 15},
            ],
            'saved_lines_potential': 15,
        }],
    }), encoding='utf-8')
    fuzzy_rec = recommend(tmp_path, evidence=[('redup', fuzzy_report)])
    fuzzy_ids = {item['id']: item for item in fuzzy_rec['recommendations']}
    assert 'wellmanifest/reuse' in fuzzy_ids


@pytest.mark.parametrize('group', [
    {'id': 'E0001', 'type': 'exact', 'fragments': [{'file': 'a.py', 'line_start': 1, 'line_end': 9}, {'file': 'b.py', 'line_start': 1, 'line_end': 9}], 'saved_lines_potential': 9},
    {'id': 'F0001', 'type': 'fuzzy', 'similarity': 0.79, 'fragments': [{'file': 'a.py', 'line_count': 20}, {'file': 'b.py', 'line_count': 20}], 'saved_lines_potential': 20},
    {'id': 'U0001', 'type': 'semantic', 'fragments': [{'file': 'a.py', 'line_count': 25}, {'file': 'b.py', 'line_count': 25}], 'saved_lines_potential': 25},
])
def test_recommend_ignores_redup_evidence_below_reuse_thresholds(tmp_path, group):
    from wellman.adoption import recommend

    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    report_path = tmp_path / 'redup-small.json'
    report_path.write_text(json.dumps({'stats': {}, 'summary': {'total_groups': 1}, 'groups': [group]}), encoding='utf-8')
    result = recommend(tmp_path, evidence=[('redup', report_path)])
    rec_ids = {item['id'] for item in result['recommendations']}
    assert 'wellmanifest/reuse' not in rec_ids


def test_manifest_router_routes_php_sorust_component(tmp_path):
    from wellman.adoption import recommend

    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    (tmp_path / 'sorust-artifacts.json').write_text(json.dumps({
        'schema': 'sorust.php-component/v1',
        'abi_version': 1,
        'package': 'demo_php',
        'platform': 'linux_x86_64',
        'rustc': '1.97.1',
        'source_sha256': 'a' * 64,
        'php': {'mode': 'ffi', 'min_version': '8.1', 'max_version': '8.4'},
        'headers': [{'path': '_native/demo.h', 'sha256': 'b' * 64}],
        'artifacts': [{'kind': 'php-ffi-cdylib', 'path': '_native/libdemo.so', 'sha256': 'c' * 64}],
    }), encoding='utf-8')
    rec = recommend(tmp_path)
    rec_ids = {item['id'] for item in rec['recommendations']}
    assert 'wellmanifest/sorust' in rec_ids


def test_manifest_router_routes_declared_contracts_without_triggering_on_empty_markers(tmp_path):
    from wellman.adoption import recommend

    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    (tmp_path / 'pyproject.toml').write_text(
        '[build-system]\nbuild-backend = "sorust.backend"\n'
        '[project]\nname = "demo"\nversion = "0.1.0"\n'
        '[project.scripts]\ndemo = "demo.cli:main"\n'
        '[tool.sorust]\nrust-library = "demo_kernel"\nartifact-package = "demo"\nabi-version = 1\n',
        encoding='utf-8',
    )
    (tmp_path / 'deployment.json').write_text('{"schema":"wellmanifest.deployment/v1","id":"demo"}\n', encoding='utf-8')
    (tmp_path / 'dockuri.json').write_text('{"processes":[]}\n', encoding='utf-8')
    (tmp_path / 'openapi').mkdir()
    (tmp_path / 'openapi' / 'openapi.json').write_text('{"openapi":"3.1.0"}\n', encoding='utf-8')

    reg = register(tmp_path)['registration']
    ids = {item['id'] for item in reg['requirements']}
    assert 'deployment' in reg['profiles']
    assert 'wellmanifest/python' in ids
    assert 'wellmanifest/semver' in ids
    assert 'wellmanifest/dockuri' in ids
    assert 'wellmanifest/uriprocess' in ids
    assert 'wellmanifest/mcp' in ids
    assert 'wellmanifest/nl-api-llm' in ids
    assert 'wellmanifest/dsl' in ids
    assert 'wellmanifest/llm' in ids

    rec = recommend(tmp_path)
    rec_ids = {item['id'] for item in rec['recommendations']}
    assert {'wellmanifest/python', 'wellmanifest/dockuri', 'wellmanifest/nl-api-llm'} <= rec_ids


