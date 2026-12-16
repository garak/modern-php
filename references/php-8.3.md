# PHP 8.3

Migration guide: https://www.php.net/manual/en/migration83.php

## Features

| Feature | Replace |
|---|---|
| `#[\Override]` | `@inheritDoc` on overriding methods; nothing (silent breakage when a parent method is renamed) |
| Typed class constants `const string FOO = 'x';` | untyped constants on interfaces / non-final classes |
| `json_validate()` | `json_decode()` + `json_last_error()` when the decoded value is thrown away |
| Dynamic class constant fetch `Foo::{$name}` | `constant(Foo::class . '::' . $name)` |
| readonly props re-initialisable in `__clone()` | withers blocked by readonly (deep-clone patterns) |
| `mb_str_pad()` | `str_pad()` on multibyte strings (wrong width) |
| `Randomizer::getFloat()`, `nextFloat()`, `getBytesFromString()` | `mt_rand() / mt_getrandmax()`, manual alphabet loops for tokens |
| `str_increment()`, `str_decrement()` | `$s++` on strings |
| Anonymous readonly classes | — |

## Keep / drop rubric

**override-attr** — keep in applications and in library classes that extend
third-party classes: it turns a silent parent rename into a compile error.
- Only on methods that really override a parent class or implement an interface
  method. Verify by reading the parent. A wrong `#[\Override]` is a fatal error.
- Bulk-add with Rector (`AddOverrideAttributeToOverriddenMethodsRector`) when present,
  rather than by hand.
- Low priority in a "what can we modernise" report; mention once, not per method.

**typed-class-const** — optional. Real value on interfaces and non-final classes
(subclasses can't change the type). Little value in `final` classes. Suggest in bulk,
don't list every constant.

**json-validate** — keep only when the decoded value is unused (pure validation).
`json_validate()` uses less memory and never builds the structure. If the value is
used, use `JSON_THROW_ON_ERROR` instead (php-7.md).

**dynamic-class-const** — keep.

## Deprecations (fix when ceiling >= 8.3)

| Pattern | Fix |
|---|---|
| `get_class()` / `get_parent_class()` with no args | `self::class` / `static::class` / `parent::class` (match the original: `get_class()` with no args is `self::class`) |
| `$str++` on empty or non-alphanumeric strings | `str_increment()` (floor 8.3) or explicit logic |
| `assert_options()` | ini settings |
| `mt_srand(..., MT_RAND_PHP)` | `Random\Engine\Mt19937` with the default mode |
