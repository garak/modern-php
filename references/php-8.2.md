# PHP 8.2

Migration guide: https://www.php.net/manual/en/migration82.php

## Features

| Feature | Replace |
|---|---|
| `readonly class` | class where every prop is `readonly` |
| DNF types `(A&B)\|null` | docblock DNF |
| `null`, `false`, `true` as standalone types | `@return false`, `bool` that is always true |
| Constants in traits | interface + trait pairs just to share constants |
| `#[\SensitiveParameter]` | secrets leaking into stack traces/logs |
| `Random\Randomizer` (+ engines) | `mt_rand()`/`mt_srand()` seeded sequences, `shuffle()`/`str_shuffle()`/`array_rand()` with seeds |
| `ini_parse_quantity()`, `memory_reset_peak_usage()`, `mysqli_execute_query()` | hand-rolled `128M` parsing, prepare+bind+execute boilerplate |

## Keep / drop rubric

**readonly-class** — keep when every prop is typed and readonly, there are no static
props, and the class is `final` or all subclasses are also readonly.
- Non-final library classes: BC break (subclasses must become readonly too). Suggest only.
- Doctrine entities and lazy-proxied services: drop.
- Remove the per-prop `readonly` keywords when you add it to the class.

**sensitive-parameter** — keep for passwords, API keys, tokens, private keys passed
as args. Pure win; no BC impact. Not for already-hashed values.

**random-ext** — split by intent:
- Security-relevant (codes, tokens, passwords, OTP, coupon codes): `random_int()`
  (7.0) or `bin2hex(random_bytes(n))`. `mt_rand(1000, 9999)` for a code -> `random_int(1000, 9999)`.
- Needs a reproducible seed (tests, sampling): `new Random\Randomizer(new Random\Engine\Mt19937($seed))`.
- Cosmetic randomness: leave `mt_rand()` alone (not deprecated) unless the user asked
  for a broad sweep.

## Deprecations (fix when ceiling >= 8.2)

**Dynamic properties** (`allow-dynamic-props`) — assigning an undeclared prop.
- Fix: declare the property with a type. `$this->createdAt = new \DateTimeImmutable()`
  in the ctor -> `private \DateTimeImmutable $createdAt;` (or promote / readonly).
- The scanner only sees one file. Check parent classes and traits before declaring.
- `stdClass`, classes with `__get`/`__set` are exempt.
- `#[\AllowDynamicProperties]` is a last resort for legacy code you can't restructure now.

**`${}` string interpolation** (`string-interp-dollar-brace`)
- `"Order ${message}"` -> `"Order {$message}"`.
- `"${expr}"` (variable variable) -> `"{${expr}}"`.

**`utf8_encode()` / `utf8_decode()`**
- Mechanical fix: `mb_convert_encoding($s, 'UTF-8', 'ISO-8859-1')` /
  `mb_convert_encoding($s, 'ISO-8859-1', 'UTF-8')`. Needs `ext-mbstring` (or
  `symfony/polyfill-mbstring`): check composer.json.
- Look at intent first. `utf8_decode()` inside a slug/ASCII function is a hack that
  turns accents into `?`. Better fix: `iconv('UTF-8', 'ASCII//TRANSLIT', $s)`,
  `Transliterator`, or Symfony `AsciiSlugger` if installed. Explain the behaviour change.

**Partially supported callables** — `'self::method'`, `'parent::method'`,
`['static', 'method']`, `[$this, 'parent::method']`.
Fix: `self::method(...)` (8.1) or `[self::class, 'method']`.

**Other**: `mbstring` QPrint/Base64/Uuencode/HTML-ENTITIES encodings deprecated;
`strtolower()`/`strtoupper()` are now locale-insensitive (behaviour change, rarely matters).
