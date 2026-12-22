import pytest

from pr_reviewer.config import Settings, load_settings
from pr_reviewer.diff import WHOLE_DIFF, NumberedFile, ShownLines
from pr_reviewer.schema import FileClass, Tier
from pr_reviewer.triage import classify, matches, next_to_drop, triage

HIGH_RISK = FileClass.HIGH_RISK
INSTRUCTIONS = FileClass.INSTRUCTIONS_AND_AUTOMATION
DECISION = FileClass.DECISION_DOCUMENT
CODE = FileClass.CODE
DOCUMENT = FileClass.DOCUMENT
GENERATED = FileClass.GENERATED

BUILT_IN = Settings()
# The built-in lists plus lockfiles, as a repository's config would add them.
REPO = Settings(generated_paths=("uv.lock", "package-lock.json"))
LIMIT = REPO.full_review_lines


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
    return triage(files, REPO)


def write_config(tmp_path, text: str):
    path = tmp_path / "pr-reviewer.toml"
    path.write_text(text)
    return path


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
            (".github/copilot-instructions.md", INSTRUCTIONS),
            ("docs/CODEOWNERS", INSTRUCTIONS),
            (".cursor/rules/style.mdc", INSTRUCTIONS),
            ("plugins/review/skills/triage/SKILL.md", INSTRUCTIONS),
            ("pr-reviewer.toml", INSTRUCTIONS),
            ("docs/adr/0001-record-decisions.md", DECISION),
            ("docs/ADRs/adr-0002-ai-code-review-system.md", DECISION),
            ("rfcs/0042-async-io.md", DECISION),
            ("ops/runbooks/failover.md", DECISION),
            ("README.md", DOCUMENT),
            ("docs/guide.rst", DOCUMENT),
            ("src/app.py", CODE),
            ("assets/logo.png", CODE),
            ("LICENSE", CODE),
        ],
    )
    def test_built_in_classes(self, path, expected):
        assert classify(path, BUILT_IN) is expected

    @pytest.mark.parametrize(
        "path",
        [
            "pyproject.toml", "package.json", "go.mod", "Cargo.toml", "pom.xml",
            "Makefile", "Dockerfile", ".gitlab-ci.yml", "api/openapi.yaml",
            "uv.lock", "web/package-lock.json", "go.sum", "api/user_pb2.py",
            "static/app.min.js",
        ],
    )
    def test_nothing_that_belongs_to_one_language_or_tool_is_built_in(self, path):
        assert classify(path, BUILT_IN) is CODE

    def test_a_repository_config_gives_its_own_files_a_class(self, tmp_path):
        config = write_config(
            tmp_path,
            'automation_paths = ["pyproject.toml", "package.json", "Dockerfile"]\n'
            'decision_paths = ["api/openapi.yaml", "proto/"]\n'
            'generated_paths = ["uv.lock", "go.sum", "*_pb2.py", "/dist/"]\n',
        )
        settings = load_settings(config, {})

        assert {
            path: classify(path, settings)
            for path in [
                "pyproject.toml", "web/package.json", "Dockerfile",
                "api/openapi.yaml", "proto/user.proto", "uv.lock", "go.sum",
                "api/user_pb2.py", "dist/app.js", "src/dist/app.js",
            ]
        } == {
            "pyproject.toml": INSTRUCTIONS,
            "web/package.json": INSTRUCTIONS,
            "Dockerfile": INSTRUCTIONS,
            "api/openapi.yaml": DECISION,
            "proto/user.proto": DECISION,
            "uv.lock": GENERATED,
            "go.sum": GENERATED,
            "api/user_pb2.py": GENERATED,
            "dist/app.js": GENERATED,
            "src/dist/app.js": CODE,
        }

    def test_the_python_and_java_lists_classify_their_files(self, tmp_path):
        config = write_config(tmp_path, 'languages = ["python", "java"]')
        settings = load_settings(config, {})

        assert {
            path: classify(path, settings)
            for path in [
                "pyproject.toml", "requirements/dev.txt", "uv.lock", "api/user_pb2.py",
                "pom.xml", "service/build.gradle.kts",
                "gradle/wrapper/gradle-wrapper.jar", "service/gradle.lockfile",
                "src/main/java/com/shop/auth/LoginController.java",
                "src/main/java/com/shop/build/Cart.java", "src/shop/cart.py",
                "AGENTS.md",
            ]
        } == {
            "pyproject.toml": INSTRUCTIONS,
            "requirements/dev.txt": INSTRUCTIONS,
            "uv.lock": GENERATED,
            "api/user_pb2.py": GENERATED,
            "pom.xml": INSTRUCTIONS,
            "service/build.gradle.kts": INSTRUCTIONS,
            # It runs on every build, so it's reviewed, never skipped.
            "gradle/wrapper/gradle-wrapper.jar": INSTRUCTIONS,
            "service/gradle.lockfile": GENERATED,
            "src/main/java/com/shop/auth/LoginController.java": HIGH_RISK,
            # A package named build isn't build output.
            "src/main/java/com/shop/build/Cart.java": CODE,
            "src/shop/cart.py": CODE,
            "AGENTS.md": INSTRUCTIONS,
        }

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("docs/adr/0003-auth-tokens.md", HIGH_RISK),  # and a decision document
            ("src/auth/token_pb2.py", HIGH_RISK),  # and generated
            ("CLAUDE.md", INSTRUCTIONS),  # and a document
            ("docs/runbook.md", DECISION),  # and a document
            ("CHANGELOG.md", DOCUMENT),  # and generated
        ],
    )
    def test_a_file_that_fits_two_classes_gets_the_stricter_one(self, path, expected):
        settings = Settings(generated_paths=("*_pb2.py", "CHANGELOG.md"))

        assert classify(path, settings) is expected

    @pytest.mark.parametrize(
        "path", ["src/auth/login.py", "AGENTS.md", "docs/adr/0001.md", "README.md"]
    )
    def test_a_generated_list_that_matches_everything_hides_no_stricter_file(
        self, path
    ):
        assert classify(path, Settings(generated_paths=("*",))) is not GENERATED

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("notes.md/exploit.py", CODE),
            ("src/uv.lock/x.py", CODE),
            ("uv.lock", GENERATED),
            ("dist/app.js", GENERATED),
        ],
    )
    def test_lists_that_lower_review_match_folders_only_when_they_end_in_a_slash(
        self, path, expected
    ):
        settings = Settings(generated_paths=("uv.lock", "dist/"))

        assert classify(path, settings) is expected

    def test_a_diff_that_does_not_name_its_files_is_never_generated(self):
        assert classify(WHOLE_DIFF, Settings(generated_paths=("*",))) is CODE


