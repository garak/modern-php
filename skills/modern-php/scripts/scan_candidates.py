#!/usr/bin/env python3
"""Find candidate modernisation sites in PHP code.

Usage:
  scan_candidates.py PATH [PATH...] --min 8.1 [--max 8.5] [--json] [--limit 15]
                     [--only feature|deprecation] [--rules id,id]

--min   project floor. Feature rules are reported only if the feature exists at
        this version (code must still run on the floor).
--max   highest runtime the project allows. Deprecation rules are reported if
        the deprecation lands at or below this version. Default: newest known (8.6).
--polyfills 8.4,8.6
        PHP versions whose symfony/polyfill-phpXY is installed (detect_php_version.py
        prints this flag). Feature rules for functions/classes those polyfills
        provide are reported above the floor, tagged "via polyfill".
--suggest-polyfills
        Also report polyfillable feature rules above the floor whose polyfill is
        NOT installed, tagged "needs polyfill". Adding it is the user's decision.

Syntax is never polyfilled: only rules in POLYFILLABLE below can be lifted.

Comments, string contents and inline HTML are masked before matching, so
commented-out code, SQL in strings and JS in templates don't produce hits.
Rules for constructs that no longer compile on PHP 8.0 run only below that floor.
vendor/, node_modules/ and dot dirs are skipped. So are var, cache, storage,
bootstrap, generated, build and tmp: those are listed in the output, pass one
as PATH to scan it.

Hits are CANDIDATES found by regex. Every hit needs a human/Claude read against
the keep/drop notes in references/ before it becomes a suggestion.
"""
import bisect
import json
import os
import re
import sys
from collections import Counter

SKIP_DIRS = {"vendor", "node_modules", ".git", "var", "cache", "storage", "bootstrap",
             "generated", ".idea", "build", "tmp", ".phpunit.cache"}
# Skipped, but reported: in some layouts these hold project code.
REPORTED_SKIPS = {"var", "cache", "storage", "bootstrap", "generated", "build", "tmp"}
PHP_EXT = (".php", ".phtml", ".inc", ".module")

# Balanced call arguments, up to three levels of nesting.
ARGS = r"\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)"
# One operand piece of a ternary branch: no separators, but :: and balanced groups are fine.
ATOM = r"(?:[^:;?,(){}\[\]]|::|\((?:[^()]|\([^()]*\))*\)|\[[^\[\]]*\])"
# "? b :" of a full ternary. Not ??, ?:, ?-> or the closing tag.
FULL_TERNARY = r"\?(?!\?|:|>|->)" + ATOM + r"+(?<!:):(?!:)"
# a ? b : c ? d : e, a ? b : c ?: d and a ?: b ? c : d. The first ? must follow an operand, so ?Type doesn't count.
# a ?: b ?: c is fine in every version.
NESTED_TERNARY = r"(?<=[\w)\]'\"])\s*(?:" + FULL_TERNARY + ATOM + r"+\?(?!\?|>|->)|\?:" + ATOM + r"+" + FULL_TERNARY + r")"
# substr() second argument counting from the end: -3, -$len, -strlen($suffix)
FROM_END = r"-\s*(?:\d+|\$\w+|(?:mb_)?strlen\s*\([^()]*\))"
SUBSTR_FROM_END = r"substr\s*\((?:[^(),]|\([^()]*\))*,\s*" + FROM_END + r"\s*\)"
# A word that opens a call, not a language construct.
CALL = r"(?!(?:if|elseif|while|for|foreach|switch|match|catch|function|fn|array|isset|empty|unset|list|return|echo|print|use|declare|exit|die|and|or|xor|include|include_once|require|require_once)\b)\w+\("

