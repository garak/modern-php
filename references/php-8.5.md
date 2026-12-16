# PHP 8.5

Released November 2025. If an item below looks doubtful, check https://www.php.net/manual/en/migration85.php
before applying.

## Features

| Feature | Replace |
|---|---|
| Pipe operator `$x \|> trim(...) \|> strtolower(...)` | 3+ nested single-arg calls, temp-variable chains |
| `clone($obj, ['prop' => $v])` ("clone with") | withers: `$c = clone $this; $c->x = $v; return $c;` (works with readonly props from class scope) |
| `array_first()`, `array_last()` | `$a[array_key_first($a)]`, `reset($a)`, `end($a)`, `array_values($a)[0]` |
| `#[\NoDiscard]` (+ `(void)` cast to ignore on purpose) | `@return` notes like "must use result"; immutable withers whose result gets dropped |
| URI extension `Uri\Rfc3986\Uri`, `Uri\WhatWg\Url` | `parse_url()` (lenient, inconsistent, not standards-based) |
| `final` on promoted ctor params | separate final prop declarations |
| `#[\Override]` on properties | — |
| Closures and first-class callables in constant expressions (attribute args, param defaults, consts) | static factory methods used only to provide a default callback |
| Attributes on global constants; `#[\Deprecated]` on constants | — |
| Asymmetric visibility on static props | — |
| `get_error_handler()`, `get_exception_handler()` | `set_error_handler()` + immediate restore to read the current one |
| Persistent cURL share handles `curl_share_init_persistent()` | DNS/connection re-setup on every request |

## Keep / drop rubric

**array-first-last** — careful, the empty-array behaviour differs.
- `array_first([])` / `array_last([])` return `null`. `reset([])` / `end([])` return `false`.
  Check how the result is used (`=== false` checks must become `=== null`; return types
  like `string` now get `null` -> `TypeError`).
- `reset()`/`end()` also move the internal pointer. Drop if later code uses
  `current()`/`next()`/`key()`.
- `$a[array_key_first($a)]` on an empty array gave a warning + `null`. `array_first()` is
  strictly better there.

**pipe-operator** — style. Suggest sparingly, only for real pipelines of 3+ steps.
- Each step must take exactly one required arg: use `trim(...)`, or a closure
  `fn($x) => explode(',', $x)` for multi-arg calls. Closures need wrapping parens
  inside a pipe chain: `|> (fn($x) => ...)`.
- Don't convert two-step calls; it reads worse.

**clone-with** — keep for withers on immutable/readonly classes. Pairs well with
`readonly class`. The property array respects visibility and readonly scope rules.

**NoDiscard** — keep on library methods whose return value is the whole point
(immutable withers, `validate()` returning errors). Callers that intentionally
ignore it need `(void)`.

## Deprecations (fix when ceiling >= 8.5)

| Pattern | Fix (works on older versions too) |
|---|---|
| Backtick operator `` `ls -la` `` | `shell_exec('ls -la')` |
| Non-canonical casts `(boolean)`, `(integer)`, `(double)`, `(binary)` | `(bool)`, `(int)`, `(float)`, `(string)` |
| `case X;` / `default;` with a semicolon | `case X:` / `default:` |
| `null` as array offset `$a[null]`, `array_key_exists(null, ...)` | `''` (that's what null became) or fix the key source |
| `__sleep()` / `__wakeup()` (soft-deprecated) | `__serialize()` / `__unserialize()` |
| No-op close functions (`curl_close()`, `finfo_close()`, `xml_parser_free()`, `imagedestroy()`) | delete the call; `unset()` if the handle must die early |
| `ReflectionProperty::setAccessible()` / `ReflectionMethod::setAccessible()` (no-op since 8.1) | delete the call |
| `SplObjectStorage::attach()/detach()/contains()` | `offsetSet()`, `offsetUnset()`, `offsetExists()` |
