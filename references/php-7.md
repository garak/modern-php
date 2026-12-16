# PHP 7.0 – 7.4

Baseline for almost every maintained project. If the floor is below 7.4, the
first suggestion is usually "raise the floor" (7.x has been EOL since Nov 2022),
but never edit `require.php` without asking.

Official migration guides: https://www.php.net/manual/en/migration74.php (and 70–73).

## Features by version

| Since | Feature | Replace |
|---|---|---|
| 5.4 | Short arrays `[]` | `array(...)` |
| 7.0 | `??` | `isset($x) ? $x : $d` |
| 7.0 | Scalar param types, return types, `<=>`, `random_int()` | docblock-only types, manual compare, `rand()` for secrets |
| 7.1 | Nullable `?T`, `void`, `iterable`, const visibility, multi-catch `A \| B`, `[$a, $b] = ` and keyed `['x' => $x] = ` | `list()`, duplicate catch blocks, untyped consts |
| 7.2 | `object` type, param type widening | `@param object` |
| 7.3 | `array_key_first/last()`, `is_countable()`, `JSON_THROW_ON_ERROR`, flexible heredoc, trailing comma in calls | `reset()+key()`, `is_array \|\| instanceof Countable`, `json_last_error()` checks |
| 7.4 | Typed properties, `fn() =>`, `??=`, `...$arr` in arrays (int keys), `1_000_000`, covariant returns, `__serialize/__unserialize` | `@var` on props, one-line closures, `$x = $x ?? y`, `array_merge` of lists |

## Keep / drop rubric

**typed-property (7.4)** — keep when the docblock type is a single concrete type.
- Uninitialised typed props are *not* null: reading one before assignment throws
  `Error`. If the prop was relying on the implicit `null` default, write
  `private ?Foo $x = null;`.
- `@var Foo[]` / `@var list<Foo>` -> native `array`, and **keep** the docblock for
  static analysers.
- `@var mixed`, `resource`, `callable` -> no native prop type for resource/callable; drop.
- Libraries: adding a type to a `protected`/`public` prop is a BC break for subclasses
  that redeclare it. Suggest, flag as BC.
- At floor >= 8.0, prefer jumping straight to constructor promotion where the prop
  is only set from the constructor.

**Native param/return types on untyped methods** (7.0+, not scanned: read the code).
- Applications and `final`/`private` methods: add them, guided by docblocks and usage.
- Libraries, non-final public/protected methods: adding a *return* type breaks
  subclasses that override without one. Adding a *param* type breaks callers passing
  other types. Flag as BC; ship in a major, or add docblock types only.

**arrow-function (7.4)** — keep for single-expression closures.
- Drop if the closure has `use (&$x)` (by-reference): `fn` captures by value.
- Drop if the body has more than one statement.
- `fn` auto-captures `$this`; mark `static fn` if `$this` is unused and the project
  already uses static closures.

**null-coalescing / null-coalescing-assign** — keep. `??` is `isset()`-based, so it
also suppresses undefined-index notices, same as the original. Drop if the original
used `!empty()` or `!== null` on a value that can be `false`/`''` (different semantics).

**json-throw (7.3)** — keep, but the exception changes to `\JsonException`. If callers
catch a specific exception (as in `throw new InvalidArgumentException('Bad JSON')`),
wrap: `try { ... JSON_THROW_ON_ERROR } catch (\JsonException $e) { throw new InvalidArgumentException('Bad JSON', 0, $e); }`.
If the decoded value is never used and floor >= 8.3, use `json_validate()` instead.

**array-key-first-last (7.3)** — keep when `reset()`/`end()` only served to read the key.
`reset()`/`end()` move the internal pointer; if later code relies on `current()`/`next()`, drop.

**list-short / array-long** — style only. Apply only if the file or project already
mixes styles, or when the user asked for a broad modernisation. Prefer letting
php-cs-fixer (`@PHP74Migration`, `array_syntax`) do it in bulk.

## Deprecations / removals

| Deprecated | Removed | Pattern | Fix (works on 7.x) |
|---|---|---|---|
| 7.4 | 8.0 fatal | `$a ? $b : $c ? $d : $e` | add parentheses; better: `match` at 8.0 |
| 7.4 | 8.0 | `$str{0}` | `$str[0]` |
| 7.4 | 8.0 | `(real)`, `is_real()` | `(float)`, `is_float()` |
| 7.4 | 8.0 | `implode($array, $glue)` | `implode($glue, $array)` |
| 7.4 | 8.0 | `array_key_exists()` on objects | `property_exists()` / `isset()` |
| 7.2 | 8.0 | `create_function()`, `each()` | closures, `foreach` |