# id, kind, version, regex, message, reference file
# kind "feature": version = PHP release that introduced it (needs floor >= version)
# kind "deprecation": version = release that deprecated/removed it (matters if ceiling >= version)
# regex None: found by a dedicated routine in scan_file()
RULES = [
    # ---- 7.x ----
    ("null-coalescing", "feature", "7.0", r"\bisset\(\s*((?:(?:self|static|[\w\\]+)::)?\$[\w\->\[\]'\"$:]+)\s*\)\s*\?\s*\1\s*:", "isset($x) ? $x : $y  ->  $x ?? $y", "php-7.md"),
    ("null-coalescing-assign", "feature", "7.4", r"(\$[\w\->\[\]'\"]+)\s*=\s*\1\s*\?\?|(\$\w+)\s*=\s*\2\s*===\s*null\s*\?\s*[^:;]+:\s*\2\s*;", "$x = $x ?? $y / $x = $x === null ? $y : $x  ->  $x ??= $y", "php-7.md"),
    ("arrow-function", "feature", "7.4", r"function\s*\([^)]*\)\s*(?:use\s*\([^)]*\)\s*)?(?::\s*\??[\w\\|]+\s*)?\{\s*return\b[^;{}]*;\s*\}", "single-expression closure  ->  fn() =>", "php-7.md"),
    ("typed-property", "feature", "7.4", r"@var\s+[^\s*]+\s*\*/\s*\n\s*(?:public|protected|private)(?:\s+static)?\s+\$", "docblock-only property type  ->  native typed property", "php-7.md"),
    ("array-key-first-last", "feature", "7.3", r"\breset\(\s*\$\w+\s*\);\s*\n?\s*(?:\$\w+\s*=\s*)?key\(|\bend\(\s*\$\w+\s*\);\s*\n?\s*(?:\$\w+\s*=\s*)?key\(", "reset()/end() + key()  ->  array_key_first()/array_key_last()", "php-7.md"),
    ("json-throw", "feature", "7.3", r"json_last_error(?:_msg)?\s*\(\s*\)\s*(?:!==|!=|===|==)\s*JSON_ERROR_NONE", "json_last_error() check after decode/encode  ->  JSON_THROW_ON_ERROR (or json_validate() on 8.3 if the value is unused)", "php-7.md"),
    ("list-short", "feature", "7.1", r"\blist\s*\(", "list(...)  ->  [...] destructuring", "php-7.md"),
    ("array-long", "feature", "5.4", r"(?<![\w>$:])array\s*\(", "array(...)  ->  [...]", "php-7.md"),
    ("nested-ternary", "deprecation", "7.4", NESTED_TERNARY, "unparenthesised nested ternary (fatal in 8.0)", "php-7.md"),
    ("curly-offset", "deprecation", "7.4", r"(?:\$\w+|->\w+|\])\{", "$str{0} offset access (removed 8.0)", "php-7.md"),
    # ---- 8.0 ----
    ("str-contains", "feature", "8.0", r"\b(?:strpos|mb_strpos)\s*" + ARGS + r"\s*(?:!==|===|!=|==)\s*false\b|\bfalse\s*(?:!==|===)\s*(?:strpos|mb_strpos)\s*\(", "strpos(...) !== false  ->  str_contains()", "php-8.0.md"),
    ("str-starts-with", "feature", "8.0", r"\bstrpos\s*" + ARGS + r"\s*===\s*0\b|\bsubstr\s*\([^;]*?,\s*0\s*,\s*(?:strlen\([^)]*\)|\d+)\s*\)\s*(?:===?|!==?)", "strpos(...) === 0 / substr(...,0,n) ==  ->  str_starts_with()", "php-8.0.md"),
    ("str-ends-with", "feature", "8.0", r"\b" + SUBSTR_FROM_END + r"\s*(?:===?|!==?)|(?:===?|!==?)\s*" + SUBSTR_FROM_END, "substr($s, -n) ===  ->  str_ends_with()", "php-8.0.md"),
    ("class-on-object", "feature", "8.0", r"\bget_class\s*\(\s*\$\w+", "get_class($obj)  ->  $obj::class", "php-8.0.md"),
    ("get-debug-type", "feature", "8.0", r"is_object\s*\(\s*(\$\w+)\s*\)\s*\?\s*get_class\s*\(\s*\1\s*\)\s*:\s*gettype", "is_object ? get_class : gettype  ->  get_debug_type()", "php-8.0.md"),
    ("match-expression", "feature", "8.0", r"\bswitch\s*\(", "switch  ->  match (only when every arm returns/assigns one value)", "php-8.0.md"),
    ("nullsafe", "feature", "8.0", r"(\$[\w\->]+)\s*(?:!==\s*null|!=\s*null)\s*\?\s*\1->|\$\w+\s*\?\s*\$\w+->\w+\(\)\s*:\s*null", "$a !== null ? $a->b() : null  ->  $a?->b()", "php-8.0.md"),
    ("throw-expression", "feature", "8.0", r"if\s*\(\s*(?:!|null\s*===|\$\w+\s*===\s*null)[^)]*\)\s*\{?\s*\n?\s*throw\b", "if (!$x) throw ...  ->  $x ?? throw / ?: throw (only if it reads better)", "php-8.0.md"),
    ("catch-no-var", "feature", "8.0", r"catch\s*\(\s*[\w\\|]+\s+\$(\w+)\s*\)\s*\{\s*(?:\}|return|continue|break)", "catch (E $unused)  ->  catch (E)", "php-8.0.md"),
    ("is-resource-handle", "deprecation", "8.0", r"\bis_resource\s*\(\s*\$\w*(?:curl|ch|img|image|gd|socket|xml|parser|zip|ssl|key)", "is_resource() on curl/gd/socket/xml handle (objects since 8.0, check now always false)", "php-8.0.md"),
    ("required-after-optional", "deprecation", "8.0", r"function\s+\w*\s*\([^)]*\$\w+\s*=\s*[^,)]+,\s*(?:[\w\\?]+\s+)?\$\w+\s*[,)]", "required parameter after optional (deprecated 8.0)", "php-8.0.md"),
    # ---- 8.1 ----
    ("first-class-callable", "feature", "8.1", r"Closure::fromCallable\s*\(|\[\s*\$this\s*,\s*['\"]\w+['\"]\s*\]|\[\s*(?:self|static)::class\s*,\s*['\"]\w+['\"]\s*\]", "Closure::fromCallable / [$this, 'm']  ->  $this->m(...)", "php-8.1.md"),
    ("never-return", "feature", "8.1", r"@return\s+(?:never|no-return|never-returns)\b", "@return never  ->  native never return type", "php-8.1.md"),
    ("array-is-list", "feature", "8.1", r"array_keys\s*\(\s*(\$\w+)\s*\)\s*===\s*range\s*\(\s*0", "array_keys($a) === range(0, ...)  ->  array_is_list()", "php-8.1.md"),
    ("new-in-initializer", "feature", "8.1", r"\$\w+\s*=\s*null\s*\)[^{]*\{[^}]*\$this->\w+\s*=\s*\$\w+\s*\?\?\s*new\b", "?Foo $x = null ... $x ?? new Foo  ->  Foo $x = new Foo()", "php-8.1.md"),
    ("octal-literal", "feature", "8.1", r"(?<![\w.$])0[0-7]{2,}\b", "0755  ->  0o755 (style, optional)", "php-8.1.md"),
    ("filter-sanitize-string", "deprecation", "8.1", r"FILTER_SANITIZE_STRING|FILTER_SANITIZE_STRIPPED", "FILTER_SANITIZE_STRING deprecated 8.1", "php-8.1.md"),
    ("strftime", "deprecation", "8.1", r"\b(?:strftime|gmstrftime|date_sunrise|date_sunset|mhash\w*)\s*\(", "strftime()/gmstrftime()/date_sunrise()/mhash deprecated 8.1", "php-8.1.md"),
    ("serializable", "deprecation", "8.1", r"implements[^{]*\bSerializable\b", "Serializable without __serialize/__unserialize deprecated 8.1", "php-8.1.md"),
    ("null-to-internal", "deprecation", "8.1", r"\b(?:strlen|trim|ltrim|rtrim|str_replace|htmlspecialchars|strtolower|strtoupper|explode|substr|strpos|preg_match|preg_replace|urlencode|base64_decode|json_decode|mb_strlen|ucfirst)\s*\(\s*\$\w+(?:->\w+|\[[^\]]+\])*\s*\?\?\s*null", "passing null to non-nullable internal param deprecated 8.1 (also check nullable getters by hand)", "php-8.1.md"),
    ("return-type-will-change", "deprecation", "8.1", r"#\[\\?ReturnTypeWillChange\]", "#[ReturnTypeWillChange] marks a missing tentative return type; add the real type when floor allows", "php-8.1.md"),
    # ---- 8.2 ----
    ("string-interp-dollar-brace", "deprecation", "8.2", None, "\"${var}\" interpolation deprecated 8.2  ->  \"{$var}\"", "php-8.2.md"),
    ("utf8-encode", "deprecation", "8.2", r"\butf8_(?:encode|decode)\s*\(", "utf8_encode/utf8_decode deprecated 8.2  ->  mb_convert_encoding()", "php-8.2.md"),
    ("partial-callable", "deprecation", "8.2", r"['\"](?:self|parent|static)::\w+['\"]|\[\s*['\"](?:self|parent|static)['\"]\s*,", "'self::method' style callables deprecated 8.2", "php-8.2.md"),
    ("allow-dynamic-props", "deprecation", "8.2", None, "property assigned without declaration: dynamic properties deprecated 8.2  ->  declare it (or #[\\AllowDynamicProperties])", "php-8.2.md"),
    ("sensitive-parameter", "feature", "8.2", None, "secret-looking parameter  ->  #[\\SensitiveParameter]", "php-8.2.md"),
    ("random-ext", "feature", "8.2", r"\b(?:mt_rand|rand|mt_srand|srand)\s*\(", "mt_rand()/rand()  ->  random_int() or Random\\Randomizer (seedable: Randomizer + engine)", "php-8.2.md"),
    # ---- 8.3 ----
    ("json-validate", "feature", "8.3", r"json_decode\s*\([^;]*\)\s*;\s*\n?\s*(?:return\s+)?json_last_error\s*\(\s*\)\s*===?\s*JSON_ERROR_NONE", "json_decode + json_last_error just to validate  ->  json_validate()", "php-8.3.md"),
    ("override-attr", "feature", "8.3", r"(?i)@inheritdoc\b", "overriding method  ->  #[\\Override] (verify parent really defines it)", "php-8.3.md"),
    ("typed-class-const", "feature", "8.3", None, "untyped class constant  ->  const string FOO = ... (optional, best on interfaces/non-final)", "php-8.3.md"),
    ("dynamic-class-const", "feature", "8.3", r"\bconstant\s*\(\s*(?:self|static|[\w\\]+)::class\s*\.\s*['\"]::['\"]", "constant(Foo::class.'::'.$n)  ->  Foo::{$n}", "php-8.3.md"),
    ("get-class-no-args", "deprecation", "8.3", r"\b(?:get_class|get_parent_class)\s*\(\s*\)", "get_class()/get_parent_class() without args deprecated 8.3  ->  self::class / parent::class", "php-8.3.md"),
    # ---- 8.4 ----
    ("implicit-nullable", "deprecation", "8.4", None, "Type $x = null without ? deprecated 8.4  ->  ?Type $x = null (works on 7.1+); A|B|null for unions (8.0+), (A&B)|null for intersections (8.2+)", "php-8.4.md"),
    ("array-find", "feature", "8.4", r"\bforeach\s*" + ARGS + r"\s*\{\s*if\s*" + ARGS + r"\s*(?:\{\s*)?return\s+(?:\$\w+|true|false)\s*;", "foreach + if + return  ->  array_find / array_any / array_all", "php-8.4.md"),
    ("array-filter-first", "feature", "8.4", r"(?:reset|current)\s*\(\s*array_filter\s*\(|array_values\s*\(\s*array_filter\s*\([^;]*\)\s*\)\s*\[\s*0\s*\]", "first element of array_filter()  ->  array_find()", "php-8.4.md"),
    ("new-without-parens", "feature", "8.4", r"\(\s*new\s+[\w\\]+\s*\([^()]*\)\s*\)\s*->", "(new Foo())->bar()  ->  new Foo()->bar()", "php-8.4.md"),
    ("mb-trim", "feature", "8.4", r"preg_replace\s*\(\s*['\"]/\^\[?\\s|\btrim\s*\(\s*\$\w+\s*,\s*['\"]\\x\{?(?:A0|00A0)", "regex/unicode trim  ->  mb_trim()", "php-8.4.md"),
    ("mb-ucfirst", "feature", "8.4", r"mb_strtoupper\s*\(\s*mb_substr\s*\(\s*\$\w+\s*,\s*0\s*,\s*1", "mb_strtoupper(mb_substr(..,0,1)).. ->  mb_ucfirst()", "php-8.4.md"),
    ("deprecated-attr", "feature", "8.4", r"@deprecated\b", "@deprecated docblock  ->  also #[\\Deprecated] so callers get a runtime notice (functions/methods/class consts only)", "php-8.4.md"),
    ("asymmetric-visibility", "feature", "8.4", r"public\s+function\s+get(\w+)\s*\(\s*\)\s*:\s*[\w\\?|]+\s*\{\s*return\s+\$this->\w+\s*;\s*\}", "trivial getter over private prop  ->  public private(set) property (BC break for libraries)", "php-8.4.md"),
    ("e-strict", "deprecation", "8.4", r"\bE_STRICT\b", "E_STRICT deprecated 8.4 (no-op since 8.0)", "php-8.4.md"),
    ("user-error", "deprecation", "8.4", r"trigger_error\s*\([^;]*E_USER_ERROR", "trigger_error(E_USER_ERROR) deprecated 8.4  ->  throw an exception", "php-8.4.md"),
    # ---- 8.5 ----
    ("array-first-last", "feature", "8.5", r"(\$\w+(?:->\w+)*)\s*\[\s*array_key_(?:first|last)\s*\(\s*\1\s*\)\s*\]|\bend\s*\(\s*\$\w+\s*\)|array_values\s*\(\s*\$\w+\s*\)\s*\[\s*0\s*\]|\breset\s*\(\s*\$\w+\s*\)", "$a[array_key_first($a)] / reset() / end()  ->  array_first() / array_last()", "php-8.5.md"),
    ("pipe-operator", "feature", "8.5", r"(?<!new\s)\b" + CALL + r"\s*" + CALL + r"\s*" + CALL, "3+ nested single-arg calls  ->  |> pipe (style, suggest only)", "php-8.5.md"),
    ("clone-with", "feature", "8.5", r"\$\w+\s*=\s*clone\s+\$this\s*;\s*\n\s*\$\w+->\w+\s*=", "clone $this + assign (withers)  ->  clone($this, ['prop' => $v])", "php-8.5.md"),
    ("backtick-exec", "deprecation", "8.5", None, "backtick shell exec deprecated 8.5  ->  shell_exec()", "php-8.5.md"),
    ("non-canonical-cast", "deprecation", "8.5", r"(?i)\(\s*(?:boolean|integer|double|binary)\s*\)", "(boolean)/(integer)/(double)/(binary) casts deprecated 8.5  ->  (bool)/(int)/(float)/(string)", "php-8.5.md"),
    ("case-semicolon", "deprecation", "8.5", r"^[ \t]*case\b(?:[^:;\n]|::)+;|^[ \t]*default\s*;", "case X; with semicolon deprecated 8.5  ->  case X:", "php-8.5.md"),
    ("sleep-wakeup", "deprecation", "8.5", r"function\s+__(?:sleep|wakeup)\s*\(", "__sleep/__wakeup soft-deprecated 8.5  ->  __serialize/__unserialize", "php-8.5.md"),
    ("null-array-offset", "deprecation", "8.5", r"(?<=[\w\])}])\[\s*null\s*\]|\barray_key_exists\s*\(\s*null\s*,", "null as array offset deprecated 8.5", "php-8.5.md"),
    # ---- 8.6 ----
    ("partial-application", "feature", "8.6", r"\bfn\s*\(\s*\$(\w+)\s*\)\s*=>\s*[\w\\]+\s*\((?:[^()]|\([^()]*\))*\$\1\b(?:[^()]|\([^()]*\))*\)\s*[,)]", "fn($x) => f($x, 'a')  ->  f(?, 'a') partial application", "php-8.6.md"),
    ("clamp", "feature", "8.6", r"\b(?:max\s*\([^;]*?min\s*\(|min\s*\([^;]*?max\s*\()", "min(max($v, $lo), $hi)  ->  clamp($v, $lo, $hi)", "php-8.6.md"),
    ("readonly-default", "feature", "8.6", r"readonly\s+[\w\\?|]+\s+\$\w+\s*;", "readonly prop set to a constant in the ctor  ->  readonly default value (verify ctor assigns a literal)", "php-8.6.md"),
    ("type-alias-funcs", "deprecation", "8.6", r"\b(?:is_double|is_long|is_integer|doubleval)\s*\(", "is_double/is_long/is_integer/doubleval deprecated 8.6  ->  is_float/is_int/floatval", "php-8.6.md"),
    ("spl-object-hash", "deprecation", "8.6", r"\bspl_object_hash\s*\(", "spl_object_hash() deprecated 8.6  ->  spl_object_id() (int, not string)", "php-8.6.md"),
    ("strcoll", "deprecation", "8.6", r"\bstrcoll\s*\(|\bSORT_LOCALE_STRING\b", "strcoll()/SORT_LOCALE_STRING deprecated 8.6  ->  Collator", "php-8.6.md"),
    ("mb-ereg", "deprecation", "8.6", r"\bmb_(?:ereg\w*|eregi\w*|split|regex_encoding|regex_set_options)\s*\(", "mbstring regex functions deprecated 8.6  ->  preg_* with /u", "php-8.6.md"),
    ("metaphone", "deprecation", "8.6", r"\bmetaphone\s*\(", "metaphone() deprecated 8.6", "php-8.6.md"),
    ("define-case-insensitive", "deprecation", "8.6", r"\bdefine\s*\([^;]*,\s*(?:true|false)\s*\)\s*;", "define() third argument deprecated 8.6  ->  drop it", "php-8.6.md"),
    ("return-in-finally", "deprecation", "8.6", r"\bfinally\s*\{[^{}]*\breturn\b", "return inside finally deprecated 8.6", "php-8.6.md"),
    ("debuginfo-nullable", "deprecation", "8.6", r"function\s+__debugInfo\s*\(\s*\)\s*:\s*\?array", "__debugInfo(): ?array deprecated 8.6  ->  : array", "php-8.6.md"),
    ("splfileobject-csv", "deprecation", "8.6", r"->(?:fgetcsv|fputcsv|setCsvControl|getCsvControl)\s*\(", "SplFileObject CSV methods deprecated 8.6  ->  fgetcsv()/fputcsv() on a stream (check the receiver is SplFileObject)", "php-8.6.md"),
    ("mysqli-stmt-init", "deprecation", "8.6", r"\b(?:mysqli_stmt_init|mysqli_get_charset)\s*\(|->(?:stmt_init|get_charset)\s*\(", "mysqli stmt_init()/get_charset() deprecated 8.6  ->  prepare() / character_set_name()", "php-8.6.md"),
    ("const-namespace", "deprecation", "8.6", r"(?i)\bconst\s+namespace\s*=", "class constant named namespace deprecated 8.6", "php-8.6.md"),
    # ---- found by dedicated routines ----
    ("constructor-promotion", "feature", "8.0", None, "ctor params copied 1:1 into props  ->  constructor property promotion", "php-8.0.md"),
    ("readonly-property", "feature", "8.1", None, "@readonly/@immutable docblock  ->  native readonly property", "php-8.1.md"),
    ("enum-candidate", "feature", "8.1", None, "group of prefixed constants  ->  backed enum", "php-8.1.md"),
    ("readonly-class", "feature", "8.2", None, "all props readonly  ->  readonly class", "php-8.2.md"),
]

