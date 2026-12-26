"""Ollama requests are intercepted before a socket can be opened."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import worker


class LocalOnlyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.photo = root / "sample.jpg"
        Image.new("RGB", (30, 30), "green").save(self.photo)
        data = patch.object(worker, "DATA", root / "project")
        data.start()
        self.addCleanup(data.stop)
        connection = patch("worker.http.client.HTTPConnection")
        self.connection = connection.start()
        self.addCleanup(connection.stop)
        self.response = self.connection.return_value.getresponse.return_value
        self.response.status = 200

    def test_remote_or_missing_metadata_blocks_photo_requests(self):
        for info in ({"model_info": {"type": "x"}, "remote_model": "remote"},
                     {"model_info": {"type": "x"}, "remote_host": "remote"}, {}):
            for operation in (lambda: worker.test_prompt(self.photo, "model", "Rate"),
                              lambda: worker.compare_month([self.photo, self.photo], "model")):
                with self.subTest(info=info, operation=operation):
                    self.connection.reset_mock()
                    self.response.read.return_value = json.dumps(info).encode()
                    with self.assertRaises(RuntimeError):
                        operation()
                    self.connection.assert_called_once_with("127.0.0.1", 11434, timeout=15)
                    request = self.connection.return_value.request
                    self.assertEqual(request.call_count, 1)
                    self.assertEqual(request.call_args.args[1], "/api/show")
                    self.assertEqual(json.loads(request.call_args.args[2]), {"model": "model"})

    def test_prompt_test_uses_loopback_for_metadata_and_scoring(self):
        result = {"score": 8, "description": "Green", "reason": "Clear"}
        self.response.read.side_effect = [
            b'{"model_info":{"type":"local"}}',
            json.dumps({"message": {"content": json.dumps(result)}}).encode(),
        ]
        self.assertEqual(worker.test_prompt(self.photo, "model", "Rate"), (8, "Green", "Clear"))
        self.assertEqual([call.args[:2] for call in self.connection.call_args_list],
                         [("127.0.0.1", 11434)] * 2)
        requests = self.connection.return_value.request.call_args_list
        self.assertEqual([call.args[1] for call in requests], ["/api/show", "/api/chat"])
        self.assertTrue(json.loads(requests[1].args[2])["messages"][0]["images"])
