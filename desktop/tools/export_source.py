"""Export source and release automation without private caches or research files."""
import importlib.util,json,pathlib,zipfile
ROOT=pathlib.Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('prepare_bundle',ROOT/'desktop/tools/prepare_bundle.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
files=set(module.public_files())
for name in ['README.md','MATCH_HISTORY_UX.md','THIRD_PARTY_NOTICES.md','.gitignore','.github/workflows/release.yml']:files.add(ROOT/name)
for name in ['package.json','pnpm-lock.yaml','pnpm-workspace.yaml','electron-builder.json','main.cjs','backend.cjs','runtime.cjs','diagnostics.cjs','protocol.cjs','protocol.test.cjs','backend.test.cjs','runtime.test.cjs','tools/prepare_bundle.py','tools/prepare_match_assets.py','tools/prepare_augment_assets.py','tools/prepare_augment_descriptions.py','tools/export_source.py','tools/verify_connection_queue.py']:files.add(ROOT/'desktop'/name)
for name in ['test_advanced_stats','test_match_details','test_augment_damage','test_replay_appearance','test_appearance_integration','test_postgame_capture','test_skin_art','test_diagnostics','test_atomic_cache','test_backend','test_cache_publication','test_client_history','test_damage_origin','test_damage_validation','test_incremental_imports','test_ks','test_library','test_spikes','test_transport','test_replay_acquisition']:files.add(ROOT/(name+'.py'))
files.add(ROOT/'desktop/tools/render_icon.cjs')
for name in ['ui/web_runtime.js','ui/native_runtime.rs','ui/generated/native_ui.rs','ui/requirements-verification.txt']:files.add(ROOT/name)
files.add(ROOT/'ui/generate.py')
files.add(ROOT/'ui/check_integration.py')
files.add(ROOT/'ui/shared_dom_assets.test.cjs')
files.add(ROOT/'ui/graph_line_style.test.cjs')
files.add(ROOT/'ui/match_live_refresh.test.cjs')
files.add(ROOT/'test_match_updates.py')
files.add(ROOT/'test_import_progress.py')
files.add(ROOT/'test_match_push_http.py')
files.add(ROOT/'ui/diagnostics.test.cjs')
files.add(ROOT/'ui/damage_timeline.test.cjs')
files.add(ROOT/'ui/match_overview_prepare.test.cjs')
files.add(ROOT/'ui/time_window.test.cjs')
files.add(ROOT/'ui/stats_window.test.cjs')
files.add(ROOT/'ui/match_overview_trackers.test.cjs')
files.add(ROOT/'test_augment_trackers.py')
files.add(ROOT/'test_replay_augment_trackers.py')
files.add(ROOT/'test_augment_tracker_metadata.py')
files.add(ROOT/'desktop/tools/prepare_augment_tracker_metadata.py')
files.add(ROOT/'fixtures/appearance-records-16.23.json')
files.add(ROOT/'fixtures/augment-tracker-packets-16.23.json')
output=ROOT.parent/'Match History/Match-History-0.4.24-source.zip';output.parent.mkdir(parents=True,exist_ok=True)
private_values=[str(pathlib.Path.home()).encode(),pathlib.Path.home().as_posix().encode()]
index=ROOT/'cache/index.json'
if index.exists():
 for row in json.loads(index.read_text(encoding='utf8'))['matches']:
  private_values.extend([row['matchId'].encode(),row['matchId'].replace('_','-').encode()])
  own=row['summary'].get('selfParticipantId')
  for person in row['summary']['participants']:
   if person['id']==own and len(person['summonerName'])>=5:private_values.append(person['summonerName'].encode())
for path in files:
 data=path.read_bytes()
 for private in private_values:
  if private in data:raise ValueError('Private identity in public source: '+str(path.relative_to(ROOT)))
with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED)as archive:
 for path in sorted(files):archive.write(path,'Match-History/'+path.relative_to(ROOT).as_posix())
print(f'Exported {len(files)} public source files: {output.name}')