# Deprecations that became compile errors: release from which such code no longer runs.
# At or above that floor the construct cannot be in the code base, so every hit would be false.
REMOVED_IN = {"nested-ternary": "8.0", "curly-offset": "8.0"}

# What each regex rule is matched against. Default: code only (comments, string bodies, inline HTML blanked).
NEEDS_STRINGS = {"null-coalescing", "null-coalescing-assign", "first-class-callable", "partial-callable",
                 "dynamic-class-const", "mb-trim"}
DOCBLOCK_ONLY = {"never-return", "override-attr", "deprecated-attr"}
CODE_AND_DOCBLOCK = {"typed-property"}
MULTILINE = {"case-semicolon"}

CTOR = re.compile(r"function\s+__construct\s*\(([^)]*(?:\([^)]*\)[^)]*)*)\)\s*\{(.*?)\n\s{0,8}\}", re.S)
SECRET_PARAM = re.compile(r"^(?:password|passwd|secret|token|apiKey|api_key|privateKey|private_key|pin)$")


# Feature rules whose replacement API a symfony/polyfill-phpXY provides
# (checked against the polyfill packages' bootstrap.php and stubs, Dec 2026:
# php73 1.x, php80-php83 1.x, php84 1.43, php85 1.44, php86 1.44.1).
# Value: note shown with the hit, or "" for a full functional backport.
POLYFILLABLE = {
    "array-key-first-last": "",
    "str-contains": "",
    "str-starts-with": "",
    "str-ends-with": "",
    "get-debug-type": "",
    "array-is-list": "",
    "sensitive-parameter": "attribute class only: no redaction in stack traces below 8.2",
    "json-validate": "",
    "override-attr": "attribute class only: the engine does not check it below 8.3",
    "array-find": "",
    "array-filter-first": "",
    "mb-trim": "",
    "mb-ucfirst": "",
    "deprecated-attr": "attribute class only: no runtime deprecation notice below 8.4",
    "array-first-last": "",
    "clamp": "",
}


