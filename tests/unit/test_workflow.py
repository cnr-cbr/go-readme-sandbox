from __future__ import annotations

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
ACTION_PATH = ROOT / "action.yml"
TEMPLATE_PATH = ROOT / "templates" / "readme-go.yml"
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
FULL_SHA = re.compile(r"[0-9a-f]{40}\Z")


def block(document: str, heading: str, indent: int = 0) -> str:
    lines = document.splitlines()
    prefix = " " * indent + heading
    try:
        start = lines.index(prefix)
    except ValueError as error:
        raise AssertionError(f"missing YAML heading: {prefix}") from error
    selected: list[str] = []
    for line in lines[start + 1 :]:
        if line and len(line) - len(line.lstrip()) <= indent:
            break
        selected.append(line)
    return "\n".join(selected)


def child_keys(document: str, heading: str) -> set[str]:
    content = block(document, heading)
    return {
        match.group(1)
        for line in content.splitlines()
        if (
            match := re.fullmatch(
                r"  ([A-Za-z0-9_-]+):(?:.*)",
                line,
            )
        )
    }


def action_references(document: str) -> tuple[str, ...]:
    return tuple(
        line.strip().removeprefix("uses: ").split("@", 1)[1].split()[0]
        for line in document.splitlines()
        if line.strip().startswith("uses: ")
    )


class ActionMetadataContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.action = ACTION_PATH.read_text(encoding="utf-8")

    def test_public_inputs_and_outputs_are_exact(self) -> None:
        self.assertEqual(
            child_keys(self.action, "inputs:"),
            {
                "github-token",
                "operation",
                "game-id",
                "board-size",
                "komi",
                "confirm-color",
            },
        )
        self.assertEqual(
            child_keys(self.action, "outputs:"),
            {"outcome", "code", "revision", "commit-sha"},
        )

    def test_internal_actions_use_full_reviewed_commit_shas(self) -> None:
        references = action_references(self.action)

        self.assertEqual(len(references), 2)
        self.assertTrue(all(FULL_SHA.fullmatch(ref) for ref in references))
        self.assertIn(
            "11bd71901bbe5b1630ceea73d27597364c9af683",
            references,
        )
        self.assertIn(
            "a26af69be951a213d495a4c3e4e4022e16d87065",
            references,
        )

    def test_shell_receives_inputs_only_through_environment(self) -> None:
        run_step = block(self.action, "run: |", indent=6)

        self.assertNotIn("${{ inputs.", run_step)
        self.assertNotIn("${{ github.event.issue", run_step)
        self.assertNotIn("title", run_step.lower())
        self.assertNotIn("body", run_step.lower())
        self.assertIn("readme_go.github_action", run_step)

    def test_checkout_tracks_the_event_default_branch(self) -> None:
        self.assertIn(
            "ref: ${{ github.event.repository.default_branch }}",
            self.action,
        )
        self.assertIn("fetch-depth: 0", self.action)


class StarterWorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.workflow = TEMPLATE_PATH.read_text(encoding="utf-8")

    def test_triggers_route_only_opened_issues_and_owner_dispatch(self) -> None:
        self.assertEqual(
            child_keys(self.workflow, "on:"),
            {"issues", "workflow_dispatch"},
        )
        self.assertIn("types: [opened]", self.workflow)
        self.assertNotIn("pull_request", self.workflow)
        self.assertNotIn("issue_comment", self.workflow)
        self.assertIn(
            "github.event_name == 'issues' && 'play'",
            self.workflow,
        )

    def test_permissions_are_exactly_the_two_required_writes(self) -> None:
        permissions = block(self.workflow, "permissions:")
        entries = {
            tuple(part.strip() for part in line.split(":", 1))
            for line in permissions.splitlines()
            if line.strip()
        }

        self.assertEqual(
            entries,
            {("contents", "write"), ("issues", "write")},
        )

    def test_concurrency_is_static_queued_and_never_cancelled(self) -> None:
        concurrency = block(self.workflow, "concurrency:")

        self.assertIn("group: readme-go", concurrency)
        self.assertNotIn("${{", concurrency)
        self.assertIn("queue: max", concurrency)
        self.assertIn("cancel-in-progress: false", concurrency)

    def test_consumer_reference_is_an_explicit_release_sha_sentinel(
        self,
    ) -> None:
        references = action_references(self.workflow)

        self.assertEqual(
            references,
            ("FULL_RELEASE_COMMIT_SHA",),
        )
        self.assertNotIn("@main", self.workflow)
        self.assertNotIn("@production", self.workflow)
        self.assertNotIn("@v1", self.workflow)

    def test_workflow_never_interpolates_issue_content_into_shell(self) -> None:
        self.assertNotIn("run:", self.workflow)
        self.assertNotIn("github.event.issue.title", self.workflow)
        self.assertNotIn("github.event.issue.body", self.workflow)


class CiWorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.workflow = CI_PATH.read_text(encoding="utf-8")

    def test_ci_is_read_only_and_runs_assets_and_default_suite(self) -> None:
        permissions = block(self.workflow, "permissions:")

        self.assertEqual(permissions.strip(), "contents: read")
        self.assertIn(
            "python scripts/generate_assets.py --check",
            self.workflow,
        )
        self.assertIn(
            "python -m unittest discover -v",
            self.workflow,
        )
        self.assertIn("ACTIONLINT_VERSION: 1.7.12", self.workflow)
        self.assertIn(
            "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8",
            self.workflow,
        )
        self.assertIn("sha256sum --check", self.workflow)

    def test_ci_action_dependencies_are_full_commit_shas(self) -> None:
        references = action_references(self.workflow)

        self.assertEqual(len(references), 2)
        self.assertTrue(all(FULL_SHA.fullmatch(ref) for ref in references))


class PublicationSecurityContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = (
            ROOT / "src" / "readme_go" / "github_action.py"
        ).read_text(encoding="utf-8")

    def test_git_publication_has_no_history_rewrite_options(self) -> None:
        self.assertNotIn("force", self.source.lower())
        self.assertIn(
            'self._run("push", "origin", f"HEAD:{branch}")',
            self.source,
        )

    def test_event_payload_is_loaded_from_github_event_path(self) -> None:
        self.assertIn('"GITHUB_EVENT_PATH"', self.source)
        self.assertIn("_read_event(inputs.event_path)", self.source)
        self.assertNotIn("github.event.issue", self.source)

    def test_expected_path_guards_cover_state_readme_and_archives(self) -> None:
        for expected in (
            "README_PATH",
            "STATE_PATH",
            "game/archive/",
            "changed_path_mismatch",
            "staged_path_mismatch",
        ):
            self.assertIn(expected, self.source)


if __name__ == "__main__":
    unittest.main()
