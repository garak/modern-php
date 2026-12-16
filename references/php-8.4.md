# PHP 8.4

Migration guide: https://www.php.net/manual/en/migration84.php

## Features

| Feature | Replace |
|---|---|
| Property hooks `public string $name { set => trim($value); }` | getter/setter pairs that only validate, normalise or derive |
| Asymmetric visibility `public private(set) string $x` | private prop + trivial getter, `readonly` used only to block outside writes |
| `new Foo()->bar()` without wrapping parens | `(new Foo())->bar()` |
| `array_find()`, `array_find_key()`, `array_any()`, `array_all()` | `foreach` + `if` + `return`, `array_filter()` then take first / check count |
| `#[\Deprecated]` (functions, methods, class constants, enum cases) | `@deprecated` only; manual `trigger_error(E_USER_DEPRECATED)` |
| `mb_trim()`, `mb_ltrim()`, `mb_rtrim()`, `mb_ucfirst()`, `mb_lcfirst()` | `preg_replace('/^\s+\|\s+$/u')`, `mb_strtoupper(mb_substr($s, 0, 1)) . mb_substr($s, 1)` |
| Lazy objects (`ReflectionClass::newLazyGhost/newLazyProxy`) | hand-written proxies (framework-level; rarely app code) |
| `Dom\HTMLDocument` (HTML5 parser) | `DOMDocument::loadHTML()` with libxml warnings suppressed |
| `BcMath\Number` (operator overloading) | chains of `bcadd()`/`bcmul()` |
| PDO driver subclasses `Pdo\Mysql`, `Pdo\Pgsql` | `PDO::MYSQL_ATTR_*` constants on generic PDO |
| `request_parse_body()` | manual parsing of `PUT`/`PATCH` multipart bodies |
| `DateTime::createFromTimestamp()` | `(new DateTime())->setTimestamp()` |

Since 8.4, a `readonly` prop is implicitly `protected(set)`, not `private(set)`.

## Keep / drop rubric

**array-find family** — keep for loops that only search.
- Signature: `array_find(array $array, callable $callback)`, callback gets
  `($value, $key)`. Example: `array_find($orders, fn(Order $o) => str_contains($o->getId(), $ref))`.
- Returns `null` when nothing matches. Same as a loop that falls through to `return null`.
- Drop when the loop body has side effects (logging, counters, early `break` with state).

**property hooks** — suggest, rarely auto-apply.
- Good: setter that only validates/normalises; virtual derived props (`$fullName`).
- Hooks can't be combined with `readonly`. Hooked props can't be referenced by `&`.
- Libraries: replacing `getX()` with a hooked public prop is a BC break. Keep the getter
  as a deprecated wrapper or skip.

**asymmetric-visibility** — app code: trivial getter + private prop ->
`public private(set) Type $x`. Changes every call site from `->getX()` to `->x`.
Big diff, small win. Suggest only; apply only when the user scopes it to new code
or a single class.

**new-without-parens** — keep. Purely syntactic. Constructor args parentheses are
required: `new Foo()->bar()` works, `new Foo->bar()` does not.

**deprecated-attr** — keep on library functions/methods/constants already marked
`@deprecated`: callers get a real `E_USER_DEPRECATED`. Not allowed on classes or
properties. Keep the docblock for IDEs and the message text.

**mb-trim / mb-ucfirst** — keep.

## Deprecations (fix when ceiling >= 8.4)

**Implicitly nullable parameters** (`implicit-nullable`) — the most common 8.4 fix.
- `function f(Foo $x = null)` -> `function f(?Foo $x = null)`.
- Union types: `Foo|Bar $x = null` -> `Foo|Bar|null $x = null`.
- The fix works on PHP 7.1+, so apply it whatever the floor. Libraries: no BC impact.
- Often lands in the same edit as constructor promotion.

| Other deprecations | Fix |
|---|---|
| `E_STRICT` constant | remove from error_reporting masks (no-op since 8.0) |
| `trigger_error($msg, E_USER_ERROR)` | throw an exception, or `exit()` after logging |
| `_` as a class name | rename |
| `session.sid_length` / `session.sid_bits_per_character` ini | remove |
| `mysqli_ping()`, `mysqli_kill()`, `mysqli_refresh()` | reconnect logic / SQL `KILL` |
| `lcg_value()` | `Random\Randomizer::getFloat()` |