def polyfill_pkg(version):
    return "symfony/polyfill-php" + version.replace(".", "")


def ver(s):
    """'8.2' or '8.2.1' -> (8, 2)."""
    m = re.match(r"\s*v?(\d+)\.(\d+)", s)
    if not m:
        raise ValueError(f"not a PHP version: {s!r} (expected X.Y)")
    return (int(m.group(1)), int(m.group(2)))


# ---- Lexer: tell code from comments, strings and inline HTML ----------------

OPEN_TAG = re.compile(r"<\?(?:php\b|=|(?=\s))", re.I)
CODE_STOP = re.compile(r"//|#|/\*|'|\"|`|<<<|\?>")
LINE_COMMENT_END = re.compile(r"\n|\?>")
SQ_STOP = re.compile(r"\\|'")
INTERP_STOP = {'"': re.compile(r'\\|"|\$\{|\{\$'), "`": re.compile(r"\\|`|\$\{|\{\$"), "": re.compile(r"\\|\$\{|\{\$")}
BRACE_STOP = re.compile(r"[{}'\"]")
HEREDOC_OPEN = re.compile(r"<<<[ \t]*(['\"]?)([^\W\d]\w*)\1[ \t]*\r?\n")
BRACES = re.compile(r"[{}]")
PARENS = re.compile(r"[()]")


