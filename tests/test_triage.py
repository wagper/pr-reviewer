import pytest

from pr_reviewer.config import BUILT_IN_HIGH_RISK, load_settings
from pr_reviewer.diff import WHOLE_DIFF, NumberedFile, ShownLines
from pr_reviewer.schema import FileClass, Tier
from pr_reviewer.triage import FULL_REVIEW_LINES, classify, next_to_drop, triage

HIGH_RISK = FileClass.HIGH_RISK
INSTRUCTIONS = FileClass.INSTRUCTIONS_AND_AUTOMATION
DECISION = FileClass.DECISION_DOCUMENT
CODE = FileClass.CODE
DOCUMENT = FileClass.DOCUMENT
GENERATED = FileClass.GENERATED


def file(
    path: str, changed: int = 0, old_path: str | None = None, size: int = 0
) -> NumberedFile:
    return NumberedFile(
        path=path,
        text="x" * size,
        lines=ShownLines(frozenset(), frozenset()),
        changed=changed,
        old_path=old_path,
    )


def tier_of(*files: NumberedFile):
    return triage(files, BUILT_IN_HIGH_RISK)


class TestClassify:
    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("src/auth/views.py", HIGH_RISK),
            ("app/OAuth2Client.java", HIGH_RISK),
            ("src/flask/sessions.py", HIGH_RISK),
            ("deploy/.env.production", HIGH_RISK),
            ("certs/server.pem", HIGH_RISK),
            ("AGENTS.md", INSTRUCTIONS),
            ("packages/web/AGENTS.md", INSTRUCTIONS),
            (".github/workflows/ci.yml", INSTRUCTIONS),
            (".github/CODEOWNERS", INSTRUCTIONS),
            (".cursor/rules/style.mdc", INSTRUCTIONS),
            ("pyproject.toml", INSTRUCTIONS),
            ("requirements/dev.txt", INSTRUCTIONS),
            ("deploy/Dockerfile.prod", INSTRUCTIONS),
            ("plugins/review/skills/triage/SKILL.md", INSTRUCTIONS),
            ("pr-reviewer.toml", INSTRUCTIONS),
            ("docs/adr/0001-record-decisions.md", DECISION),
            ("docs/ADRs/adr-0002-ai-code-review-system.md", DECISION),
            ("api/openapi.yaml", DECISION),
            ("README.md", DOCUMENT),
            ("docs/guide.rst", DOCUMENT),
            ("LICENSE", DOCUMENT),
            ("uv.lock", GENERATED),
            ("web/package-lock.json", GENERATED),
            ("static/app.min.js", GENERATED),
            ("api/user_pb2.py", GENERATED),
            ("src/app.py", CODE),
            ("assets/logo.png", CODE),
        ],
    )
    def test_classes(self, path, expected):
        assert classify(path, BUILT_IN_HIGH_RISK) is expected

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("docs/adr/0003-auth-tokens.md", HIGH_RISK),  # and a decision document
            ("src/auth/token_pb2.py", HIGH_RISK),  # and generated
            ("CLAUDE.md", INSTRUCTIONS),  # and a document
            ("docs/runbook.md", DECISION),  # and a document
        ],
    )
    def test_a_file_that_fits_two_classes_gets_the_stricter_one(self, path, expected):
        assert classify(path, BUILT_IN_HIGH_RISK) is expected

    @pytest.mark.parametrize(
        "path",
        ["src/license/check.py", "src/changes.py", "readme.py", "src/uv.lock/x.py"],
    )
    def test_classes_that_reduce_review_go_by_the_file_name_only(self, path):
        assert classify(path, ()) is CODE

    @pytest.mark.parametrize(
        ("pattern", "path", "matches"),
        [
            ("payments/*", "payments/charge.py", True),
            ("payments/*", "payments/stripe/client.py", True),
            ("payments/*", "src/payments/charge.py", False),
            ("payments/*", "docs/payments.md", False),
            ("payments", "src/payments/charge.py", True),
            ("payments/", "src/payments/charge.py", True),
            ("src/billing", "src/billing/invoice.py", True),
            ("**/billing/**", "billing/invoice.py", True),
            ("**/billing/**", "src/billing/invoice.py", True),
            ("src/**/charge.py", "src/charge.py", True),
            ("*.sql", "db/schema/001.sql", True),
            ("Payments/*", "payments/charge.py", True),
            # Unlike .gitignore, a leading "/" doesn't anchor: it errs toward
            # matching.
            ("/payments", "src/payments/charge.py", True),
        ],
    )
    def test_configured_high_risk_patterns(self, pattern, path, matches):
        assert (classify(path, [pattern]) is HIGH_RISK) is matches


