import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from library import ReplayLibrary,_atomic_json,publish_match
from test_library import write_replay

class MatchPublicationTests(unittest.TestCase):
    def test_new_replay_import_caches_and_renders_recorded_counter_values(self):
        from render import render_match
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);replays=root/'replays';write_replay(replays/'NA1-123.rofl')
            recorded={'schema':'league-augment-trackers/v1','status':'available','players':[{'participantId':1,'augments':[{'augmentId':1048,'metrics':[{'label':'Damage Dealt to Champions','value':0,'unit':'damage','scope':'champions','lastObservedAt':20}]}]}]}
            with patch('replay_augment_trackers.extract_replay_augment_trackers',return_value=recorded)as extract:
                library=ReplayLibrary(root/'output',[replays]);library.refresh()
                extract.assert_called_once()
            path=root/'output/cache/matches/NA1_123.json';stored=json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(stored['analysis']['augmentTrackers']['players'][0]['augments'][0]['metrics'][0]['value'],0)
            html=root/'match.html';render_match(stored,html)
            markup=html.read_text(encoding='utf-8');payload=markup.split('<script id="dataset" type="application/json">',1)[1].split('</script>',1)[0]
            self.assertEqual(json.loads(payload)['augmentTrackers'],stored['analysis']['augmentTrackers'])

    def test_generic_json_writer_cannot_publish_incomplete_match_payloads(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'match.json'
            with self.assertRaisesRegex(ValueError,'publish_match'):
                _atomic_json(path,{'schema':'league-match/v1'})
            self.assertFalse(path.exists())

    def test_published_match_contains_current_analysis_and_shared_presentation(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);replays=root/'replays';write_replay(replays/'NA1-123.rofl')
            library=ReplayLibrary(root/'output',[replays]);library.refresh()
            path=root/'output/cache/matches/NA1_123.json'
            document=json.loads(path.read_text(encoding='utf-8'))
            document.pop('ui');document.pop('analysis')
            document['summary']['selfParticipantId']=1
            publish_match(path,document)
            stored=json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(stored['analysis']['ks']['status'],'unavailable')
            self.assertTrue(stored['ui']['header']['subtitle'].startswith('VICTORY'))
            self.assertEqual(stored['ui']['summary']['teams'][0]['players'][0]['kdaLabel'],'3/1/5')
