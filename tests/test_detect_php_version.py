"""Tests for skills/modern-php/scripts/detect_php_version.py.

Run from the repo root: python3 -m unittest
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "skills", "modern-php", "scripts"))
import detect_php_version as detect  # noqa: E402

# (constraint, floor, ceiling, open-ended). Floor and ceiling are the lowest and highest PHP
# minor that Composer\Semver (the copy inside Composer 2.11) accepts for the constraint,
# capped at the newest release the script knows.
COMPOSER = [
    ("^8.2", "8.2", "8.6", False), ("~8.1", "8.1", "8.6", False), ("~8.1.2", "8.1", "8.1", False),
    ("~8.1.0", "8.1", "8.1", False), (">=8.1", "8.1", "8.6", True), (">= 8.1", "8.1", "8.6", True),
    (">=  7.4", "7.4", "8.6", True), ("> 8.0", "8.0", "8.6", True), (">=8.1 <8.5", "8.1", "8.4", False),
    (">=8.1, <8.5", "8.1", "8.4", False), (">=8.1,<8.5", "8.1", "8.4", False), (">= 8.1 < 8.5", "8.1", "8.4", False),
    (">=8.1 <= 8.4", "8.1", "8.4", False), ("8.2.*", "8.2", "8.2", False), ("8.*", "8.0", "8.6", False),
    ("8.x", "8.0", "8.6", False), ("8.2.x", "8.2", "8.2", False), ("8.1 - 8.3", "8.1", "8.3", False),
    ("8.1.0 - 8.3.99", "8.1", "8.3", False), ("<8.4.5", "5.0", "8.4", False), ("<8.5.0", "5.0", "8.4", False),
    ("<9", "5.0", "8.6", False), ("<9.0", "5.0", "8.6", False), (">=8.1 <8.4.0", "8.1", "8.3", False),
    (">=8.2.0", "8.2", "8.6", True), ("^8.1.5", "8.1", "8.6", False), ("^8.1@dev", "8.1", "8.6", False),
    (">=8.1 !=8.2.0", "8.1", "8.6", True), ("*", "5.0", "8.6", True), (">=5.6", "5.6", "8.6", True),
    (">=7.1 <8.0", "7.1", "7.4", False), ("^8", "8.0", "8.6", False), ("~8", "8.0", "8.6", False),
    ("8", "8.0", "8.0", False), ("8.2", "8.2", "8.2", False), (">=8.1 <8.99", "8.1", "8.6", False),
    ("^9.0", "9.0", "8.6", True), (">=8.3 <9", "8.3", "8.6", False), (">7.4", "7.4", "8.6", True),
    ("^8.2 as 8.1", "8.2", "8.6", False), ("==8.3.1", "8.3", "8.3", False), (">=8.1 <8.4.99", "8.1", "8.4", False),
    ("<=8.3.99", "5.0", "8.3", False), (">=8.0.2", "8.0", "8.6", True), ("~8.0", "8.0", "8.6", False),
    ("~7.4.0", "7.4", "7.4", False), ("^7.2.5", "7.2", "7.4", False), ("7.4.*", "7.4", "7.4", False),
    (">=7.2.5", "7.2", "8.6", True), ("^7.1.3", "7.1", "7.4", False), ("<8.4", "5.0", "8.3", False),
    ("<=8.4", "5.0", "8.4", False), ("<8.0", "5.0", "7.4", False), ("<8", "5.0", "7.4", False),
    ("<=8", "5.0", "8.0", False), ("=8.3.2", "8.3", "8.3", False), ("<>8.2.0", "5.0", "8.6", True),
    ("8.1 - 9", "8.1", "8.6", False), ("8 - 8.2", "8.0", "8.2", False), ("7.4 - 8.1.5", "7.4", "8.1", False),
    ("v8.2", "8.2", "8.2", False), (">=v8.1", "8.1", "8.6", True), ("^v8.2", "8.2", "8.6", False),
    ("8.X", "8.0", "8.6", False), ("8.2.X", "8.2", "8.2", False), (">=8.1-dev", "8.1", "8.6", True),
    ("^8.3-dev", "8.3", "8.6", False), ("^8.1@stable", "8.1", "8.6", False), (">= 8.2, < 8.6", "8.2", "8.5", False),
    (">=8.1 , <8.5", "8.1", "8.4", False), (">=8.2 <8.7", "8.2", "8.6", False), (">=8.2 <9.0", "8.2", "8.6", False),
    ("^8.7", "8.7", "8.6", True), ("^10.0", "10.0", "8.6", True), ("<8.2 >=7.4", "7.4", "8.1", False),
    ("^7.4 || ^8.0", "7.4", "8.6", False), ("^7.4|^8.0", "7.4", "8.6", False), ("^7.4 | ^8.0", "7.4", "8.6", False),
    ("~8.3.0 || ~8.4.0 || ~8.5.0", "8.3", "8.5", False), ("~8.2.0 || ~8.4.0", "8.2", "8.4", False), ("^5.6 || ^7.0", "5.6", "7.4", False),
    ("^7.2.5 || ^8.0", "7.2", "8.6", False), ("~7.4.0 || ~8.0.0 || ~8.1.0", "7.4", "8.1", False), (">=8.1,<8.6 || ^9.0", "8.1", "8.6", True),
    ("^8.2||^9.0", "8.2", "8.6", True), ("7.4.* || 8.0.* || 8.1.*", "7.4", "8.1", False), (">= 7.4 || >= 8.0", "7.4", "8.6", True),
    ("^7.1 || >=8.0 <8.4", "7.1", "8.3", False), ("<7.2 || >= 8.1", "5.0", "8.6", True), (">=8.3.0 <8.4.0 || >=8.5.0", "8.3", "8.6", True),
]


class ConstraintTest(unittest.TestCase):
    def test_matches_composer(self):
        for constraint, floor, ceiling, open_ended in COMPOSER:
            with self.subTest(constraint=constraint):
                lo, hi = detect.parse_constraint(constraint)
                self.assertEqual((detect.fmt(lo), detect.fmt(hi or detect.LATEST), hi is None), (floor, ceiling, open_ended))

    def test_table_was_checked_against_the_newest_known_release(self):
        # The ceilings above are capped at 8.6. Check them again when KNOWN grows.
        self.assertEqual(detect.LATEST, (8, 6))

    def test_branch_nothing_can_satisfy_is_ignored(self):
        self.assertEqual(detect.parse_constraint(">=8.4 <8.2 || ^8.1"), ((8, 1), (8, 6)))
        self.assertEqual(detect.parse_constraint(">=8.4 <8.2"), ((5, 0), None))

    def test_text_that_is_not_a_constraint(self):
        for text in ("", "dev-main", "garbage", "@dev", "||"):
            with self.subTest(text=text):
                self.assertEqual(detect.parse_constraint(text), ((5, 0), None))


class VersionsInTest(unittest.TestCase):
    def versions(self, text, env=None):
        return [detect.fmt(v) for _, v in detect.versions_in(text, env)]

    def test_images_and_packages(self):
        for text, expected in (
            ("FROM php:8.3-fpm-alpine", ["8.3"]),
            ("FROM php:8.3.12-cli AS base", ["8.3"]),
            ("FROM dunglas/frankenphp:1-php8.4", ["8.4"]),
            ("FROM dunglas/frankenphp:1.4-php8.3-alpine", ["8.3"]),
            ("FROM serversideup/php:8.3-fpm-nginx", ["8.3"]),
            ("FROM webdevops/php-nginx:8.2", ["8.2"]),
            ("FROM registry.example.com/team/php:8.1-apache", ["8.1"]),
            ("    image: wordpress:6-php8.3-apache", ["8.3"]),
            ("RUN apt-get install -y php8.2-fpm php8.2-mysql", ["8.2"]),
            ("RUN apk add --no-cache php83-fpm php83-opcache", ["8.3"]),
            ("COPY php.ini /etc/php/8.3/fpm/php.ini", ["8.3"]),
            ("      context: ./vendor/laravel/sail/runtimes/8.4", ["8.4"]),
            ("image: sail-8.3/app", ["8.3"]),
            ("FROM php:7.4-fpm AS legacy\nFROM php:8.2-fpm AS app", ["7.4", "8.2"]),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.versions(text), expected)

    def test_version_keys(self):
        for text, expected in (
            ("        php-version: '8.3'", ["8.3"]),
            ("          php-version: ${{ matrix.php }}\n", []),
            ("        php: ['8.1', '8.2', '8.3']", ["8.1", "8.2", "8.3"]),
            ("        php-versions: [ 8.2, 8.4 ]", ["8.2", "8.4"]),
            ("        php:\n          - '8.1'\n          - '8.4'\n        deps: [lowest]", ["8.1", "8.4"]),
            ("php:\n- 7.4\n- 8.0\nscript: phpunit", ["7.4", "8.0"]),
            ("          - { php: '8.1', deps: lowest }\n          - { php: '8.4', deps: highest }", ["8.1", "8.4"]),
            ('php_version: "8.3"', ["8.3"]),
            ("type: php:8.2", ["8.2"]),
            ("ARG PHP_VERSION=8.3", ["8.3"]),
            ("variables:\n  PHP_VERSION: \"8.2\"", ["8.2"]),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.versions(text), expected)

    def test_variables(self):
        dockerfile = "ARG PHP_VERSION=8.3\nFROM php:${PHP_VERSION}-fpm-alpine\n"
        self.assertEqual(self.versions(dockerfile, detect.dockerfile_vars(dockerfile)), ["8.3"])
        dockerfile = "ARG VARIANT=fpm\nENV PHP 8.2\nFROM php:$PHP-$VARIANT\n"
        self.assertEqual(self.versions(dockerfile, detect.dockerfile_vars(dockerfile)), ["8.2"])
        compose = "    image: php:${PHP_VERSION:-8.2}-fpm\n"
        self.assertEqual(self.versions(compose), ["8.2"])
        self.assertEqual(self.versions(compose, {"PHP_VERSION": "8.4"}), ["8.4"])
        self.assertEqual(self.versions("FROM php:${PHP_VERSION}-fpm"), [])

    def test_not_a_php_version(self):
        for text in (
            "FROM php:8-fpm", "FROM php:latest", "image: mysql:8.0", "image: redis:7.2-alpine", "image: elasticsearch:8.13.0",
            "image: phpmyadmin:5.2", "image: ghcr.io/friendsofphp/php-cs-fixer:3.64", "node-version: 20.11", "php-version-file: .php-version",
            "run: php -v && composer install", "run: vendor/bin/phpunit --version 11.5", "FROM php:6.2-cli", "FROM php:10.1-cli", "FROM php:8.12-cli",
            "php:\n  - ./docker/8.1", "uses: shivammathur/setup-php@v2", "# FROM php:7.4-fpm", "python-version: '3.12'",
            "image: composer:2.8", "PHPUNIT_VERSION: 10.5",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.versions(text), [])

    def test_commented_lines_are_ignored(self):
        self.assertEqual(self.versions("# FROM php:7.4-fpm\nFROM php:8.3-fpm  # was php:8.1-fpm"), ["8.3"])

    def test_each_version_once_with_the_image_as_label(self):
        found = detect.versions_in("ARG PHP_VERSION=8.3\nFROM php:8.3-fpm-alpine\nRUN docker-php-ext-install pdo")
        self.assertEqual(found, [("php:8.3-fpm-alpine", (8, 3))])


class ProjectCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        # the php binary of the machine running the tests must not leak into the result
        patcher = mock.patch.object(detect, "php_runtime", return_value=None)
        self.php_runtime = patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, path, content):
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content if isinstance(content, str) else json.dumps(content))

    def detect(self):
        return detect.detect(self.root)

    def source(self, result, name):
        found = [s for s in result["sources"] if s["source"] == name]
        self.assertEqual(len(found), 1, result["sources"])
        return found[0]

    def assertWarns(self, result, *fragments):
        for fragment in fragments:
            self.assertTrue(any(fragment in w for w in result["warnings"]), "%r not in %r" % (fragment, result["warnings"]))

    def assertNoWarning(self, result, fragment):
        self.assertFalse(any(fragment in w for w in result["warnings"]), result["warnings"])


class RequirePhpTest(ProjectCase):
    def test_operator_with_a_space(self):
        self.write("composer.json", {"require": {"php": ">= 8.1"}})
        r = self.detect()
        self.assertEqual((r["floor"], r["features_up_to"], r["deprecations_up_to"], r["confidence"]), ("8.1", "8.1", "8.6", "high"))
        self.assertEqual(r["ceiling"], "open (treat as 8.6)")
        self.assertEqual(r["warnings"], [])

    def test_upper_bound_is_the_ceiling(self):
        self.write("composer.json", {"require": {"php": ">= 8.1 < 8.5"}})
        r = self.detect()
        self.assertEqual((r["floor"], r["ceiling"], r["deprecations_up_to"]), ("8.1", "8.4", "8.4"))
        self.assertEqual(self.source(r, "composer.json require.php"), {"source": "composer.json require.php", "value": ">= 8.1 < 8.5", "min": "8.1", "max": "8.4"})

    def test_caret_stops_at_the_newest_known_release(self):
        self.write("composer.json", {"require": {"php": "^8.2"}})
        r = self.detect()
        self.assertEqual((r["floor"], r["ceiling"], r["deprecations_up_to"]), ("8.2", "8.6", "8.6"))

    def test_require_php_wins_over_the_environment(self):
        self.write("composer.json", {"require": {"php": "^8.2"}})
        self.write("Dockerfile", "FROM php:8.4-fpm\n")
        self.write(".php-version", "8.3.1\n")
        r = self.detect()
        self.assertEqual((r["floor"], r["confidence"], r["warnings"]), ("8.2", "high", []))
        self.assertEqual(self.source(r, "Dockerfile")["min"], "8.4")

    def test_package_type(self):
        self.write("composer.json", {"require": {"php": "^8.2"}})
        self.assertEqual(self.detect()["package_type"], "library (composer default; confirm)")
        self.write("bin/console", "#!/usr/bin/env php\n")
        self.assertEqual(self.detect()["package_type"], "project (guessed: has app entry point)")
        self.write("composer.json", {"type": "symfony-bundle", "require": {"php": "^8.2"}})
        self.assertEqual(self.detect()["package_type"], "symfony-bundle")


class BrokenInputTest(ProjectCase):
    def test_invalid_composer_json(self):
        self.write("composer.json", '{"require": {"php": "^8.2",}}')
        r = self.detect()
        self.assertEqual((r["floor"], r["require_php"], r["confidence"]), (None, None, "low"))
        self.assertWarns(r, "composer.json is not valid JSON", "No PHP version source found")

    def test_invalid_composer_lock(self):
        self.write("composer.json", {"require": {"php": "^8.2"}})
        self.write("composer.lock", "<<<<<<< HEAD\n")
        r = self.detect()
        self.assertEqual(r["floor"], "8.2")
        self.assertWarns(r, "composer.lock is not valid JSON")

    def test_unexpected_json_shapes(self):
        self.write("composer.json", {"require": ["php"], "config": "none", "require-dev": None})
        self.write("composer.lock", {"packages": [None, "x", {"name": "a/b"}, {"require": []}], "platform": []})
        self.assertEqual(self.detect()["floor"], None)
        self.write("composer.json", "[]")
        self.assertEqual(self.detect()["floor"], None)

    def test_tool_versions_with_junk(self):
        self.write(".tool-versions", "php \nnodejs 20.11.0\n# php 7.4\nphp 8.3.12 # comment\n")
        r = self.detect()
        self.assertEqual(r["floor"], "8.3")
        self.assertEqual(self.source(r, ".tool-versions"), {"source": ".tool-versions", "value": "8.3.12", "min": "8.3"})

    def test_php_version_file_without_a_minor(self):
        self.write(".php-version", "8\n")
        r = self.detect()
        self.assertEqual(r["floor"], None)
        self.assertEqual(self.source(r, ".php-version"), {"source": ".php-version", "value": "8"})

    def test_composer_json_with_a_byte_order_mark(self):
        self.write("composer.json", "\ufeff" + json.dumps({"require": {"php": "^8.3"}}))
        self.assertEqual(self.detect()["floor"], "8.3")

    def test_nothing_found(self):
        r = self.detect()
        self.assertEqual((r["floor"], r["confidence"], r["sources"], r["polyfills"], r["tools"]), (None, "low", [], [], {}))
        self.assertWarns(r, "No PHP version source found")

    def test_nested_composer_json(self):
        self.write("apps/api/composer.json", {"require": {"php": "^8.3"}})
        self.write("packages/core/composer.json", {"require": {"php": "^8.1"}})
        self.write("vendor/acme/lib/composer.json", {"require": {"php": "^7.4"}})
        r = self.detect()
        self.assertEqual(r["floor"], None)
        self.assertWarns(r, "No composer.json in the root. Found %s, %s:" % (os.path.join("apps", "api", "composer.json"), os.path.join("packages", "core", "composer.json")))


class EnvironmentTest(ProjectCase):
    """Without require.php the floor is the lowest version the environment files name."""

    def test_dockerfile(self):
        self.write("composer.json", {"require": {"symfony/console": "^7.0"}})
        self.write("Dockerfile", "FROM php:8.3-fpm-alpine\nRUN docker-php-ext-install pdo_mysql\n")
        r = self.detect()
        self.assertEqual((r["floor"], r["confidence"], r["ceiling"]), ("8.3", "low", "open (treat as 8.6)"))
        self.assertEqual(self.source(r, "Dockerfile"), {"source": "Dockerfile", "value": "php:8.3-fpm-alpine", "min": "8.3"})
        self.assertWarns(r, "No require.php in composer.json. Floor guessed from Dockerfile.")

    def test_dockerfile_arg_default(self):
        self.write("Dockerfile", "ARG PHP_VERSION=8.3\nFROM php:${PHP_VERSION}-fpm-alpine\n")
        self.assertEqual(self.detect()["floor"], "8.3")

    def test_frankenphp_tag(self):
        self.write("docker/Dockerfile", "FROM dunglas/frankenphp:1-php8.4 AS frankenphp_upstream\n")
        r = self.detect()
        self.assertEqual(r["floor"], "8.4")
        self.assertEqual(self.source(r, os.path.join("docker", "Dockerfile"))["value"], "dunglas/frankenphp:1-php8.4")

    def test_compose_default_and_dotenv(self):
        self.write("compose.yaml", "services:\n  php:\n    image: php:${PHP_VERSION:-8.2}-fpm\n  db:\n    image: mysql:8.0\n")
        self.assertEqual(self.detect()["floor"], "8.2")
        self.write(".env", "APP_SECRET=abc\nPHP_VERSION=8.4\nMYSQL_VERSION=8.0\n")
        self.assertEqual(self.detect()["floor"], "8.4")

    def test_github_matrix_as_yaml_list(self):
        self.write(".github/workflows/ci.yml", "jobs:\n  test:\n    strategy:\n      matrix:\n        php:\n          - '8.1'\n          - '8.2'\n"
                   "          - '8.3'\n          - '8.4'\n    steps:\n      - uses: shivammathur/setup-php@v2\n        with:\n          php-version: ${{ matrix.php }}\n")
        r = self.detect()
        self.assertEqual(r["floor"], "8.1")
        self.assertEqual(self.source(r, os.path.join(".github", "workflows", "ci.yml")),
                         {"source": os.path.join(".github", "workflows", "ci.yml"), "value": "CI PHP versions 8.1, 8.2, 8.3, 8.4", "min": "8.1", "max": "8.4"})

    def test_github_matrix_inline(self):
        self.write(".github/workflows/tests.yaml", "    strategy:\n      matrix:\n        php: ['8.2', '8.3']\n        os: [ubuntu-22.04]\n")
        self.assertEqual(self.detect()["floor"], "8.2")

    def test_gitlab_ci_image(self):
        self.write(".gitlab-ci.yml", "image: php:8.2-cli\n\ntest:\n  script:\n    - vendor/bin/phpunit\n")
        r = self.detect()
        self.assertEqual(r["floor"], "8.2")
        self.assertEqual(self.source(r, ".gitlab-ci.yml")["value"], "CI PHP versions 8.2")

    def test_ddev_and_platform_sh(self):
        self.write(".ddev/config.yaml", 'name: shop\ntype: php\nphp_version: "8.3"\nwebserver_type: nginx-fpm\n')
        self.assertEqual(self.detect()["floor"], "8.3")
        self.write(".platform.app.yaml", "name: app\ntype: php:8.2\n")
        r = self.detect()
        self.assertEqual(r["floor"], "8.2")
        self.assertWarns(r, "Sources disagree on the PHP version: .ddev/config.yaml 8.3, .platform.app.yaml 8.2. Took the lowest, 8.2, as the floor.")

    def test_sources_that_disagree(self):
        self.write(".php-version", "8.3\n")
        self.write("Dockerfile", "FROM php:8.4-fpm AS app\nFROM php:8.1-cli AS tools\n")
        r = self.detect()
        self.assertEqual((r["floor"], r["confidence"]), ("8.1", "low"))
        self.assertWarns(r, "Floor guessed from .php-version, Dockerfile.",
                         "Sources disagree on the PHP version: .php-version 8.3, Dockerfile 8.4, Dockerfile 8.1. Took the lowest, 8.1, as the floor.")

    def test_sources_that_agree(self):
        self.write(".php-version", "8.3.4\n")
        self.write("Dockerfile", "FROM php:8.3-fpm\n")
        r = self.detect()
        self.assertEqual(r["floor"], "8.3")
        self.assertNoWarning(r, "disagree")

    def test_platform_php_is_the_floor(self):
        self.write("composer.json", {"config": {"platform": {"php": "8.2.0"}}})
        self.write("Dockerfile", "FROM php:8.4-fpm\n")
        r = self.detect()
        self.assertEqual((r["floor"], r["deprecations_up_to"], r["confidence"]), ("8.2", "8.2", "low"))
        self.assertWarns(r, "Floor taken from config.platform.php.", "Sources disagree on the PHP version: config.platform.php 8.2, Dockerfile 8.4. Took 8.2 as the floor.")

    def test_platform_php_against_require_php(self):
        self.write("composer.json", {"type": "project", "require": {"php": "^8.1"}, "config": {"platform": {"php": "8.3.0"}}})
        r = self.detect()
        self.assertEqual(r["floor"], "8.1")
        self.assertWarns(r, "config.platform.php 8.3.0 is above require.php floor 8.1")
        self.write("composer.json", {"require": {"php": "^8.2"}, "config": {"platform": {"php": "8.1.0"}}})
        self.assertWarns(self.detect(), "config.platform.php 8.1.0 is below require.php floor 8.2")

    def test_local_binary_is_the_last_resort(self):
        self.php_runtime.return_value = "8.4.1"
        r = self.detect()
        self.assertEqual(r["floor"], "8.4")
        self.assertWarns(r, "Only the local php binary was found.")
        self.write("Dockerfile", "FROM php:8.2-fpm\n")
        self.assertEqual(self.detect()["floor"], "8.2")

    def test_vendor_and_deep_files_are_not_read(self):
        self.write("vendor/acme/lib/Dockerfile", "FROM php:7.4-fpm\n")
        self.write("a/b/c/Dockerfile", "FROM php:7.2-fpm\n")
        self.write("docker/php/Dockerfile", "FROM php:8.3-fpm\n")
        self.assertEqual(self.detect()["floor"], "8.3")


class LockTest(ProjectCase):
    LOCK = {"packages": [{"name": "psr/log", "version": "3.0.0", "require": {"php": ">=8.0.0"}},
                         {"name": "symfony/console", "version": "v7.2.0", "require": {"php": ">=8.2"}}]}

    def test_application(self):
        self.write("composer.json", {"type": "project", "require": {"php": ">=7.4", "symfony/console": "^5.4 || ^6.4 || ^7.0"}})
        self.write("composer.lock", self.LOCK)
        r = self.detect()
        self.assertEqual(r["floor"], "7.4")
        self.assertEqual(self.source(r, "composer.lock highest dependency floor"),
                         {"source": "composer.lock highest dependency floor", "value": "symfony/console requires php >=8.2", "min": "8.2"})
        self.assertWarns(r, "Locked dependency symfony/console needs PHP >= 8.2, above require.php floor 7.4. The app cannot actually run below 8.2")

    def test_library_with_a_direct_dependency(self):
        self.write("composer.json", {"type": "library", "require": {"php": ">=7.4", "symfony/console": "^5.4 || ^6.4 || ^7.0"}})
        self.write("composer.lock", self.LOCK)
        r = self.detect()
        self.assertEqual(r["floor"], "7.4")
        self.assertWarns(r, "composer.lock resolved symfony/console v7.2.0 (php >=8.2), above require.php floor 7.4. For a library that is no conflict by itself",
                         "composer.json asks for symfony/console ^5.4 || ^6.4 || ^7.0: check that an allowed release still runs on PHP 7.4")
        self.assertNoWarning(r, "cannot actually run")

    def test_library_with_a_transitive_dependency(self):
        self.write("composer.json", {"require": {"php": ">=7.4", "acme/toolkit": "^2.0"}})
        self.write("composer.lock", self.LOCK)
        self.assertWarns(self.detect(), "symfony/console is a transitive dependency")

    def test_no_warning_when_the_lock_fits(self):
        self.write("composer.json", {"type": "project", "require": {"php": "^8.2"}})
        self.write("composer.lock", self.LOCK)
        self.assertEqual(self.detect()["warnings"], [])

    def test_lock_floor_without_require_php(self):
        self.write("composer.json", {"require": {"symfony/console": "^7.0"}})
        self.write("composer.lock", self.LOCK)
        r = self.detect()
        self.assertEqual(r["floor"], "8.2")
        self.assertWarns(r, "Floor guessed from composer.lock: symfony/console needs PHP >= 8.2")

    def test_lock_platform_is_listed(self):
        self.write("composer.json", {"require": {"php": "^8.2"}})
        self.write("composer.lock", {"packages": [], "platform": {"php": "^8.2"}, "platform-overrides": {"php": "8.2.0"}})
        r = self.detect()
        self.assertEqual(self.source(r, "composer.lock platform.php")["value"], "^8.2")
        self.assertEqual(self.source(r, "composer.lock platform-overrides.php")["value"], "8.2.0")


class PolyfillTest(ProjectCase):
    def test_direct_transitive_and_redundant(self):
        self.write("composer.json", {"require": {"php": "^8.2", "symfony/polyfill-php84": "^1.31", "symfony/polyfill-php80": "^1.0", "symfony/polyfill-mbstring": "^1.0"}})
        self.write("composer.lock", {"packages": [{"name": "symfony/polyfill-php84"}, {"name": "symfony/polyfill-php83"}, {"name": "symfony/polyfill-ctype"}]})
        r = self.detect()
        self.assertEqual(r["polyfills"], [
            {"package": "symfony/polyfill-php80", "version": "8.0", "direct": True, "redundant": True},
            {"package": "symfony/polyfill-php83", "version": "8.3", "direct": False, "redundant": False},
            {"package": "symfony/polyfill-php84", "version": "8.4", "direct": True, "redundant": False},
        ])
        self.assertEqual(r["api_polyfilled_versions"], ["8.3", "8.4"])
        self.assertEqual(r["floor"], "8.2")  # polyfills never move the floor

    def test_polyfill_at_the_floor_is_redundant(self):
        self.write("composer.json", {"require": {"php": "^8.3", "symfony/polyfill-php83": "*"}})
        r = self.detect()
        self.assertEqual((r["polyfills"][0]["redundant"], r["api_polyfilled_versions"]), (True, []))


class ToolsTest(ProjectCase):
    def test_declared_and_installed(self):
        self.write("composer.json", {"require": {"php": "^8.2"}, "require-dev": {"rector/rector": "^2.0", "phpunit/phpunit": "^11.0"}})
        self.write("vendor/bin/phpunit", "")
        self.write("vendor/bin/phpstan", "")
        self.assertEqual(self.detect()["tools"], {
            "rector": {"declared": "rector/rector", "installed": False},
            "phpstan": {"declared": None, "installed": True},
            "phpunit": {"declared": "phpunit/phpunit", "installed": True},
        })

    def test_config_hints(self):
        self.write("composer.json", {"require": {"php": "^8.2"}})
        self.write("rector.php", "<?php return RectorConfig::configure()->withPhpSets(php82: true);\n")
        self.write("phpstan.neon", "parameters:\n    phpVersion: 80200\n")
        self.write(".php-cs-fixer.dist.php", "<?php return (new Config())->setRules(['@PHP82Migration' => true]);\n")
        self.write("phpunit.xml.dist", "<phpunit/>\n")
        r = self.detect()
        self.assertEqual(self.source(r, "rector.php")["value"], "rector targets PHP 8.2")
        self.assertEqual(self.source(r, "phpstan.neon")["value"], "phpVersion 8.2")
        self.assertEqual(self.source(r, ".php-cs-fixer.dist.php")["value"], "cs-fixer @PHP82Migration")
        self.assertEqual(self.source(r, "phpunit.xml.dist")["value"], "present")
        self.assertEqual(r["floor"], "8.2")  # hints never move the floor


class EvalFixturesTest(unittest.TestCase):
    """The detector must give each eval scenario the range it is named after."""

    EXPECTED = {
        "audit-app-floor-82": ("8.2", "8.6", "high", []),
        "dep-forces-higher-floor": ("7.4", "8.6", "high", ["8.3"]),
        "floor-86-new-features": ("8.6", "8.6", "high", []),
        "modernise-library-floor-74": ("7.4", "8.6", "high", []),
        "no-require-php-assumes-83": ("8.3", "8.6", "low", []),
        "polyfill-floor-85-apply": ("8.5", "8.6", "high", ["8.6"]),
        "polyfill-suggest-library-82": ("8.2", "8.6", "high", []),
        "refactor-service-floor-82": ("8.2", "8.6", "high", []),
        "upgrade-81-to-84-audit": ("8.1", "8.4", "high", []),
    }

    def test_fixtures(self):
        evals = os.path.join(ROOT, "evals")
        self.assertEqual(sorted(d for d in os.listdir(evals) if os.path.isdir(os.path.join(evals, d, "files"))), sorted(self.EXPECTED))
        for name, expected in self.EXPECTED.items():
            with self.subTest(fixture=name), mock.patch.object(detect, "php_runtime", return_value=None):
                r = detect.detect(os.path.join(evals, name, "files"))
                self.assertEqual((r["floor"], r["deprecations_up_to"], r["confidence"], r["api_polyfilled_versions"]), expected)


class MainTest(ProjectCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = detect.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_text_report(self):
        self.write("composer.json", {"type": "project", "require": {"php": ">=8.1 <8.5", "symfony/polyfill-php84": "^1.31"}, "require-dev": {"rector/rector": "^2.0"}})
        code, out, err = self.run_cli(self.root)
        self.assertEqual((code, err), (0, ""))
        for line in ("require.php: >=8.1 <8.5", "Floor (newest syntax/features allowed): PHP 8.1  [confidence: high]",
                     "Ceiling (deprecations to fix up to):    PHP 8.4", "  - composer.json require.php: >=8.1 <8.5 -> min 8.1",
                     "Tools: rector (declared, not installed)", "  - symfony/polyfill-php84 -> PHP 8.4 APIs, required directly",
                     "Scanner flag: --polyfills 8.4"):
            self.assertIn(line + "\n", out)

    def test_unknown_floor(self):
        code, out, _ = self.run_cli(self.root)
        self.assertEqual(code, 0)
        self.assertIn("Floor (newest syntax/features allowed): PHP unknown  [confidence: low]", out)
        self.assertIn("Polyfills: none", out)
        self.assertIn("WARNING: No PHP version source found.", out)

    def test_json(self):
        self.write("composer.json", {"require": {"php": "^8.2"}})
        code, out, _ = self.run_cli(self.root, "--json")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(data), ["api_polyfilled_versions", "ceiling", "confidence", "deprecations_up_to", "features_up_to", "floor",
                                        "package_type", "polyfills", "require_php", "root", "sources", "tools", "warnings"])
        self.assertEqual((data["root"], data["floor"]), (os.path.abspath(self.root), "8.2"))

    def test_not_a_directory(self):
        code, out, err = self.run_cli(os.path.join(self.root, "missing"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("Not a directory", err)

    def test_help(self):
        code, out, _ = self.run_cli("--help")
        self.assertEqual(code, 0)
        self.assertIn("Usage: detect_php_version.py", out)


if __name__ == "__main__":
    unittest.main()