def blank(chunk):
    """Same length, same newlines, everything else a space."""
    return "\n".join(" " * len(line) for line in chunk.split("\n"))


def sq_end(text, i, end):
    """Offset of the quote closing the single-quoted string whose body starts at i."""
    while True:
        m = SQ_STOP.search(text, i, end)
        if not m:
            return end
        if m.group() == "'":
            return m.start()
        i = m.end() + 1


class Source:
    """One PHP file split into code, comment, string and html segments.

    view() blanks the segment kinds a rule must not see. Offsets and line numbers
    stay those of the original text.
    """

    def __init__(self, text):
        self.text = text
        self.segments = []  # (start, end, kind): kind is html, code, comment or string
        self.dollar_brace = []  # offsets of ${ inside interpolated strings
        self.backticks = []  # offsets of backtick shell-exec operators
        self._views = {}
        self._classes = None
        self._lex()
        self._line_starts = [0] + [m.end() for m in re.finditer(r"\n", text)]
        self.lines = text.split("\n")

    def line(self, offset):
        return bisect.bisect_right(self._line_starts, offset)

    def snippet(self, line):
        return self.lines[line - 1].strip()[:160]

    def view(self, *keep):
        if keep not in self._views:
            self._views[keep] = "".join(self.text[s:e] if kind in keep else blank(self.text[s:e]) for s, e, kind in self.segments)
        return self._views[keep]

    @property
    def code(self):
        return self.view("code")

    def _interp(self, i, stop, end):
        """Scan an interpolated string body from i. Returns the offset of its terminator, or end."""
        text = self.text
        while True:
            m = stop.search(text, i, end)
            if not m:
                return end
            tok = m.group()
            if tok == "\\":
                i = m.end() + 1
            elif tok == "${":
                self.dollar_brace.append(m.start())
                i = self._braces(m.start() + 1, end)
            elif tok == "{$":
                i = self._braces(m.start(), end)
            else:
                return m.start()

    def _braces(self, start, end):
        """Offset just past the } closing the { at start. Quoted strings inside are skipped."""
        text, depth, i = self.text, 0, start
        while True:
            m = BRACE_STOP.search(text, i, end)
            if not m:
                return min(start + 1, end)  # unbalanced: the { was plain text
            c, i = m.group(), m.end()
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return i
            elif c == "'":
                i = min(sq_end(text, i, end) + 1, end)
            else:
                i = min(self._interp(i, INTERP_STOP['"'], end) + 1, end)

    def _lex(self):
        text, n, pos = self.text, len(self.text), 0
        add = self.segments.append
        while pos < n:
            m = OPEN_TAG.search(text, pos)
            if not m:
                add((pos, n, "html"))
                return
            add((pos, m.start(), "html"))
            start, pos = m.start(), m.end()  # start of the code segment being built
            while pos < n:
                m = CODE_STOP.search(text, pos)
                if not m:
                    pos = n
                    break
                tok, at = m.group(), m.start()
                if tok == "?>":
                    pos = m.end()
                    break
                if tok == "#" and text.startswith("#[", at):
                    pos = at + 1  # attribute
                    continue
                if tok in ("//", "#", "/*"):
                    if tok == "/*":
                        close = text.find("*/", at + 2)
                        stop = n if close < 0 else close + 2
                    else:
                        close = LINE_COMMENT_END.search(text, at)
                        stop = close.start() if close else n
                    add((start, at, "code"))
                    add((at, stop, "comment"))
                    start = pos = stop
                    continue
                # Strings: delimiters stay code, the body becomes a string segment
                if tok == "<<<":
                    opener = HEREDOC_OPEN.match(text, at)
                    if not opener:
                        pos = at + 3
                        continue
                    body = opener.end()
                    closer = re.compile(r"^[ \t]*" + re.escape(opener.group(2)) + r"(?!\w)", re.M).search(text, body)
                    stop = closer.start() if closer else n
                    after = closer.end() if closer else n
                    if opener.group(1) != "'":
                        self._interp(body, INTERP_STOP[""], stop)
                elif tok == "'":
                    body = at + 1
                    stop = sq_end(text, body, n)
                    after = min(stop + 1, n)
                else:
                    if tok == "`":
                        self.backticks.append(at)
                    body = at + 1
                    stop = self._interp(body, INTERP_STOP[tok], n)
                    after = min(stop + 1, n)
                add((start, body, "code"))
                add((body, stop, "string"))
                start, pos = stop, after
            add((start, pos, "code"))

    @property
    def classes(self):
        if self._classes is None:
            self._classes = class_likes(self.code)
        return self._classes


# ---- Structure helpers on the code view ---------------------------------------

def paren_end(code, i):
    """Offset just past the ) closing the ( at i, or -1."""
    depth = 0
    for m in PARENS.finditer(code, i):
        depth += 1 if m.group() == "(" else -1
        if depth == 0:
            return m.end()
    return -1


def brace_end(code, i):
    """Offset just past the } closing the { at i. End of text if it never closes."""
    depth = 0
    for m in BRACES.finditer(code, i):
        depth += 1 if m.group() == "{" else -1
        if depth == 0:
            return m.end()
    return len(code)


