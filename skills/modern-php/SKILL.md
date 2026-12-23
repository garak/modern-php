---
name: modern-php
description: |
  Version-aware modern PHP guidance. Detects the PHP version a project must support (composer.json require.php, platform, lock, Docker, CI) and suggests, or applies on request, the modernisations and deprecation fixes valid for that range or its Symfony polyfills (PHP 7.x to 8.6): constructor promotion, readonly, enums, match, first-class callables, array_find, property hooks, pipe operator, partial application, implicit-nullable and dynamic-property fixes, and more.
  Use it whenever the user asks to modernise, refactor, clean up, upgrade or review PHP code, asks which PHP features they can use, wants to fix deprecations before a PHP runtime upgrade, mentions Rector PHP sets or a php version bump in composer.json, or asks for a legacy PHP audit. Also use it before writing substantial new PHP code in an existing project, to check which syntax the floor allows.
  Not for framework major upgrades (Symfony/Laravel/Doctrine) unless about PHP language features, php.ini/FPM setup, or non-PHP code.
---

# Modern PHP

Two numbers drive everything:

- **Floor**: the lowest PHP version the code must run on (lower bound of
  `require.php`). New syntax and functions must exist at the floor, or the project
  breaks with a parse error or "undefined function" on its oldest supported runtime.
- **Ceiling**: the newest PHP version the project allows (upper bound of
  `require.php`, or the newest release if open-ended). Deprecations matter up to the
  ceiling, because the code will run there. Deprecation fixes nearly always work on
  older versions too, so you can apply them whatever the floor is.

Features go up to the floor. Deprecation fixes go up to the ceiling. Using a feature
above the floor is the one mistake this skill exists to prevent.

One exception: **polyfills**. A `symfony/polyfill-phpXY` package backports X.Y's
*functions and classes* (`array_find`, `clamp()`, `json_validate`) to older runtimes.
It never backports syntax (pipe, property hooks, partial application, readonly
defaults). So APIs can go up to the highest installed polyfill. Syntax stays at the
floor. See `references/polyfills.md` for what each package covers.

## Step 1: Detect the version range

```sh
python3 <skill-dir>/scripts/detect_php_version.py <project-root>
```

It prints floor, ceiling, every source it found (composer.json, config.platform,
composer.lock and dependency floors, .php-version, .tool-versions, Dockerfiles and
compose files, CI configs, DDEV/Lando/Platform.sh, phpstan/rector/cs-fixer config),
the QA tools installed, and warnings.

- Confidence `high` (a `require.php` exists): use the floor as is.
- Confidence `low` (no `require.php`): if deploy sources (Dockerfile, CI matrix,
  `.php-version`, `config.platform.php`) agree on one version, proceed with it as the
  assumed floor. Say so up front ("no require.php; assuming 8.3 from Dockerfile and
  CI"), and suggest adding `"php": "^8.3"` to composer.json. If they disagree (the
  script warns, and the floor it prints is then only provisional), or the only source
  is the local `php` binary or a dependency floor from the lock, ask which version to
  target before suggesting anything version-specific. The local binary is the
  developer's machine, not the deploy target.
- A locked dependency needing a newer PHP than `require.php` allows (warning from the
  script). For an **application** the lock is what gets deployed, so the app can't
  actually run below that version. Report the conflict with the package name,
  recommend raising `require.php` to match, and keep features between the declared and
  the real floor in their own "available once require.php is raised" group. That bump
  is cheap and safe. For a **library** the lock only records what was resolved on the
  maintainer's machine, and users resolve their own versions. It is a conflict only if
  no release allowed by the library's own constraint still runs on the floor: check
  that before reporting one. Raising the floor drops support for users, so present it
  as a decision.
- Polyfills: the script lists every `symfony/polyfill-phpXY` in `require` or the lock,
  and prints a `--polyfills` flag for the scanner. A polyfill that is only transitive
  (pulled in by another package) can disappear on the next `composer update`: if code
  starts relying on it, suggest requiring it directly. Polyfills at or below the floor
  are marked redundant: suggest removing them (one line in "Optional / cleanup").
