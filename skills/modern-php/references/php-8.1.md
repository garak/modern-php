# PHP 8.1

Migration guide: https://www.php.net/manual/en/migration81.php

## Features

| Feature | Replace |
|---|---|
| Enums (pure and backed) | `const STATUS_*` groups, string/int "type codes", `myclabs/php-enum` |
| `readonly` properties | `@readonly`/`@immutable`, private prop + getter never written after ctor |
| First-class callable `foo(...)`, `$obj->m(...)`, `Foo::m(...)` | `Closure::fromCallable()`, `[$this, 'm']`, `'strlen'` strings |
| `new` in initialisers | `?Foo $x = null` + `$x ?? new Foo()` in body |
| `never` return type | `@return never/no-return` on methods that always throw/exit |
| Pure intersection types `A&B` | `@param A&B` |
| `final` class constants | — |
| `array_is_list()` | `array_keys($a) === range(0, count($a) - 1)` |
| `0o` octal prefix | `0755` (style only) |
| Array unpacking with string keys | `array_merge($a, $b)` for string-keyed arrays |
| Fibers | — (framework level; do not suggest in app code) |

## Keep / drop rubric

**enum-candidate** — high value, high blast radius. Default: suggest, don't apply
unless the user scopes it.
- Map `const STATUS_NEW = 'new'` to `enum OrderStatus: string { case New = 'new'; ... }`.
- Every caller comparing against strings, persisting, or serialising must change:
  Doctrine column (`enumType: OrderStatus::class`), Symfony Serializer/Forms
  (`EnumType`), JSON output (`->value`), DB fixtures.
- Methods on the enum replace switch-based helpers: `getStatusLabel()` -> `OrderStatus::label()`.
- Libraries: public constants are API. Keep the constants as deprecated aliases or
  ship the enum in a major version.
- Drop when constants are bit flags (`1, 2, 4, 8`) or open-ended (other code adds values).

**readonly-property** — keep when the prop is typed, only written in the ctor and
never in setters, `__clone`, `unset()` or reflection-based hydrators.
- No default value allowed on readonly props (promote it instead).
- Doctrine: OK for non-generated fields on ORM 2.11+, not for `#[GeneratedValue]` ids.
- Libraries: adding `readonly` to a `protected` prop breaks subclasses that write it.
- Withers (`$clone = clone $this; $clone->x = $v;`) break: readonly can't be
  re-set after clone until 8.3 (`__clone` reinit) / 8.5 (`clone($this, [...])`). Drop if
  floor < 8.3 and withers exist.

**first-class-callable** — keep. `[$this, 'compare']` -> `$this->compare(...)`.
Return type changes from `array` to `Closure`. Check that the return type
declaration / callers don't need an array (rare: `is_array()` checks, serialising).
Static analysers understand the new form much better; that's the main win.

**never-return** — keep when every path throws or exits.

**new-in-initializer** — keep for default collaborators:
`public function __construct(private Clock $clock = new SystemClock())`. Only allowed
in param defaults, static var initialisers, global constants and attribute args,
not in property defaults.

## Deprecations (fix when ceiling >= 8.1; fixes work on 7.x too)

| Pattern | Fix |
|---|---|
| Passing `null` to non-nullable internal params: `strlen(null)`, `trim($maybeNull)`, `htmlspecialchars($row['x'])` where the value can be null | `?? ''`, cast, or fix the source type. Usually the biggest 8.1 upgrade job. Search for nullable getters fed into string functions. |
| `FILTER_SANITIZE_STRING` | `htmlspecialchars()` on output, or `strip_tags()` if that was the intent |
| `strftime()`, `gmstrftime()` | `IntlDateFormatter` or `DateTimeInterface::format()` |
| `date_sunrise()`/`date_sunset()` | `date_sun_info()` |
| `Serializable` without `__serialize()`/`__unserialize()` | add both magic methods (keep the interface if floor < 7.4) |
| Internal method overrides without return type (`#[\ReturnTypeWillChange]`) | add the real return type when floor allows it |
| Implicit lossy float-to-int (`$arr[1.5]`, `%` with floats) | explicit `(int)` / `intdiv()` |
| `$GLOBALS` writes as a whole array | write individual keys |