def blank_nested(text, pairs):
    """Blank what sits inside top-level bracket pairs of the given kind, e.g. "{}". Brackets stay."""
    out, last, depth, opened = [], 0, 0, 0
    for m in re.finditer("[" + re.escape(pairs) + "]", text):
        if m.group() == pairs[0]:
            if depth == 0:
                opened = m.end()
            depth += 1
        elif depth:
            depth -= 1
            if depth == 0:
                out += [text[last:opened], blank(text[opened:m.start()])]
                last = m.start()
    if depth:
        out += [text[last:opened], blank(text[opened:])]
    else:
        out.append(text[last:])
    return "".join(out)


FUNC = re.compile(r"(?<![\w$\\])(?<!->)(?<!::)(?:function\b\s*&?\s*\w*|fn\b\s*&?)\s*\(")
PARAM = re.compile(r"(?P<type>[^$=]*?)\s*&?\s*(?:\.\.\.)?\s*\$(?P<name>\w+)\s*(?:=\s*(?P<default>.*))?$", re.S)
PARAM_PREFIX = re.compile(r"\s*(?:#\[(?:[^\[\]]|\[[^\[\]]*\])*\]\s*)*((?:(?:(?:public|protected|private)(?:\(set\))?|readonly|final)\s+)*)", re.I)


def parameters(code):
    """Every parameter of every function, method, closure and arrow function.

    Yields (offset of the type or variable, text before it (attributes, modifiers), type, name, default).
    """
    for fm in FUNC.finditer(code):
        end = paren_end(code, fm.end() - 1)
        if end < 0:
            continue
        start, depth = fm.end(), 0
        cuts = [start - 1]
        for m in re.finditer(r"[()\[\]{},]", code[start:end - 1]):
            c = m.group()
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif depth == 0:
                cuts.append(start + m.start())
        cuts.append(end - 1)
        for a, b in zip(cuts, cuts[1:]):
            raw = code[a + 1:b]
            prefix = PARAM_PREFIX.match(raw)
            pm = PARAM.match(raw, prefix.end())
            if pm:
                at = a + 1 + prefix.end() + (len(pm.group("type")) - len(pm.group("type").lstrip()))
                yield at, raw[:prefix.end()], pm.group("type").strip(), pm.group("name"), pm.group("default")


def implicitly_nullable(type_, default):
    """True for `Type $x = null` where Type does not already allow null."""
    t = re.sub(r"\s+", "", type_).lower()
    if not t or default is None or default.strip().lower() != "null":
        return False
    return not (t.startswith("?") or t == "mixed" or "null" in t.split("|"))


PROMOTED = re.compile(r"\b(?:public|protected|private|readonly)\b", re.I)
PRIVATE = re.compile(r"\bprivate\b(?!\s*\(\s*set\s*\))", re.I)
STATIC = re.compile(r"\bstatic\b", re.I)


class ClassLike:
    def __init__(self, code, kind, name, start, head, body_start, body_end):
        self.kind, self.name, self.start = kind, name, start
        self.body_start, self.body_end = body_start, body_end
        # Text that sits directly in the body: method bodies and property hooks blanked
        self.flat = blank_nested(code[body_start:body_end], "{}")
        outside_parens = blank_nested(self.flat, "()")
        m = re.search(r"\bextends\s+\\?([\w\\]+)", head)
        self.parent = m.group(1).split("\\")[-1] if m and kind == "class" else None
        self.traits = [t.strip().split("\\")[-1] for u in re.findall(r"(?:^|[;{}])\s*use\s+([\w\\,\s]+)", outside_parens)
                       for t in u.split(",") if t.strip()]
        # A variable directly in the body and outside parentheses is a property declaration.
        # Static ones don't count: $this->x = ... next to a static $x still creates a property.
        self.props, self.private = set(), set()  # private: the ones a child class cannot reach
        declarations = [(s, re.findall(r"\$(\w+)", s)) for s in re.split(r"[;{}]", outside_parens) if not STATIC.search(s)]
        ctor = re.search(r"\bfunction\s+__construct\s*\(", self.flat, re.I)
        if ctor:
            # promoted constructor parameters are declarations too
            signature = self.flat[ctor.start():max(paren_end(self.flat, ctor.end() - 1), ctor.end())]
            declarations += [(prefix, [name]) for _, prefix, _, name, _ in parameters(signature) if PROMOTED.search(prefix)]
        for modifiers, names in declarations:
            self.props.update(names)
            if PRIVATE.search(modifiers):
                self.private.update(names)
        before = re.split(r"[;{}]", code[max(0, start - 400):start])[-1]
        self.dynamic_ok = bool("AllowDynamicProperties" in before or (self.parent or "").lower() == "stdclass"
                               or re.search(r"\bfunction\s+&?\s*__set\s*\(", self.flat, re.I))


CLASS_KW = re.compile(r"(?<![\w$\\])(?<!->)(?<!::)(class|interface|trait|enum)\b")
CLASS_NAME = re.compile(r"\s+([A-Za-z_]\w*)")
CLASS_HEAD = re.compile(r"[^{};()]*\{")


def class_likes(code):
    """Class, interface, trait and enum declarations, anonymous classes included."""
    out = []
    for m in CLASS_KW.finditer(code):
        kind, i, name = m.group(1), m.end(), None
        nm = CLASS_NAME.match(code, i)
        if nm and nm.group(1) not in ("extends", "implements"):
            name, i = nm.group(1), nm.end()
        elif kind != "class" or not re.search(r"\bnew\s+(?:readonly\s+)?$", code[max(0, m.start() - 40):m.start()]):
            continue  # only a class can be anonymous, and only after `new`
        else:
            args = re.compile(r"\s*\(").match(code, i)
            if args:
                i = paren_end(code, args.end() - 1)
                if i < 0:
                    continue
        head = CLASS_HEAD.match(code, i)
        if head:
            out.append(ClassLike(code, kind, name, m.start(), head.group(), head.end(), brace_end(code, head.end() - 1) - 1))
    return out


PROP = r"\$this\s*->\s*(\w+)"
INDEX = r"\[(?:[^\[\]]|\[[^\[\]]*\])*\]"
# $this->x = ..., $this->x[] = ..., $this->x ??= ..., $this->x++ and ++$this->x. Not ==, => or ->.
# Not seen: [$this->x, $this->y] = ..., foreach (... as $this->x), &$this->x, $this->$name and writes through another variable.
PROP_WRITE = re.compile(PROP + r"\s*(?:" + INDEX + r"\s*)*(?:(?:\?\?|\*\*|<<|>>|[.+\-*/%|&^])?=(?![=>])|\+\+|--)|(?:\+\+|--)\s*" + PROP)


