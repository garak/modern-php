# Symfony polyfills

`symfony/polyfill-phpXY` backports the functions, classes and constants added in PHP
X.Y. It never backports syntax or engine behaviour. Every package listed here needs
PHP >= 7.2. Some functions load only on newer runtimes: polyfill-php84's
`bootstrap82.php` covers 8.2+, polyfill-php85 and php86 need 8.0+ for most functions.

Checked against each package's `bootstrap.php` and `Resources/stubs` in December 2026
(php73 to php83 on 1.x, php84 1.43, php85 1.44, php86 1.44.1). When a newer polyfill
release ships, check its `bootstrap.php` before trusting this table.

## What each package provides

| Package | Functions | Classes, enums, attributes |
|---|---|---|
| polyfill-php73 | `array_key_first`, `array_key_last`, `is_countable`, `hrtime` | `JsonException` |
| polyfill-php74 | `mb_str_split`, `get_mangled_object_vars`, `password_algos` | |
| polyfill-php80 | `str_contains`, `str_starts_with`, `str_ends_with`, `get_debug_type`, `fdiv`, `get_resource_id`, `preg_last_error_msg` | `Stringable`, `ValueError`, `UnhandledMatchError`, `PhpToken`, `Attribute` |
| polyfill-php81 | `array_is_list`, `enum_exists` | `ReturnTypeWillChange`, `CURLStringFile` |
| polyfill-php82 | `ini_parse_quantity`, `odbc_connection_string_*` | `AllowDynamicProperties`, `SensitiveParameter`, `SensitiveParameterValue`, `Random\` engine interfaces and exceptions (no `Randomizer`) |
| polyfill-php83 | `json_validate`, `mb_str_pad`, `str_increment`, `str_decrement`, `stream_context_set_options`, `ldap_*` | `Override`, `Date*Exception` / `Date*Error` family, `SQLite3Exception` |
| polyfill-php84 | `array_find`, `array_find_key`, `array_any`, `array_all`, `mb_trim`, `mb_ltrim`, `mb_rtrim`, `mb_ucfirst`, `mb_lcfirst`, `fpow`, `bcround`, `bcceil`, `bcfloor`, `bcdivmod`, `grapheme_str_split` | `Deprecated`, `RoundingMode`, `ReflectionConstant`, PDO driver subclasses |
| polyfill-php85 | `array_first`, `array_last`, `get_error_handler`, `get_exception_handler`, `grapheme_levenshtein`, `locale_is_right_to_left` | `NoDiscard`, `DelayedTargetValidation`, filter additions |
| polyfill-php86 | `clamp`, `grapheme_strrev` | `SortDirection`, `ARRAY_FILTER_USE_VALUE` constant |

Not polyfilled, so floor only: enums, readonly, match, nullsafe, named arguments,
first-class callables, `never`, typed class constants, property hooks, asymmetric
visibility, `new` without parentheses, pipe operator, clone with, partial application,
readonly defaults, `Random\Randomizer`, `Time\Duration`.

## Attribute-only stubs

`#[\SensitiveParameter]`, `#[\Override]`, `#[\Deprecated]`, `#[\NoDiscard]` and
`#[\AllowDynamicProperties]` are empty classes on older runtimes. Code using them runs,
but the engine does nothing with them until the real version: no redaction, no
override check, no deprecation notice, no unused-result warning. Static analysers
(PHPStan, Psalm) and IDEs do read them. Suggest them as documentation that starts
working on upgrade, not as protection.

## Keep or drop

- **Polyfill already required directly:** treat its APIs like floor features. Suggest
  them in the normal groups and mark them "via polyfill".
- **Only transitive** (in the lock, not in `require`): fine for code that already uses
  it. For new usage, suggest adding it to `require`, or the next `composer update`
  can remove it.
- **Not installed:** list under "Available with a polyfill". Worth it when several
  sites benefit (`array_find` loops, `clamp` pairs, `str_contains` everywhere). Not
  worth a new dependency for one call site.
- **Library:** the polyfill becomes every user's dependency. Symfony's are small and
  common (most frameworks already pull several), so this is usually fine. Still
  present it as a decision.
- **Hot paths:** polyfills are PHP userland. `str_contains` is cheap either way, but a
  polyfilled `array_find` or `mb_trim` in a tight loop is slower than native. Keep
  the old code in measured hot paths until the floor catches up.
- **Exact behaviour:** polyfills follow the RFC closely, but edge cases (invalid
  encodings in `mb_*`, float precision in `bcround`) may differ. Where the native
  behaviour matters, test on both the floor and a native runtime.

## Redundant polyfills

A polyfill at or below the floor does nothing: `polyfill-php80` in an `^8.2` project
returns immediately from its bootstrap. If it's in `require`, suggest removing it
(Optional / cleanup). If it's only transitive, leave it: another package needs it
for its own floor.