- Package type matters: for a **library**, public API changes (enums replacing
  constants, readonly, renamed params, getters -> properties) are BC breaks. Flag
  them as such. For an **application**, they're internal refactors.

Never change `require.php` (or `config.platform.php`) yourself. Raising the floor is
a product decision: suggest it, with what it would unlock, and let the user decide.

## Step 2: Pick the mode

- **Suggest (default).** "What can we modernise", "review", "audit", "is this code
  up to date": report only, no edits.
- **Apply.** The user says fix, modernise, apply, refactor, update, or asks for a
  specific change ("promote the constructor params"): edit the code, scoped to what
  they named. If they said "the whole project", work in batches (see Step 5).
- **Writing new code.** Run only the detection, then write code that uses what the
  floor allows (read the reference for the floor version if unsure). No scan, no report.

## Step 3: Scan for candidates

```sh
python3 <skill-dir>/scripts/scan_candidates.py <paths...> --min <floor> --max <ceiling> \
    [--polyfills <versions from step 1>] --suggest-polyfills
```

`--polyfills` lifts the rules whose API an installed polyfill provides
(`[via polyfill: ...]`). `--suggest-polyfills` also shows polyfillable rules whose
package isn't installed (`[needs polyfill: ...]`). Those go in "Available with a
polyfill", never in the plain suggestions: adding a dependency is the user's call.
Skip `--suggest-polyfills` in writing-new-code mode.

Options: `--only feature|deprecation`, `--rules id,id`, `--limit N` (hits shown per
rule, default 15), `--json`. `vendor/`, `node_modules/` and dot dirs are skipped. So
are `var`, `cache`, `storage`, `bootstrap`, `generated`, `build` and `tmp`, and the
output lists the ones it met ("Skipped dirs"). If one holds project code (Laravel's
`bootstrap/`, a legacy `cache/` module), pass it as a path to scan it.

The scanner is regex-based and deliberately loose. Every hit is a candidate, not a
finding. It masks comments, string contents and inline HTML before matching, so
commented-out code and SQL or JS in strings and templates don't produce hits. The
dynamic-property rule only knows the file it reads: when the class has a parent or
trait defined elsewhere, the hit says so, and the property may be declared there. It
also can't see patterns that need type information (where `#[\Override]` belongs,
which props are never written after construction, null flowing into internal
functions). Read the code for those.

**Optional type-aware tools.** If the project or environment has PHPStan, Psalm, a PHP
language server (Intelephense, Phpactor) or the PhpStorm MCP, use them to confirm the
type-dependent candidates above: missing parent methods for `#[\Override]`, writes to
would-be readonly props, nullable values reaching internal functions. They are
optional; the skill works without them. Language servers and analysers often lag the
newest PHP release and report valid new syntax (8.5 pipes, 8.6 partial application)
as errors. For syntax at or below the floor, trust `php -l` on the floor version over
an editor diagnostic.

## Step 4: Verify against the references

Each rule names its reference file. Read the references for the versions with hits,
and only those:

| File | Covers |
|---|---|
| `references/php-7.md` | 7.0–7.4 features, 7.4 deprecations |
| `references/php-8.0.md` | 8.0 features, behaviour changes (string/number compare, resources to objects) |
| `references/php-8.1.md` | enums, readonly, first-class callables, null-to-internal deprecation |
| `references/php-8.2.md` | readonly classes, Random, dynamic props, `${}`, utf8_encode |
| `references/php-8.3.md` | `#[\Override]`, typed consts, json_validate |
| `references/php-8.4.md` | property hooks, asymmetric visibility, array_find, implicit nullable |
| `references/php-8.5.md` | pipe, clone with, array_first/last, NoDiscard, new deprecations |
| `references/php-8.6.md` | partial application, readonly defaults, clamp, Time\Duration, session default changes |
| `references/polyfills.md` | what each symfony/polyfill-phpXY provides, attribute-only stubs, when adding one is worth it |

Each reference has a keep/drop rubric. Apply it to every candidate. The common traps:
`match` is strict where `switch` was loose. Typed props start uninitialised, not null.
`array_first([])` is `null` where `reset([])` was `false`. `utf8_decode()` is often a
transliteration hack. Enums ripple into persistence and serialisation. Drop
candidates that fail the rubric, and don't list them.

