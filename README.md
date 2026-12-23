# modern-php

Agent skill for version-aware PHP modernisation. It finds the PHP range a project must support, then suggests (or applies, on request) the modernisations and deprecation fixes valid for that range. Covers PHP 7.x to 8.6.

Works with Claude Code, claude.ai and any agent that reads `SKILL.md` skills.

## What it does

- **Finds the floor and ceiling.** The floor is the lowest PHP the project supports, so it caps which syntax is allowed. The ceiling is the highest, so deprecations are fixed up to it. Sources, in order: `composer.json` `require.php`, `config.platform.php`, `composer.lock`, `.php-version`, `.tool-versions`, Dockerfile and compose images, CI configs (GitHub, GitLab and others), DDEV, Lando and Platform.sh config, PHPStan/Rector/CS-Fixer config, and the local `php` binary. Without `require.php` the floor is `config.platform.php`, or else the lowest version the environment files name, with a warning when they disagree.
- **Checks locked dependencies.** If a package in `composer.lock` needs a newer PHP than `require.php` allows, it names the package. For an application it recommends raising `require.php` and lists the features the bump unlocks in a separate group. For a library the lock only shows what was resolved locally, so it is something to verify, not a conflict.
- **Counts Symfony polyfills.** `symfony/polyfill-phpXY` backports functions and classes, never syntax. With `polyfill-php86` installed, an 8.5 project gets `clamp()` suggestions, but not partial application. Polyfillable APIs without an installed package are offered as a dependency decision. Polyfills at or below the floor are flagged as redundant.
- **Scans for candidates.** `skills/modern-php/scripts/scan_candidates.py` runs about 75 rules gated by floor and ceiling, with comments, strings and inline HTML masked out. Hits are candidates, not findings: the agent reads the code before suggesting anything.
- **Says when not to apply a change.** One reference file per PHP version, each with notes on when a modernisation changes behaviour. Examples: `match` compares strictly where `switch` doesn't, typed properties start uninitialised, `array_first([])` returns `null` not `false`, and an enum change spreads to the database and every caller.
- **Knows libraries from applications.** In a library it holds back changes that break users' code, such as adding return types to public methods of non-final classes, and flags them instead.
- **Suggests by default, edits on request.** Asking to fix, modernise or refactor switches it to apply mode: deprecations first, then Rector when the project already has it, then hand edits, then `php -l` at the floor version, PHPStan and tests where available.
- **Never changes `require.php`.** Raising the floor is your call. It shows what the bump would unlock.

## Install

Claude Code, as a plugin (recommended, gets updates):

```
/plugin marketplace add garak/modern-php
/plugin install modern-php@modern-php
```

Claude Code, as a plain skill (no plugin):

```bash
git clone https://github.com/garak/modern-php /tmp/modern-php
cp -r /tmp/modern-php/skills/modern-php ~/.claude/skills/
```

For a single project, copy it into `.claude/skills/` inside the project instead.