class TestTriage:
    def test_a_lockfile_only_change_is_skipped_with_a_reason(self):
        result = tier_of(file("uv.lock", 300), file("web/package-lock.json", 900))

        assert result.tier is Tier.SKIP
        assert result.reasons == ["only generated files and lockfiles changed"]

    def test_a_small_code_change_gets_a_light_review(self):
        result = tier_of(file("src/app.py", FULL_REVIEW_LINES - 1))

        assert result.tier is Tier.LIGHT
        assert result.reasons == [
            f"{FULL_REVIEW_LINES - 1} changed lines of code; "
            f"fewer than {FULL_REVIEW_LINES} get a light review"
        ]

    def test_a_tie_with_the_size_limit_gets_the_higher_tier(self):
        assert tier_of(file("src/app.py", FULL_REVIEW_LINES)).tier is Tier.FULL

    def test_code_lines_add_up_across_files(self):
        half = FULL_REVIEW_LINES // 2
        files = (file("a.py", half), file("b.py", FULL_REVIEW_LINES - half))

        assert tier_of(*files).tier is Tier.FULL

    def test_documents_and_generated_files_do_not_count_toward_size(self):
        files = (file("README.md", 5000), file("uv.lock", 5000), file("app.py", 3))

        assert tier_of(*files).tier is Tier.LIGHT

    def test_documents_alone_get_a_light_review(self):
        result = tier_of(file("README.md", 400), file("uv.lock", 10))

        assert result.tier is Tier.LIGHT
        assert result.reasons == ["only documents and generated files changed"]

    @pytest.mark.parametrize(
        "path",
        [
            "src/auth/login.py",
            "AGENTS.md",
            ".github/workflows/release.yml",
            "docs/adr/0004-queues.md",
        ],
    )
    def test_one_file_that_needs_a_full_review_is_enough(self, path):
        result = tier_of(file("src/app.py", 1), file(path, 1), file("uv.lock", 1))

        assert result.tier is Tier.FULL

    @pytest.mark.parametrize("path", ["src/auth/login.py", "AGENTS.md"])
    def test_auth_and_agent_instructions_keep_a_full_review_with_a_config_list(
        self, tmp_path, path
    ):
        config = tmp_path / "pr-reviewer.toml"
        config.write_text('high_risk_paths = ["payments/*"]')
        settings = load_settings(config, {})

        assert triage([file(path, 1)], settings.high_risk_paths).tier is Tier.FULL

    def test_reasons_name_the_files_by_class(self):
        result = tier_of(
            file("src/auth/login.py", 2), file("AGENTS.md", 1), file("app.py", 60)
        )

        assert result.reasons == [
            "high-risk: src/auth/login.py",
            "instructions and automation: AGENTS.md",
            f"60 changed lines of code; {FULL_REVIEW_LINES} or more get a full review",
        ]

    def test_long_lists_of_files_are_shortened(self):
        [reason] = tier_of(*(file(f"auth/m{i}.py") for i in range(8))).reasons

        assert reason == (
            "high-risk: auth/m0.py, auth/m1.py, auth/m2.py, auth/m3.py, auth/m4.py, "
            "and 3 more"
        )

    def test_a_file_moved_out_of_a_high_risk_folder_keeps_its_review(self):
        moved = file("src/helpers.py", 2, old_path="src/auth/helpers.py")

        result = tier_of(moved)

        assert result.tier is Tier.FULL
        assert result.classes == {"src/helpers.py": HIGH_RISK}

    def test_a_diff_that_does_not_name_its_files_gets_a_full_review(self):
        result = tier_of(file(WHOLE_DIFF, 2))

        assert result.tier is Tier.FULL
        assert "doesn't name its files" in result.reasons[0]

    def test_records_the_class_of_every_file(self):
        result = tier_of(file("uv.lock"), file("src/app.py", 1))

        assert result.classes == {"uv.lock": GENERATED, "src/app.py": CODE}


class TestNextToDrop:
    def drop_all(self, files: list[NumberedFile]) -> list[str]:
        classes = triage(files, BUILT_IN_HIGH_RISK).classes
        order = []
        while files:
            dropped = next_to_drop(files, classes)
            files.remove(dropped)
            order.append(dropped.path)
        return order

    def test_drops_low_risk_files_first_even_when_high_risk_ones_are_larger(self):
        files = [
            file("src/auth/login.py", size=900),
            file("docs/adr/0001.md", size=700),
            file("src/app.py", size=500),
            file("README.md", size=100),
        ]

        assert self.drop_all(files) == [
            "README.md", "src/app.py", "docs/adr/0001.md", "src/auth/login.py"
        ]

    def test_drops_the_largest_file_of_a_class_first(self):
        files = [file("a.py", size=10), file("b.py", size=30), file("c.py", size=20)]

        assert self.drop_all(files) == ["b.py", "c.py", "a.py"]