def writable_props(c, by_name):
    """What a class or trait can assign to without creating a property.

    Only this file is known. Returns (properties, dynamic properties allowed,
    a parent is defined elsewhere, a trait is defined elsewhere).
    """
    props, allowed, outside_parent, outside_trait = set(), False, False, False
    seen, inherited = set(), False
    while c is not None and c not in seen:
        todo = [c]
        while todo:  # the class and the traits it uses
            x = todo.pop()
            if x in seen:
                continue
            seen.add(x)
            allowed = allowed or x.dynamic_ok
            props |= x.props - x.private if inherited else x.props
            for t in x.traits:
                if t in by_name:
                    todo.append(by_name[t])
                else:
                    outside_trait = True
        outside_parent = outside_parent or bool(c.parent and c.parent not in by_name)
        c, inherited = by_name.get(c.parent), True
    return props, allowed, outside_parent, outside_trait


def dynamic_property_writes(code, classes):
    """(offset, property, note) for each first write to a property its class does not declare."""
    by_name = {c.name: c for c in classes if c.name}
    hits = []
    for c in classes:
        if c.kind not in ("class", "trait"):
            continue
        declared, allowed, outside_parent, outside_trait = writable_props(c, by_name)
        if allowed:
            continue
        # its own code: nested anonymous classes have their own $this
        own = code[c.body_start:c.body_end]
        for inner in classes:
            if inner is not c and c.body_start <= inner.start < c.body_end:
                a, b = inner.body_start - c.body_start, inner.body_end - c.body_start
                own = own[:a] + blank(own[a:b]) + own[b:]
        if c.kind == "trait":
            note = " (trait: check the classes using it declare it)"
        elif outside_parent and outside_trait:
            note = " (class extends a parent and uses a trait: check they declare it)"
        elif outside_parent:
            note = " (class extends a parent: check parent declares it)"
        elif outside_trait:
            note = " (class uses a trait: check the trait declares it)"
        else:
            note = ""
        seen = set()
        for m in PROP_WRITE.finditer(own):
            name = m.group(1) or m.group(2)
            if name not in declared and name not in seen:
                seen.add(name)
                hits.append((c.body_start + m.start(), name, note))
    return hits


def enum_case(classes, at):
    """True if the keyword at this offset sits directly in an enum body, where `case X;` declares a case."""
    return any(c.kind == "enum" and c.body_start <= at < c.body_end and not c.flat[at - c.body_start].isspace() for c in classes)


def scan_file(path, text, active):
    src = Source(text)
    code = src.code
    ids = {r[0] for r in active}
    hits = []  # (offset, rule id, snippet or None for the source line)

    for rid, kind, v, rx, msg, ref in active:
        if rx is None:
            continue
        if rid in NEEDS_STRINGS:
            subject = src.view("code", "string")
        elif rid in DOCBLOCK_ONLY:
            subject = src.view("comment")
        elif rid in CODE_AND_DOCBLOCK:
            subject = src.view("code", "comment")
        else:
            subject = code
        for m in re.finditer(rx, subject, re.M if rid in MULTILINE else 0):
            if rid == "case-semicolon" and enum_case(src.classes, m.start() + len(m.group()) - len(m.group().lstrip())):
                continue  # enum cases end with a semicolon by design
            hits.append((m.start(), rid, None))

    if "string-interp-dollar-brace" in ids:
        first = {}  # one hit per line: each line needs its own edit
        for o in src.dollar_brace:
            first.setdefault(src.line(o), o)
        hits += [(o, "string-interp-dollar-brace", None) for o in first.values()]

    if "backtick-exec" in ids:
        hits += [(o, "backtick-exec", None) for o in src.backticks]

    if "implicit-nullable" in ids or "sensitive-parameter" in ids:
        for at, prefix, type_, name, default in parameters(code):
            if "implicit-nullable" in ids and implicitly_nullable(type_, default):
                hits.append((at, "implicit-nullable", None))
            if "sensitive-parameter" in ids and SECRET_PARAM.match(name) and "SensitiveParameter" not in prefix + type_:
                hits.append((at, "sensitive-parameter", None))

    if "typed-class-const" in ids:
        for c in src.classes:
            for m in re.finditer(r"\bconst\s+[A-Za-z_]\w*\s*=", c.flat):
                hits.append((c.body_start + m.start(), "typed-class-const", None))

    if "constructor-promotion" in ids:
        for cm in CTOR.finditer(code):
            params, body = cm.group(1), cm.group(2)
            pnames = set(re.findall(r"\$(\w+)", params))
            assigned = re.findall(r"\$this->(\w+)\s*=\s*\$(\w+)\s*;", body)
            plain = [a for a, b in assigned if a == b and b in pnames]
            if plain and "public function __construct" not in params:
                hits.append((cm.start(), "constructor-promotion", f"__construct assigns {len(plain)} param(s) straight to props: {', '.join(plain[:6])}"))

    if "readonly-class" in ids:
        props = re.findall(r"(?:public|protected|private)\s+(readonly\s+)?(?:static\s+)?(?:\??[\w\\|]+\s+)?\$\w+\s*[;=,)]", code)
        decls = list(re.finditer(r"^[ \t]*(?:final\s+)?(?:abstract\s+)?(?:readonly\s+)?class\s+\w+", code, re.M))
        if len(decls) == 1 and len(props) >= 2 and all(props) and "readonly class" not in decls[0].group() and not re.search(r"(?:public|protected|private)\s+static", code):
            hits.append((decls[0].end(), "readonly-class", "every property is readonly  ->  readonly class"))

    if "readonly-property" in ids:
        for m in re.finditer(r"@(?:psalm-|phpstan-)?readonly\b|@immutable\b", src.view("comment")):
            hits.append((m.start(), "readonly-property", None))

    if "enum-candidate" in ids:
        consts = re.findall(r"const\s+([A-Z][A-Z0-9]*)_[A-Z0-9_]+\s*=\s*['\"\d]", code)
        for prefix, n in Counter(consts).items():
            if n >= 3:
                m = re.search(rf"const\s+{prefix}_", code)
                hits.append((m.start(), "enum-candidate", f"{n} constants share prefix {prefix}_  ->  backed enum (BC break if public API)"))

    if "allow-dynamic-props" in ids:
        for at, name, note in dynamic_property_writes(code, src.classes):
            hits.append((at, "allow-dynamic-props", f"$this->{name} assigned but not declared in this file{note}"))

    out, seen = [], set()
    for at, rid, snippet in sorted(hits, key=lambda h: h[0]):
        line = src.line(at)
        if snippet is None:
            if (rid, line) in seen and rid == "sensitive-parameter":
                continue  # one hit per signature line, as before
            seen.add((rid, line))
            snippet = src.snippet(line)
        out.append((rid, line, snippet))
    return out


