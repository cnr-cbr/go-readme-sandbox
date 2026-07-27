from __future__ import annotations

import json
import unittest

from readme_go.github_api import GitHubApiError, GitHubClient


class Response:
    def __init__(self, document: object) -> None:
        self.payload = json.dumps(document).encode("utf-8")

    def __enter__(self) -> Response:
        return self

    def __exit__(self, *arguments: object) -> None:
        return None

    def read(self, limit: int) -> bytes:
        return self.payload[:limit]


class RecordingOpener:
    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.requests: list[object] = []

    def __call__(self, request: object, *, timeout: int) -> Response:
        self.requests.append(request)
        return Response(self.responses.pop(0))


class GitHubClientTests(unittest.TestCase):
    def test_comment_marker_scan_comment_and_close_use_json_api(self) -> None:
        opener = RecordingOpener(
            [
                [
                    {
                        "body": "result\n<!-- marker -->",
                        "user": {"login": "github-actions[bot]"},
                    }
                ],
                {"id": 1},
                {"state": "closed"},
            ]
        )
        client = GitHubClient(
            api_url="https://api.github.test",
            repository="owner/repository",
            token="secret-token",
            opener=opener,
        )

        self.assertTrue(client.has_comment_marker(17, "<!-- marker -->"))
        client.post_comment(17, "fixed result")
        client.close_issue(17)

        first, second, third = opener.requests
        self.assertEqual(first.get_method(), "GET")
        self.assertEqual(second.get_method(), "POST")
        self.assertEqual(third.get_method(), "PATCH")
        self.assertEqual(
            first.full_url,
            "https://api.github.test/repos/owner/repository/"
            "issues/17/comments?per_page=100&page=1",
        )
        self.assertEqual(
            first.get_header("Authorization"),
            "Bearer secret-token",
        )
        self.assertEqual(
            json.loads(second.data),
            {"body": "fixed result"},
        )
        self.assertEqual(
            json.loads(third.data),
            {"state": "closed"},
        )
        self.assertNotIn("secret-token", first.full_url)

    def test_absent_marker_stops_at_short_page(self) -> None:
        opener = RecordingOpener(
            [
                [
                    {
                        "body": "another comment",
                        "user": {"login": "github-actions[bot]"},
                    },
                    {
                        "body": "<!-- marker -->",
                        "user": {"login": "untrusted-user"},
                    },
                ]
            ]
        )
        client = GitHubClient(
            api_url="https://api.github.test",
            repository="owner/repository",
            token="token",
            opener=opener,
        )

        self.assertFalse(client.has_comment_marker(2, "<!-- marker -->"))
        self.assertEqual(len(opener.requests), 1)

    def test_invalid_client_inputs_are_rejected(self) -> None:
        for arguments in (
            {
                "api_url": "file:///tmp/api",
                "repository": "owner/repository",
                "token": "token",
            },
            {
                "api_url": "https://api.github.test",
                "repository": "invalid",
                "token": "token",
            },
            {
                "api_url": "https://api.github.test",
                "repository": "owner/repository",
                "token": "",
            },
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaises(GitHubApiError):
                    GitHubClient(**arguments)


if __name__ == "__main__":
    unittest.main()
