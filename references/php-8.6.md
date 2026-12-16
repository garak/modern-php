# PHP 8.6

Released 19 November 2026. Newest version this skill knows. Sources:
https://www.php.net/releases/8.6/en.php and https://www.php.net/manual/en/migration86.php.
For anything not listed here, check those pages before applying.

## Features

| Feature | Replace |
|---|---|
| Partial function application: `f(?, 'x')` (one placeholder per arg), `f(1, ...)` (rest) returns a `Closure` | `fn($v) => version_compare($v, '8.6', '>=')` wrappers that only forward args |
| Readonly property defaults `public readonly int $timeout = 30;` (also in readonly classes) | readonly prop assigned a constant in the ctor |
| `clamp($value, $min, $max)` | `min(max($v, $lo), $hi)`, `max($lo, min($v, $hi))` |
| `Time\Duration` (immutable, ns precision, `fromSeconds()`, `fromMilliseconds()`, `fromIso8601DurationString()`, arithmetic, comparable) | int seconds/ms with unit-suffixed names, `DateInterval` for pure durations |
| `#[\Override]` on class constants and enum cases | — |
| `__debugInfo()` on enums | — |
| Stream error handling: `StreamException`, context option `error_mode` (`StreamErrorMode::Exception`) | `@fopen()` + `error_get_last()` |
| `Io\Poll\Context` / `StreamPollHandle` | `stream_select()` loops |
| `Uri\Rfc3986\UriBuilder`, `Uri\WhatWg\UrlBuilder` | string-concatenated URLs |
| `mysqli_quote_string()` / `mysqli::quote_string()` | `"'" . real_escape_string() . "'"` (prepared statements are still better) |
| `ReflectionProperty::isReadable()` / `isWritable()` | manual visibility + readonly + hook checks |
| `ReflectionParameter::getDocComment()` | — |
| `grapheme_strrev()` | `implode(array_reverse(mb_str_split()))` (breaks on combining marks/emoji) |

## Keep / drop rubric

**partial-application** — keep when the closure only forwards its parameter(s) to one
call. Use `?` for each forwarded arg in position: `array_map(str_replace(' ', '', ?), $lines)`.
- Drop if the closure does anything else (casts, extra logic, captures `$this` for state).
- Drop if the callee takes the arg by reference, or if the wrapper fixes a parameter
  type the callee doesn't have (the type check goes away).
- Pairs well with the 8.5 pipe operator: `$s |> str_replace(' ', '', ?) |> strtolower(...)`.
- Style change: suggest in bulk, don't list every site.

**readonly-default** — keep when the ctor assigns a literal/constant to the readonly
prop and never anything else. The default counts as initialisation, so the ctor can
no longer assign it; if any ctor path assigns a different value, drop.

**clamp** — keep. Check argument order: `clamp(value, min, max)`. `min(max($v, 0), 100)`
-> `clamp($v, 0, 100)`. Works on any comparable values, including `Time\Duration`.

**Time\Duration** — suggest for new code that passes timeouts/TTLs around. Changing
existing public `int $ttl` params is a BC break for libraries.

## Deprecations (fix when ceiling >= 8.6)

| Pattern | Fix |
|---|---|
| `is_double()`, `is_long()`, `is_integer()`, `doubleval()` | `is_float()`, `is_int()`, `is_int()`, `floatval()` |
| `spl_object_hash()` | `spl_object_id()`. Returns `int`, not `string`: check array keys, string concatenation, typed props |
| `strcoll()`, `SORT_LOCALE_STRING` | `Collator::compare()`, `Collator::sort()`/`asort()` (needs `ext-intl`) |
| `mb_ereg*`, `mb_eregi*`, `mb_split()`, `mb_regex_encoding()`, `mb_regex_set_options()` | `preg_*` with the `u` modifier (removal planned for 9.0) |
| `metaphone()` | userland library |
| `define('X', 1, true)` third arg | drop it |
| `return` inside `finally` | move the return out of `finally` |
| `__debugInfo(): ?array` | `: array` |
| `return $value` / `yield` in `__construct()` / `__destruct()` | `return;` |
| `namespace` as a class constant name; `readonly` as a function name; `let`/`is` as class/function/const names; `_` as a constant name | rename |
| `is_a()`/`is_subclass_of()` with a string and `allow_string` false | `class_exists()` check, then `allow_string: true` |
| Objects passed to `array_walk()`, `array_walk_recursive()`, `http_build_query()` | `get_object_vars($obj)` first |
| `ArrayIterator::asort/ksort/uasort/uksort/natsort/natcasesort/getFlags/setFlags/serialize/unserialize` | `ArrayObject` equivalents |
| `SplFileObject::fgetcsv/fputcsv/setCsvControl/getCsvControl` | `fgetcsv()`/`fputcsv()` on a stream |
| `mysqli_stmt_init()` / `mysqli::stmt_init()`, `mysqli_get_charset()` | `mysqli::prepare()`, `mysqli::character_set_name()` |
| `ReflectionMethod::invoke()` with an object for a static method | pass `null` |
| `session_set_save_handler()` handler without `create_sid()` and `validateId()` | implement both |
| More than 16 filters in a `php://filter` URL | `stream_filter_append()` or `filter.max_filter_count` |

## Behaviour changes that bite (check when the ceiling reaches 8.6)

- **Session defaults**: `session.use_strict_mode=1`, `session.cookie_httponly=1`,
  `session.cookie_samesite=Lax`. Breaks JS reading the session cookie, cross-site
  POST flows relying on the cookie, and custom handlers that accept unknown IDs.
- `trim()`/`ltrim()`/`rtrim()` also strip `\f` by default.
- `??` / `empty()` on magic props no longer call `__get()` when `__isset()` already
  materialised the property.
- More `ValueError`s for bad args (`array_filter()` mode, `pathinfo()` flags,
  NUL bytes in path functions, `number_format()` decimals, `sleep()` ranges).
- `fclose()`, `file_put_contents()`, `copy()` return `false` on flush/close failure.
- `unpack()`: `<`/`>` after a format code are now endianness modifiers.
- `preg_grep()` returns `false` on PCRE error instead of a partial array.
- `base_convert()`/`bindec()`/`hexdec()`/`octdec()` raise a notice on imprecise results.
- DOM props like `DOMNode::$nodeType` are `public private(set)`.
