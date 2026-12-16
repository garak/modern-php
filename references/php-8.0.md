# PHP 8.0

Migration guide: https://www.php.net/manual/en/migration80.php

## Features

| Feature | Replace |
|---|---|
| Constructor property promotion | prop declaration + `$this->x = $x;` in ctor |
| `match` | `switch` that returns/assigns one value per arm |
| Nullsafe `?->` | `$a !== null ? $a->b() : null`, nested `if` null checks |
| `str_contains()`, `str_starts_with()`, `str_ends_with()` | `strpos() !== false`, `strpos() === 0`, `substr()` compares |
| `$obj::class` | `get_class($obj)` |
| `get_debug_type()` | `is_object($x) ? get_class($x) : gettype($x)` |
| Union types `A\|B`, `mixed`, `static` return | `@param A\|B`, `@return static` |
| Named arguments | long positional lists with many defaults (`htmlspecialchars($s, ENT_QUOTES, 'UTF-8', false)` -> `double_encode: false`) |
| Attributes `#[...]` | docblock annotations, **only** when the consuming library supports attributes at its installed version (Doctrine ORM 2.9+, Symfony 5.2+ routes, PHPUnit 10+) |
| `throw` as expression | `if (!$x) { throw ...; }` guard right before use |
| `catch (E)` without variable | unused `$e` |
| Trailing comma in param lists and closure `use` | — |
| `WeakMap`, `Stringable`, `fdiv()`, `PhpToken` | `SplObjectStorage` caches that leak, `method_exists($x, '__toString')` |

## Keep / drop rubric

**constructor-promotion** — keep when the ctor assigns params 1:1 to props.
- Drop for params that are transformed first (`$this->x = trim($x)`), or props also
  initialised elsewhere.
- Move the prop's docblock generics to a `@param` on the ctor.
- Keep visibility identical. If floor >= 8.1 and the prop is never written after
  construction, add `readonly` too (see php-8.1.md for the rubric).
- `LoggerInterface $logger = null` -> `private ?LoggerInterface $logger = null` (fixes the
  8.4 implicit-nullable deprecation in the same edit).
- Doctrine entities: fine, attributes go on the promoted params.

**match-expression** — `match` uses `===`, `switch` uses `==`. That is the main trap.
- Keep when every arm only returns or assigns one value and the subject's type is
  known (enum, int, typed string).
- If the subject may be a numeric string vs int (`'1'` vs `1`), drop or normalise the type first.
- No `default` arm and no match -> `\UnhandledMatchError`. The `switch` silently did
  nothing. Add a `default` that keeps the old behaviour.
- Drop if arms have side effects, multiple statements, or intentional fall-through
  that isn't just a shared value (shared values become `A, B => ...`).

**nullsafe** — keep. Note `?->` short-circuits the whole chain, including args.
A ternary used as a statement (`$a !== null ? $a->b() : null;`) becomes `$a?->b();`.

**str-contains / starts / ends** — keep.
- `str_contains($h, '')` is `true`. Same as 8.0 `strpos($h, '') !== false`, so safe at floor 8.0.
- `stripos(...) !== false` has no case-insensitive twin. Leave it.
- `mb_strpos(...) !== false` -> `str_contains()` is safe for UTF-8 (byte match is equivalent).
- `substr($s, 0, 3) === 'VIP'` -> `str_starts_with($s, 'VIP')`. Check the length literal
  matches the needle length; if it doesn't, the original is buggy: flag, don't silently fix.

**class-on-object** — keep. `get_class($this)` -> `static::class` (late-static) or
`self::class` (compile-time); choose to match semantics: `get_class($this)` is the
runtime class, so `static::class` / `$this::class`. Comparing `get_class($x) === 'Fqcn'`
is usually really `$x instanceof Fqcn` (but that also matches subclasses: ask if unsure).

**throw-expression** — style. Use only where it removes a branch:
`$user = $repo->find($id) ?? throw new NotFound();`.

**catch-no-var** — keep when `$e` is unused in the block.

## Behaviour changes that bite (check when the floor moves to 8.0)

- `0 == 'abc'` is now `false` (string-number comparison). Loose comparisons against
  user input change meaning.
- Internal functions throw `TypeError`/`ValueError` instead of warning + returning null/false.
- Resources became objects: `CurlHandle`, `GdImage`, `Socket`, `XMLParser`, `OpenSSLAsymmetricKey`...
  `is_resource($ch)` is now always `false`. Fix: `$ch !== false` / `instanceof \CurlHandle`.
- `@` no longer silences fatal errors.
- Required parameter after an optional one is deprecated: the default is ignored.
  Fix: drop the default, or make it nullable-without-default.

## Libraries

Named arguments make parameter names part of the public API. Renaming a parameter
in a public method is now a BC break. Mention this when renaming during promotion.