If something in a reference looks wrong for the project's actual PHP, check the
official migration guide linked at the top of each file before acting on it.

## Report format (suggest mode)

Keep it scannable. Group by priority, not by PHP version. Merge many hits of the same
rule into one line with a count and a few locations.

```markdown
## PHP target
Floor 8.2 (composer.json `^8.2`), ceiling 8.5. Application.

## Deprecations to fix
- **Implicitly nullable params** (8.4): 2 sites. `?Type $x = null`. Mechanical, safe.
  `src/Service/OrderService.php:13`, `:19`

## Worth doing
- **Constructor promotion + readonly** (8.0/8.1): `Order`, `OrderService`. Removes ~20 lines. Safe.

## Optional / style
- **`[$this, 'compare']` -> `$this->compare(...)`** (8.1): 1 site.

## Needs a decision
- **Order status constants -> backed enum** (8.1): touches persistence and every caller.

## Available with a polyfill
- Installed `symfony/polyfill-php84`: `array_find` in `findByReference` (8.4 API, runs on 8.2). Safe.
- Not installed: `clamp()` in `Pager::page` (2 sites) needs `symfony/polyfill-php86`. Small runtime dependency; for a library every user gets it too.

## If you raise the floor to 8.3 / 8.4
One or two lines on what it would unlock in *this* code (e.g. json_validate in `Text::isValidJson`, array_find in `findByReference`). Skip if nothing meaningful.
```

Each item: what, where (`file:line`), why it's better, risk (safe / behaviour change /
BC break). Then say what you'd do next, and offer to apply.

## Step 5: Apply

1. **Deprecations first, then features by value.** Deprecation fixes are the ones that
   break on upgrade. Style changes come last, or not at all unless asked.
2. **Use Rector when the project has it** (`vendor/bin/rector` exists):
   - With an existing `rector.php`: `vendor/bin/rector process <paths> --dry-run`, review
     the diff against the rubric, then run without `--dry-run`.
   - Without one, write a temporary config outside the project (scratch dir):
     ```php
     <?php
     use Rector\Config\RectorConfig;
     return RectorConfig::configure()
         ->withPaths([__DIR__ . '/path/to/src'])   // absolute project paths
         ->withPhpSets();                           // reads require.php from composer.json
     ```
     and run `vendor/bin/rector process --config <tmp>/rector.php --dry-run`. To limit to
     specific rules, use `->withRules([...])` instead of `withPhpSets()`.
   - PHP sets include rules that fail the rubric in some codebases (readonly on
     hydrated props, `match` on loose-typed subjects). Read the dry-run diff and
     exclude rules with `->withSkip([...])` rather than applying everything.
   - If Rector isn't installed, edit by hand. For a large codebase, mention that
     `composer require --dev rector/rector` would help. Don't add it without asking.
3. **Polyfilled APIs:** use them only if the polyfill is already required directly, or
   the user agreed to add it (`composer require symfony/polyfill-phpXY`). Rector's PHP
   sets won't do these above the floor: edit by hand. `php -l` at the floor can't catch
   a missing polyfill (function calls always parse), so run the tests or call the code
   on the floor runtime.
4. **Hand edits:** one rule at a time, one class at a time, matching the project's
   existing style (static closures, trailing commas, `final`, attribute placement).
   Keep docblocks that carry more than the native type (`list<Foo>`, `non-empty-string`).
5. **Verify.** Use what's available, cheapest first:
   - `php -l` on changed files, at the floor version if possible (e.g.
     `docker run --rm -v "$PWD":/app -w /app php:<floor>-cli php -l <file>`): this
     catches features above the floor.
   - PHPStan/Psalm at the project's configured level.
   - The test suite (`vendor/bin/phpunit`, `vendor/bin/pest`), at least for touched classes.
   - If the PhpStorm MCP is connected, `get_file_problems` on changed files.
   - If nothing can run (no PHP, no Docker), say so plainly in the summary.
6. **Summarise** what changed by rule, what you skipped and why (failed rubric, BC
   break in a library, needs a decision), and what verification ran.

Don't touch `vendor/`, generated code (Doctrine proxies, compiled containers), or
migrations that have already run.