def select_rules(floor, ceiling, only=None, rule_filter=None, installed=(), suggest=False):
    """Rules that apply to a floor/ceiling pair. Returns (active, {rule id: polyfill status})."""
    via = {}  # rule id -> polyfill status for rules lifted above the floor
    active = []
    for r in RULES:
        rid, kind, v = r[0], r[1], ver(r[2])
        if only and kind != only:
            continue
        if rule_filter and rid not in rule_filter:
            continue
        if rid in REMOVED_IN and floor >= ver(REMOVED_IN[rid]):
            continue
        if kind == "feature" and v <= floor:
            active.append(r)
        elif kind == "feature" and rid in POLYFILLABLE and (r[2] in installed or suggest):
            via[rid] = "via polyfill" if r[2] in installed else "needs polyfill"
            active.append(r)
        elif kind == "deprecation" and v <= ceiling:
            active.append(r)
    return active, via


def usage(error):
    print(f"error: {error}\n", file=sys.stderr)
    print(__doc__, file=sys.stderr)
    return 2


def scan_paths(paths, active):
    """Walk the paths and scan every PHP file. Returns ({rule id: hits}, files scanned, reported skipped dirs)."""
    results, files, skipped = {}, 0, []
    for p in paths:
        walk = [(os.path.dirname(p), [], [os.path.basename(p)])] if os.path.isfile(p) else os.walk(p)
        for dirpath, dirnames, filenames in walk:
            skipped += [os.path.join(dirpath, d) for d in sorted(dirnames) if d in REPORTED_SKIPS]
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
            for fn in sorted(filenames):
                if not fn.endswith(PHP_EXT):
                    continue
                fp = os.path.join(dirpath, fn)
                try:
                    with open(fp, encoding="utf-8", errors="ignore") as f:
                        text = f.read()
                except OSError:
                    continue
                files += 1
                for rid, ln, snippet in scan_file(fp, text, active):
                    results.setdefault(rid, []).append({"file": fp, "line": ln, "code": snippet})
    return results, files, skipped


def main(argv):
    paths, opts, i = [], {}, 0
    while i < len(argv):
        a = argv[i]
        if a in ("--min", "--max", "--limit", "--only", "--rules", "--polyfills"):
            if i + 1 >= len(argv):
                return usage(f"{a} needs a value")
            opts[a[2:]] = argv[i + 1]
            i += 2
            continue
        if a == "--json":
            opts["json"] = True
        elif a == "--suggest-polyfills":
            opts["suggest_polyfills"] = True
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        elif a.startswith("--"):
            return usage(f"unknown option {a}")
        else:
            paths.append(a)
        i += 1
    if "min" not in opts or not paths:
        return usage("PATH and --min are required")
    try:
        floor = ver(opts["min"])
        ceiling = ver(opts.get("max", "8.6"))
    except ValueError as e:
        return usage(str(e))
    limit = opts.get("limit", "15")
    if not limit.isdigit():
        return usage("--limit takes a number, 0 or more")
    limit = int(limit)
    only = opts.get("only")
    if only not in (None, "feature", "deprecation"):
        return usage("--only takes feature or deprecation")
    rule_filter = set(opts["rules"].split(",")) if opts.get("rules") else None
    unknown = sorted((rule_filter or set()) - {r[0] for r in RULES})
    if unknown:
        return usage(f"unknown rule id: {', '.join(unknown)}")

    installed = set()
    for p in opts.get("polyfills", "").split(","):
        if p.strip():
            try:
                installed.add("%d.%d" % ver(p))
            except ValueError as e:
                return usage(str(e))
    suggest = opts.get("suggest_polyfills", False)
    active, via = select_rules(floor, ceiling, only, rule_filter, installed, suggest)
    floor_s, ceiling_s = "%d.%d" % floor, "%d.%d" % ceiling

    missing = [p for p in paths if not os.path.exists(p)]
    if missing:
        print(f"error: no such path: {', '.join(missing)}", file=sys.stderr)
        return 2
    results, files, skipped = scan_paths(paths, active)

    meta = {r[0]: {"kind": r[1], "version": r[2], "message": r[4], "reference": r[5]} for r in RULES}
    for rid, status in via.items():
        meta[rid]["polyfill"] = {"package": polyfill_pkg(meta[rid]["version"]), "status": status,
                                 "note": POLYFILLABLE[rid]}
    order = sorted(results, key=lambda rid: (meta[rid]["kind"] != "deprecation", rid in via,
                                             via.get(rid, ""), ver(meta[rid]["version"]), rid))
    if opts.get("json"):
        print(json.dumps({"floor": floor_s, "ceiling": ceiling_s, "files_scanned": files,
                          "polyfills": sorted(installed), "skipped_dirs": skipped,
                          "rules": [{"id": rid, **meta[rid], "count": len(results[rid]), "hits": results[rid][:limit]} for rid in order]}, indent=2))
        return 0
    print(f"Scanned {files} PHP files. Floor {floor_s} (features), ceiling {ceiling_s} (deprecations).")
    if skipped:
        more = f" and {len(skipped) - 10} more" if len(skipped) > 10 else ""
        print(f"Skipped dirs (pass one as PATH to scan it): {', '.join(skipped[:10])}{more}.")
    if installed or suggest:
        print(f"Polyfills installed: {', '.join(sorted(installed)) or 'none'}"
              f"{'; showing polyfillable rules that need one' if suggest else ''}.")
    print("Candidates only: verify each against references/ before suggesting.\n")
    for rid in order:
        m = meta[rid]
        hits = results[rid]
        tag = ""
        if m.get("polyfill"):
            pf = m["polyfill"]
            tag = f" [{pf['status']}: {pf['package']}]"
        print(f"[{m['kind']} {m['version']}]{tag} {rid}: {len(hits)} hit(s)  ({m['reference']})")
        print(f"    {m['message']}")
        if m.get("polyfill") and m["polyfill"]["note"]:
            print(f"    note: {m['polyfill']['note']}")
        for h in hits[:limit]:
            print(f"    {h['file']}:{h['line']}  {h['code']}")
        if len(hits) > limit:
            print(f"    ... {len(hits) - limit} more")
        print()
    if not results:
        print("No candidates found.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