claude.ai: download `modern-php.skill` from the [latest release](https://github.com/garak/modern-php/releases/latest) and upload it where you manage skills in claude.ai.

Other agents: `npx skills add https://github.com/garak/modern-php --skill modern-php`.

## Requirements

- Python 3 (standard library only) for the two scripts.
- Optional: Docker, to lint at the floor version with `php:X.Y-cli` images.
- Optional: Rector, PHPStan, Psalm, a PHP language server (Intelephense, Phpactor) or the PhpStorm MCP. The skill uses them to confirm type-dependent candidates when present, and works without them.

## Usage

The skill triggers on requests like:

- "Which PHP features can I use in this project?"
- "Modernise `src/Billing` for our PHP version."
- "We're moving from 8.1 to 8.4. What breaks?"
- "Clean up this legacy service."

The scripts also run standalone:

```bash
python3 skills/modern-php/scripts/detect_php_version.py /path/to/project
python3 skills/modern-php/scripts/scan_candidates.py /path/to/project --min 8.2 --max 8.4
```

Both accept `--json`.

## Comparison with similar skills

Other PHP skills overlap with this one. Checked in December 2026 against each project's `SKILL.md` and README. "Not documented" means the docs didn't say. Corrections welcome.

| | modern-php | [php-modern-guidelines](https://github.com/trionnemesis/php-modern-guidelines) | [php-best-practices](https://github.com/asyrafhussin/agent-skills/tree/main/skills/php-best-practices) | [php-modernization](https://github.com/netresearch/php-modernization-skill) | [upgrade-php](https://github.com/JetBrains/phpstorm-claude-marketplace/tree/main/skills/upgrade-php) (JetBrains) |
|---|---|---|---|---|---|
| Reads `require.php` | Yes | Yes | Yes | Not documented | Yes |
| Separate floor and ceiling | Yes | Yes | No | Partly: lints at the lowest supported PHP | Current constraint vs chosen target |
| New syntax capped at the floor | Yes | Yes | Yes | No, targets chosen features | No, targets chosen version |
| `config.platform.php` | Yes | Yes | No | Not documented | Yes |
| Dependency PHP requirements from `composer.lock` | Yes | No (platform overrides only) | No | Not documented | No |
| Docker, CI, `.php-version` fallback | Yes | No | No | Reads project CI and Docker wrappers for commands | No |
| PHP versions | 7.x to 8.6 | 8.2 to 8.5 | 8.0 to 8.6 | 8.1 to 8.5 | Whatever PhpStorm inspections cover |
| Symfony polyfills (APIs above the floor) | Yes, installed or suggested | Not documented | Not documented | Not documented | Not documented |
| Code scanner | Regex script, about 75 rules | No (optional PHPCompatibility adapter) | No | Yes, Python verification scripts | PhpStorm inspections |
| Per-pattern "when not to apply" notes | Yes | Some rules | No | Guardrails (Doctrine readonly, blanket final) | No |
| Library vs application (BC) | Yes | Not documented | No | Not documented | No |
| Edits code | On request | Never | No, review only | Dry-run, then apply | After confirmation |
| Rector | If the project has it | No | No | Yes, dry-run first | No |
| Needs | Python 3 | PHP 8.2+ CLI install | Nothing | Python 3.11+ | PhpStorm |
| Licence | MIT | Apache-2.0 | MIT | MIT (code), CC-BY-SA-4.0 (content) | MIT |

Credit where due: php-modern-guidelines split the Composer range into a feature floor and a deprecation ceiling before this skill did. php-best-practices also limits suggestions to the detected version. modern-php was written independently and shares no text or code with either.

Pick php-modernization for a Rector and PHPStan-driven workflow with strict tooling. Pick upgrade-php if you work in PhpStorm and want to move to a specific target version. Pick php-modern-guidelines if you want a read-only rule database with cited sources.

## Tests

`tests/` holds unit tests for the two scripts. They need Python 3 only:

```bash
python3 -m unittest
```

The Composer constraint table was checked against Composer's own `Composer\Semver`. The expected lines in `tests/test_scan_php_parity.py` are what PHP 7.4, 8.4 and 8.6 report for the same snippets.

`evals/` holds nine test cases for the skill as a whole. Run them with `claude plugin eval modern-php` once the plugin is installed. Each has a prompt, a small PHP fixture project and one grader file per check.

Results from four rounds, each case run with and without the skill:

| Round | Model and setup | With skill | Without |
|---|---|---|---|
| 1 | Opus, PHP and Docker available | 24/24 | 23/24 |
| 2 | Opus, PHP and Docker available | 27/27 | 27/27 |
| 3 | Sonnet, no PHP or Docker | 30/30 | 26/30 |
| 4 | Sonnet, no PHP or Docker, polyfill cases | 14/14 | 10/14 |

The misses without the skill: BC-breaking types added to a library (rounds 1 and 3), `composer.json` edited without asking (round 3), PHP 8.6 partial application not used (round 3), and `clamp()` skipped despite `polyfill-php86` being installed, plus no word on what a polyfill costs a library's users (round 4). Where the model can run PHP in Docker it finds most things on its own, and the skill mostly adds consistent reports. The skill costs 15% to 40% more tokens per run.

## PHP 8.6

PHP 8.6.0 was released on 19 November 2026. `references/php-8.6.md` is based on php.net's release notes and migration guide. Report anything missing or wrong in an issue.

## Licence

MIT. See [LICENSE](LICENSE).
