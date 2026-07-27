from __future__ import annotations

import json
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class GitHubApiError(RuntimeError):
    pass


OpenUrl = Callable[..., object]


class GitHubClient:
    def __init__(
        self,
        *,
        api_url: str,
        repository: str,
        token: str,
        opener: OpenUrl = urlopen,
    ) -> None:
        if not api_url.startswith("https://"):
            raise GitHubApiError("invalid_api_url")
        if not token:
            raise GitHubApiError("missing_token")
        parts = repository.split("/")
        if len(parts) != 2 or not all(parts):
            raise GitHubApiError("invalid_repository")
        self._api_url = api_url.rstrip("/")
        self._repository_path = "/".join(quote(part, safe="") for part in parts)
        self._token = token
        self._opener = opener

    def _request(
        self,
        method: str,
        path: str,
        document: dict[str, object] | None = None,
    ) -> object:
        data = None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if document is not None:
            data = json.dumps(
                document,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(
            self._api_url + path,
            data=data,
            headers=headers,
            method=method,
        )
        try:
            response = self._opener(request, timeout=30)
            with response:
                payload = response.read(MAX_RESPONSE_BYTES + 1)
        except (HTTPError, URLError, OSError) as error:
            raise GitHubApiError("github_api_request_failed") from error
        if len(payload) > MAX_RESPONSE_BYTES:
            raise GitHubApiError("github_api_response_too_large")
        if not payload:
            return None
        try:
            return json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise GitHubApiError("invalid_github_api_response") from error

    def _issue_path(self, issue_number: int) -> str:
        if (
            not isinstance(issue_number, int)
            or isinstance(issue_number, bool)
            or issue_number <= 0
        ):
            raise GitHubApiError("invalid_issue_number")
        return (
            f"/repos/{self._repository_path}/issues/{issue_number}"
        )

    def has_comment_marker(
        self,
        issue_number: int,
        marker: str,
    ) -> bool:
        issue_path = self._issue_path(issue_number)
        for page in range(1, 4):
            response = self._request(
                "GET",
                f"{issue_path}/comments?per_page=100&page={page}",
            )
            if not isinstance(response, list):
                raise GitHubApiError("invalid_comment_list")
            for comment in response:
                if (
                    isinstance(comment, dict)
                    and isinstance(comment.get("body"), str)
                    and isinstance(comment.get("user"), dict)
                    and comment["user"].get("login")
                    == "github-actions[bot]"
                    and marker in comment["body"]
                ):
                    return True
            if len(response) < 100:
                return False
        raise GitHubApiError("comment_scan_limit_exceeded")

    def post_comment(self, issue_number: int, body: str) -> None:
        if not isinstance(body, str) or not body:
            raise GitHubApiError("invalid_comment")
        self._request(
            "POST",
            self._issue_path(issue_number) + "/comments",
            {"body": body},
        )

    def close_issue(self, issue_number: int) -> None:
        self._request(
            "PATCH",
            self._issue_path(issue_number),
            {"state": "closed"},
        )
