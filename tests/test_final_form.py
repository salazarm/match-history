import unittest

from match_history.replay.replay_augment_trackers import _final_form_grants


def activation(t, effect, entity=41, suffix=b"owner"):
    mark = bytes.fromhex(("1c65837e", "0bfdae40")[effect])
    return (1, 4, t, 311, entity, bytes(13 + effect) + mark + suffix)


class FinalFormTests(unittest.TestCase):
    def grants(self, events, picks=(1238,)):
        roster = [(2, 1, 0, opcode, entity, b"") for opcode in (83, 967) for entity in (40, 41)]
        return _final_form_grants(roster + events, [8, 3], {3: picks})

    def test_reports_first_activation_once_for_footer_owner(self):
        events = [activation(t, i) for t in (410, 490) for i in range(2)]
        self.assertEqual(
            self.grants(events),
            [
                {
                    "participantId": 3,
                    "grantingAugmentId": 1238,
                    "augmentId": 1344,
                    "firstObservedAt": 410,
                }
            ],
        )
        for picks in [(1344,), (1238, 1344), (1238, 317), ()]:
            self.assertEqual(self.grants(events, picks), [])

    def test_rejects_unpaired_or_mismatched_effects(self):
        for other in [
            activation(410, 0),
            activation(411, 1),
            activation(410, 1, 40),
            activation(410, 1, suffix=b"other"),
        ]:
            self.assertEqual(self.grants([activation(410, 0), other]), [])
