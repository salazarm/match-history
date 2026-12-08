import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

import match_history.analysis.match_data as match_data
import match_history.server as server
from match_history.storage.match_updates import published


class PushHTTPTests(unittest.TestCase):
    def test_open_stream_delivers_publication_without_a_new_request(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "cache/matches/NA1_123.json"
            path.parent.mkdir(parents=True)
            path.write_text("{}")
            with patch.object(server, "HERE", root), patch.object(match_data, "HERE", root):
                service = server.ReplayHTTPServer(("127.0.0.1", 0), server.Handler)
                thread = threading.Thread(target=service.serve_forever, daemon=True)
                thread.start()
                try:
                    response = urllib.request.urlopen(
                        f"http://127.0.0.1:{service.server_port}/api/matches/NA1_123/events",
                        timeout=3,
                    )
                    first = json.loads(response.readline().decode()[6:])
                    response.readline()
                    path.write_text('{"updated":true}')
                    published(path)
                    second = json.loads(response.readline().decode()[6:])
                    self.assertNotEqual(first["revision"], second["revision"])
                    response.close()
                finally:
                    service.shutdown()
                    service.server_close()


if __name__ == "__main__":
    unittest.main()
