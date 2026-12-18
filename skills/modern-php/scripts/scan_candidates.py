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

Hits are CANDIDATES found by regex. Every hit needs a human/Claude read against
the keep/drop notes in references/ before it becomes a suggestion.
"""
import json
import os
import re
import sys

SKIP_DIRS = {"vendor", "node_modules", ".git", "var", "cache", "storage", "bootstrap",
             "generated", ".idea", "build", "tmp", ".phpunit.cache"}
PHP_EXT = (".php", ".phtml", ".inc", ".module")

# id, kind, version, regex, message, reference file
# kind "feature": version = PHP release that introduced it (needs floor >= version)
# kind "deprecation": version = release that deprecated/removed it (matters if ceiling >= version)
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
    ("nested-ternary", "deprecation", "7.4", r"\?[^:;?]+:[^;?]+\?[^:;]+:", "unparenthesised nested ternary (fatal in 8.0)", "php-7.md"),
    ("curly-offset", "deprecation", "7.4", r"\$\w+\{\s*[\$\d]", "$str{0} offset access (removed 8.0)", "php-7.md"),
    # ---- 8.0 ----
    ("str-contains", "feature", "8.0", r"\b(?:strpos|stripos|mb_strpos)\s*\(.*\)\s*(?:!==|===|!=|==)\s*false|\bfalse\s*(?:!==|===)\s*(?:strpos|mb_strpos)\s*\(", "strpos(...) !== false  ->  str_contains()", "php-8.0.md"),
    ("str-starts-with", "feature", "8.0", r"\bstrpos\s*\([^;]*\)\s*===\s*0\b|\bsubstr\s*\([^;]*?,\s*0\s*,\s*(?:strlen\([^)]*\)|\d+)\s*\)\s*(?:===?|!==?)", "strpos(...) === 0 / substr(...,0,n) ==  ->  str_starts_with()", "php-8.0.md"),
    ("str-ends-with", "feature", "8.0", r"\bsubstr\s*\([^;]*?,\s*-\s*(?:\d+|strlen)", "substr($s, -n) ===  ->  str_ends_with()", "php-8.0.md"),
    ("class-on-object", "feature", "8.0", r"\bget_class\s*\(\s*\$\w+", "get_class($obj)  ->  $obj::class", "php-8.0.md"),
    ("get-debug-type", "feature", "8.0", r"is_object\s*\(\s*(\$\w+)\s*\)\s*\?\s*get_class\s*\(\s*\1\s*\)\s*:\s*gettype", "is_object ? get_class : gettype  ->  get_debug_type()", "php-8.0.md"),
    ("match-expression", "feature", "8.0", r"\bswitch\s*\(", "switch  ->  match (only when every arm returns/assigns one value)", "php-8.0.md"),
    ("nullsafe", "feature", "8.0", r"(\$[\w\->]+)\s*(?:!==\s*null|!=\s*null)\s*\?\s*\1->|\$\w+\s*\?\s*\$\w+->\w+\(\)\s*:\s*null", "$a !== null ? $a->b() : null  ->  $a?->b()", "php-8.0.md"),
    ("throw-expression", "feature", "8.0", r"if\s*\(\s*(?:!|null\s*===|\$\w+\s*===\s*null)[^)]*\)\s*\{?\s*\n?\s*throw\b", "if (!$x) throw ...  ->  $x ?? throw / ?: throw (only if it reads better)", "php-8.0.md"),
    ("catch-no-var", "feature", "8.0", r"catch\s*\(\s*[\w\\|]+\s+\$(\w+)\s*\)\s*\{\s*(?:\}|//|return|continue|break)", "catch (E $unused)  ->  catch (E)", "php-8.0.md"),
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
    ("string-interp-dollar-brace", "deprecation", "8.2", r"\"[^\"\n]*\$\{\w+", "\"${var}\" interpolation deprecated 8.2  ->  \"{$var}\"", "php-8.2.md"),
    ("utf8-encode", "deprecation", "8.2", r"\butf8_(?:encode|decode)\s*\(", "utf8_encode/utf8_decode deprecated 8.2  ->  mb_convert_encoding()", "php-8.2.md"),
    ("partial-callable", "deprecation", "8.2", r"['\"](?:self|parent|static)::\w+['\"]|\[\s*['\"](?:self|parent|static)['\"]\s*,", "'self::method' style callables deprecated 8.2", "php-8.2.md"),
    ("allow-dynamic-props", "deprecation", "8.2", r"\$this->(\w+)\s*=", None, "php-8.2.md"),  # handled specially
    ("sensitive-parameter", "feature", "8.2", r"function\s+\w*\s*\([^)]*\$(?:password|passwd|secret|token|apiKey|api_key|privateKey|private_key|pin)\b", "secret-looking parameter  ->  #[\\SensitiveParameter]", "php-8.2.md"),
    ("random-ext", "feature", "8.2", r"\b(?:mt_rand|rand|mt_srand|srand)\s*\(", "mt_rand()/rand()  ->  random_int() or Random\\Randomizer (seedable: Randomizer + engine)", "php-8.2.md"),
    # ---- 8.3 ----
    ("json-validate", "feature", "8.3", r"json_decode\s*\([^;]*\)\s*;\s*\n?\s*(?:return\s+)?json_last_error\s*\(\s*\)\s*===?\s*JSON_ERROR_NONE", "json_decode + json_last_error just to validate  ->  json_validate()", "php-8.3.md"),
    ("override-attr", "feature", "8.3", r"@inheritDoc|\{@inheritdoc\}", "overriding method  ->  #[\\Override] (verify parent really defines it)", "php-8.3.md"),
    ("typed-class-const", "feature", "8.3", r"^\s*(?:final\s+)?(?:public|protected|private)\s+const\s+[A-Z_][A-Z0-9_]*\s*=", "untyped class constant  ->  const string FOO = ... (optional, best on interfaces/non-final)", "php-8.3.md"),
    ("dynamic-class-const", "feature", "8.3", r"\bconstant\s*\(\s*(?:self|static|[\w\\]+)::class\s*\.\s*['\"]::['\"]", "constant(Foo::class.'::'.$n)  ->  Foo::{$n}", "php-8.3.md"),
    ("get-class-no-args", "deprecation", "8.3", r"\b(?:get_class|get_parent_class)\s*\(\s*\)", "get_class()/get_parent_class() without args deprecated 8.3  ->  self::class / parent::class", "php-8.3.md"),
    # ---- 8.4 ----
    ("implicit-nullable", "deprecation", "8.4", None, "Type $x = null without ? deprecated 8.4  ->  ?Type $x = null (works on 7.1+)", "php-8.4.md"),  # handled specially
    ("array-find", "feature", "8.4", r"foreach\s*\([^)]*\)\s*\{\s*\n?\s*if\s*\([^)]*\)\s*\{?\s*\n?\s*return\s+(?:\$\w+|true|false)\s*;", "foreach + if + return  ->  array_find / array_any / array_all", "php-8.4.md"),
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
    ("pipe-operator", "feature", "8.5", r"\b\w+\(\s*\w+\(\s*\w+\(\s*\w+\(", "3+ nested single-arg calls  ->  |> pipe (style, suggest only)", "php-8.5.md"),
    ("clone-with", "feature", "8.5", r"\$\w+\s*=\s*clone\s+\$this\s*;\s*\n\s*\$\w+->\w+\s*=", "clone $this + assign (withers)  ->  clone($this, ['prop' => $v])", "php-8.5.md"),
    ("backtick-exec", "deprecation", "8.5", r"(?<![\\\w])`[^`\n]*\$?[^`\n]*`\s*;", "backtick shell exec deprecated 8.5  ->  shell_exec()", "php-8.5.md"),
    ("non-canonical-cast", "deprecation", "8.5", r"\(\s*(?:boolean|integer|double|binary)\s*\)", "(boolean)/(integer)/(double)/(binary) casts deprecated 8.5  ->  (bool)/(int)/(float)/(string)", "php-8.5.md"),
    ("case-semicolon", "deprecation", "8.5", r"^\s*case\s+[^:;\n]+;\s*$|^\s*default\s*;", "case X; with semicolon deprecated 8.5  ->  case X:", "php-8.5.md"),
    ("sleep-wakeup", "deprecation", "8.5", r"function\s+__(?:sleep|wakeup)\s*\(", "__sleep/__wakeup soft-deprecated 8.5  ->  __serialize/__unserialize", "php-8.5.md"),
    ("null-array-offset", "deprecation", "8.5", r"\[\s*null\s*\]", "null as array offset deprecated 8.5", "php-8.5.md"),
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
]

# Not PHP type keywords that can precede "$x = null" legitimately.
NOT_TYPES = {"static", "global", "var", "public", "private", "protected", "readonly", "final",
             "return", "echo", "print", "yield", "else", "and", "or", "xor", "new", "clone",
             "instanceof", "throw", "include", "require", "as", "mixed", "null", "case", "fn", "use"}
IMPLICIT_NULLABLE = re.compile(r"(?<![?|&\w\\])(\\?[A-Za-z_][\w\\]*)\s+&?(?:\.\.\.)?(\$\w+)\s*=\s*null\b", re.I)

CTOR = re.compile(r"function\s+__construct\s*\(([^)]*(?:\([^)]*\)[^)]*)*)\)\s*\{(.*?)\n\s{0,8}\}", re.S)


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
    a, b = s.split(".")
    return (int(a), int(b))


def lineno(text, idx):
    return text.count("\n", 0, idx) + 1


def is_comment_line(line):
    s = line.lstrip()
    return s.startswith(("//", "*", "/*")) or (s.startswith("#") and not s.startswith("#["))


def scan_file(path, text, active):
    hits = []
    lines = text.split("\n")
    for rid, kind, v, rx, msg, ref in active:
        if rx is None or rid == "allow-dynamic-props":
            continue
        flags = re.M if rid in ("typed-class-const", "case-semicolon") else 0
        for m in re.finditer(rx, text, flags):
            ln = lineno(text, m.start())
            line = lines[ln - 1]
            if rid not in ("typed-property", "never-return", "override-attr", "deprecated-attr") and is_comment_line(line):
                continue
            hits.append((rid, ln, line.strip()[:160]))

    ids = {r[0] for r in active}
    if "implicit-nullable" in ids:
        # only inside parameter lists: look at function signatures
        for fm in re.finditer(r"\bfunction\b\s*&?\s*\w*\s*\(", text):
            depth, i = 1, fm.end()
            while i < len(text) and depth:
                depth += {"(": 1, ")": -1}.get(text[i], 0)
                i += 1
            params = text[fm.end():i - 1]
            for pm in IMPLICIT_NULLABLE.finditer(params):
                if pm.group(1).lower().lstrip("\\") in NOT_TYPES:
                    continue
                ln = lineno(text, fm.end() + pm.start())
                hits.append(("implicit-nullable", ln, lines[ln - 1].strip()[:160]))

    if "constructor-promotion" in ids:
        for cm in CTOR.finditer(text):
            params, body = cm.group(1), cm.group(2)
            pnames = set(re.findall(r"\$(\w+)", params))
            assigned = re.findall(r"\$this->(\w+)\s*=\s*\$(\w+)\s*;", body)
            plain = [a for a, b in assigned if a == b and b in pnames]
            if plain and "public function __construct" not in params:
                ln = lineno(text, cm.start())
                hits.append(("constructor-promotion", ln, f"__construct assigns {len(plain)} param(s) straight to props: {', '.join(plain[:6])}"))

    if "readonly-class" in ids:
        props = re.findall(r"(?:public|protected|private)\s+(readonly\s+)?(?:static\s+)?(?:\??[\w\\|]+\s+)?\$\w+\s*[;=,)]", text)
        classes = re.findall(r"^\s*(?:final\s+)?(?:abstract\s+)?(?:readonly\s+)?class\s+\w+", text, re.M)
        if len(classes) == 1 and len(props) >= 2 and all(p for p in props) and "readonly class" not in classes[0] and "static" not in "".join(re.findall(r"(?:public|protected|private)\s+static", text)):
            ln = next(i for i, l in enumerate(lines, 1) if re.match(r"^\s*(?:final\s+)?(?:abstract\s+)?class\s+\w+", l))
            hits.append(("readonly-class", ln, "every property is readonly  ->  readonly class"))

    if "readonly-property" in ids:
        for m in re.finditer(r"@(?:psalm-|phpstan-)?readonly\b|@immutable\b", text):
            ln = lineno(text, m.start())
            hits.append(("readonly-property", ln, lines[ln - 1].strip()[:160]))

    if "enum-candidate" in ids:
        consts = re.findall(r"const\s+([A-Z][A-Z0-9]*)_[A-Z0-9_]+\s*=\s*['\"\d]", text)
        from collections import Counter
        for prefix, n in Counter(consts).items():
            if n >= 3:
                m = re.search(rf"const\s+{prefix}_", text)
                ln = lineno(text, m.start())
                hits.append(("enum-candidate", ln, f"{n} constants share prefix {prefix}_  ->  backed enum (BC break if public API)"))

    if "allow-dynamic-props" in ids:
        declared = set(re.findall(r"(?:public|protected|private|var)\s+(?:readonly\s+)?(?:static\s+)?(?:\??[\w\\|]+\s+)?\$(\w+)", text))
        declared |= set(re.findall(r"function\s+__construct\s*\([^)]*?(?:public|protected|private)\s+(?:readonly\s+)?(?:\??[\w\\|]+\s+)?\$(\w+)", text, re.S))
        for m in re.finditer(r"function\s+__construct\s*\(([^)]*)\)", text, re.S):
            declared |= set(re.findall(r"(?:public|protected|private)\s+(?:readonly\s+)?(?:\??[\w\\|]+\s+)?\$(\w+)", m.group(1)))
        has_magic = "__set" in text or "AllowDynamicProperties" in text or "stdClass" in text
        extends = re.search(r"class\s+\w+\s+extends\s+", text)
        if not has_magic and re.search(r"^\s*(?:final\s+)?(?:abstract\s+)?class\s", text, re.M):
            seen = set()
            for m in re.finditer(r"\$this->(\w+)\s*=(?!=)", text):
                name = m.group(1)
                if name not in declared and name not in seen:
                    seen.add(name)
                    ln = lineno(text, m.start())
                    note = " (class extends a parent: check parent declares it)" if extends else ""
                    hits.append(("allow-dynamic-props", ln, f"$this->{name} assigned but not declared in this file{note}"))
    return hits


EXTRA = [
    ("constructor-promotion", "feature", "8.0", None, "ctor params copied 1:1 into props  ->  constructor property promotion", "php-8.0.md"),
    ("readonly-property", "feature", "8.1", None, "@readonly/@immutable docblock  ->  native readonly property", "php-8.1.md"),
    ("enum-candidate", "feature", "8.1", None, "group of prefixed constants  ->  backed enum", "php-8.1.md"),
    ("readonly-class", "feature", "8.2", None, "all props readonly  ->  readonly class", "php-8.2.md"),
]
RULES.extend(EXTRA)
RULES = [(r[0], r[1], r[2], r[3], r[4] or "property assigned without declaration: dynamic properties deprecated 8.2  ->  declare it (or #[\\AllowDynamicProperties])", r[5]) for r in RULES]


def main(argv):
    paths, opts, i = [], {}, 0
    while i < len(argv):
        a = argv[i]
        if a in ("--min", "--max", "--limit", "--only", "--rules"):
            opts[a[2:]] = argv[i + 1]
            i += 2
            continue
        if a == "--polyfills":
            opts["polyfills"] = argv[i + 1]
            i += 2
            continue
        if a == "--json":
            opts["json"] = True
        elif a == "--suggest-polyfills":
            opts["suggest_polyfills"] = True
        else:
            paths.append(a)
        i += 1
    if "min" not in opts or not paths:
        print(__doc__)
        sys.exit(2)
    floor = ver(opts["min"])
    ceiling = ver(opts.get("max", "8.6"))
    limit = int(opts.get("limit", 15))
    only = opts.get("only")
    rule_filter = set(opts["rules"].split(",")) if opts.get("rules") else None

    installed = {p.strip() for p in opts.get("polyfills", "").split(",") if p.strip()}
    suggest = opts.get("suggest_polyfills", False)
    via = {}  # rule id -> polyfill status for rules lifted above the floor
    active = []
    for r in RULES:
        rid, kind, v = r[0], r[1], ver(r[2])
        if only and kind != only:
            continue
        if rule_filter and rid not in rule_filter:
            continue
        if kind == "feature" and v <= floor:
            active.append(r)
        elif kind == "feature" and rid in POLYFILLABLE and (r[2] in installed or suggest):
            via[rid] = "via polyfill" if r[2] in installed else "needs polyfill"
            active.append(r)
        elif kind == "deprecation" and v <= ceiling:
            active.append(r)

    results = {}
    files = 0
    for p in paths:
        walk = [(os.path.dirname(p), [], [os.path.basename(p)])] if os.path.isfile(p) else os.walk(p)
        for dirpath, dirnames, filenames in walk:
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fn in filenames:
                if not fn.endswith(PHP_EXT):
                    continue
                fp = os.path.join(dirpath, fn)
                try:
                    text = open(fp, encoding="utf-8", errors="ignore").read()
                except OSError:
                    continue
                files += 1
                for rid, ln, snippet in scan_file(fp, text, active):
                    results.setdefault(rid, []).append({"file": fp, "line": ln, "code": snippet})

    meta = {r[0]: {"kind": r[1], "version": r[2], "message": r[4], "reference": r[5]} for r in RULES}
    for rid, status in via.items():
        meta[rid]["polyfill"] = {"package": polyfill_pkg(meta[rid]["version"]), "status": status,
                                 "note": POLYFILLABLE[rid]}
    order = sorted(results, key=lambda rid: (meta[rid]["kind"] != "deprecation", rid in via,
                                             via.get(rid, ""), ver(meta[rid]["version"]), rid))
    if opts.get("json"):
        print(json.dumps({"floor": opts["min"], "ceiling": f"{ceiling[0]}.{ceiling[1]}", "files_scanned": files,
                          "polyfills": sorted(installed),
                          "rules": [{"id": rid, **meta[rid], "count": len(results[rid]), "hits": results[rid][:limit]} for rid in order]}, indent=2))
        return
    print(f"Scanned {files} PHP files. Floor {opts['min']} (features), ceiling {ceiling[0]}.{ceiling[1]} (deprecations).")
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


if __name__ == "__main__":
    main(sys.argv[1:])