class TestMatches:
    @pytest.mark.parametrize(
        ("pattern", "path", "expected"),
        [
            # Without a "/", any depth
            ("payments", "src/payments/charge.py", True),
            ("payments", "payments", True),
            ("*.sql", "db/schema/001.sql", True),
            # With one, from the root
            ("payments/*", "payments/charge.py", True),
            ("payments/*", "src/payments/charge.py", False),
            ("payments/*", "docs/payments.md", False),
            ("/payments", "payments/charge.py", True),
            ("/payments", "src/payments/charge.py", False),
            ("src/billing", "src/billing/invoice.py", True),
            # A matching folder covers everything in it
            ("payments/*", "payments/stripe/client.py", True),
            # "*" and "?" stay within one name, "**" spans folders
            ("src/*.py", "src/app.py", True),
            ("src/*.py", "src/api/app.py", False),
            ("src/**/*.py", "src/api/app.py", True),
            ("src/**/charge.py", "src/charge.py", True),
            ("**/billing/**", "billing/invoice.py", True),
            ("**/billing/**", "src/billing/invoice.py", True),
            ("billing/**", "billing", False),
            ("?.py", "a.py", True),
            ("?.py", "ab.py", False),
            # A trailing "/" means folders only
            ("payments/", "src/payments/charge.py", True),
            ("payments/", "payments", False),
            # Case is ignored
            ("Payments/*", "payments/charge.py", True),
            ("*.sql", "db/001.SQL", True),
        ],
    )
    def test_reads_patterns_like_gitignore(self, pattern, path, expected):
        assert matches(path, pattern) is expected

    @pytest.mark.parametrize(
        ("pattern", "path", "expected"),
        [
            ("*.md", "docs/notes.md", True),
            ("*.md", "notes.md/exploit.py", False),
            ("vendor", "vendor/lib/x.go", False),
            ("vendor/", "vendor/lib/x.go", True),
            ("/vendor/", "src/vendor/x.go", False),
        ],
    )
    def test_without_folders_only_a_trailing_slash_matches_a_folder(
        self, pattern, path, expected
    ):
        assert matches(path, pattern, folders=False) is expected


class TestTriage:
    def test_a_lockfile_only_change_is_skipped_with_a_reason(self):
        result = tier_of(file("uv.lock", 300), file("web/package-lock.json", 900))

        assert result.tier is Tier.SKIP
        assert result.reasons == ["only generated files and lockfiles changed"]

    def test_a_small_code_change_gets_a_light_review(self):
        result = tier_of(file("src/app.py", LIMIT - 1))

        assert result.tier is Tier.LIGHT
        assert result.reasons == [
            f"{LIMIT - 1} changed lines of code; fewer than {LIMIT} get a light review"
        ]

    def test_a_tie_with_the_size_limit_gets_the_higher_tier(self):
        assert tier_of(file("src/app.py", LIMIT)).tier is Tier.FULL

    def test_the_size_limit_comes_from_the_settings(self):
        result = triage([file("src/app.py", 10)], Settings(full_review_lines=10))

        assert result.tier is Tier.FULL
        assert result.reasons == [
            "10 changed lines of code; 10 or more get a full review"
        ]

    def test_code_lines_add_up_across_files(self):
        half = LIMIT // 2
        files = (file("a.py", half), file("b.py", LIMIT - half))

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

    @pytest.mark.parametrize(
        "config",
        [
            'high_risk_paths = ["payments/*"]',
            'automation_paths = ["Makefile"]',
            'generated_paths = ["*"]',
        ],
    )
    @pytest.mark.parametrize("path", ["src/auth/login.py", "AGENTS.md"])
    def test_auth_and_agent_instructions_keep_a_full_review_whatever_the_config(
        self, tmp_path, config, path
    ):
        settings = load_settings(write_config(tmp_path, config), {})

        assert triage([file(path, 1)], settings).tier is Tier.FULL

    def test_reasons_name_the_files_by_class(self):
        result = tier_of(
            file("src/auth/login.py", 2), file("AGENTS.md", 1), file("app.py", 60)
        )

        assert result.reasons == [
            "high-risk: src/auth/login.py",
            "instructions and automation: AGENTS.md",
            f"60 changed lines of code; {LIMIT} or more get a full review",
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
        classes = triage(files, REPO).classes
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
