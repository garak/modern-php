"""Tests for skills/modern-php/scripts/scan_candidates.py.

Run from the repo root: python3 -m unittest
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "modern-php", "scripts"))
import scan_candidates as scan  # noqa: E402

ALL = list(scan.RULES)


def hits(code, rule):
    """Lines the rule fires on, with every rule active."""
    return [line for rid, line, _ in scan.scan_file("t.php", code, ALL) if rid == rule]


def php(*lines):
    """A PHP file: the first line given is line 2."""
    return "<?php\n" + "\n".join(lines) + "\n"


# One snippet per rule and the lines it must fire on. Line 1 is the opening tag.
EXAMPLES = {
    # 7.x
    "null-coalescing": (["$a = isset($x['k']) ? $x['k'] : 1;"], [2]),
    "null-coalescing-assign": (["$x = $x ?? 1;"], [2]),
    "arrow-function": (["$f = function ($a) { return $a * 2; };"], [2]),
    "typed-property": (["class A {", "    /** @var string */", "    private $name;", "}"], [3]),
    "array-key-first-last": (["reset($a); $k = key($a);"], [2]),
    "json-throw": (["if (json_last_error() !== JSON_ERROR_NONE) {}"], [2]),
    "list-short": (["list($a, $b) = $pair;"], [2]),
    "array-long": (["$a = array(1, 2);"], [2]),
    "nested-ternary": (["$a = $x ? 1 : $y ? 2 : 3;"], [2]),
    "curly-offset": (["$c = $s{0};"], [2]),
    # 8.0
    "str-contains": (["if (strpos($h, $n) !== false) {}"], [2]),
    "str-starts-with": (["if (strpos($h, $n) === 0) {}"], [2]),
    "str-ends-with": (["if (substr($h, -3) === 'php') {}"], [2]),
    "class-on-object": (["$c = get_class($obj);"], [2]),
    "get-debug-type": (["$t = is_object($v) ? get_class($v) : gettype($v);"], [2]),
    "match-expression": (["switch ($x) { case 1: return 'a'; }"], [2]),
    "nullsafe": (["$c = $a !== null ? $a->b() : null;"], [2]),
    "throw-expression": (["if (!$x) { throw new \\Exception('x'); }"], [2]),
    "catch-no-var": (["try { f(); } catch (\\Exception $e) { }"], [2]),
    "is-resource-handle": (["if (is_resource($curl)) {}"], [2]),
    "required-after-optional": (["function f($a = 1, $b) {}"], [2]),
    # 8.1
    "first-class-callable": (["$r = array_map([$this, 'run'], $a);"], [2]),
    "never-return": (["/** @return never */", "function stop() { exit; }"], [2]),
    "array-is-list": (["$l = array_keys($a) === range(0, count($a) - 1);"], [2]),
    "new-in-initializer": (["function __construct(?Log $log = null) { $this->log = $log ?? new NullLog(); }"], [2]),
    "octal-literal": (["chmod($f, 0755);"], [2]),
    "filter-sanitize-string": (["$v = filter_var($x, FILTER_SANITIZE_STRING);"], [2]),
    "strftime": (["echo strftime('%Y');"], [2]),
    "serializable": (["class A implements Serializable {}"], [2]),
    "null-to-internal": (["$n = strlen($x ?? null);"], [2]),
    "return-type-will-change": (["#[\\ReturnTypeWillChange]", "function count() {}"], [2]),
    # 8.2
    "string-interp-dollar-brace": (['echo "Hi ${name}";'], [2]),
    "utf8-encode": (["$s = utf8_encode($x);"], [2]),
    "partial-callable": (["call_user_func('self::run');"], [2]),
    "allow-dynamic-props": (["class A { function f() { $this->x = 1; } }"], [2]),
    "sensitive-parameter": (["function login(string $user, string $password) {}"], [2]),
    "random-ext": (["$n = mt_rand(1, 6);"], [2]),
    # 8.3
    "json-validate": (["json_decode($s);", "return json_last_error() === JSON_ERROR_NONE;"], [2]),
    "override-attr": (["/** {@inheritdoc} */", "function run() {}"], [2]),
    "typed-class-const": (["class A { const X = 1; }"], [2]),
    "dynamic-class-const": (["$v = constant(Foo::class . '::' . $name);"], [2]),
    "get-class-no-args": (["$c = get_class();"], [2]),
    # 8.4
    "implicit-nullable": (["function f(Foo $x = null) {}"], [2]),
    "array-find": (["foreach ($items as $item) {", "    if ($item->ok()) {", "        return $item;", "    }", "}"], [2]),
    "array-filter-first": (["$first = reset(array_filter($a, $f));"], [2]),
    "new-without-parens": (["$x = (new Foo())->bar();"], [2]),
    "mb-trim": (["$s = preg_replace('/^\\s+|\\s+$/u', '', $s);"], [2]),
    "mb-ucfirst": (["$s = mb_strtoupper(mb_substr($s, 0, 1)) . mb_substr($s, 1);"], [2]),
    "deprecated-attr": (["/** @deprecated use bar() */", "function foo() {}"], [2]),
    "asymmetric-visibility": (["class A { public function getName(): string { return $this->name; } }"], [2]),
    "e-strict": (["error_reporting(E_ALL | E_STRICT);"], [2]),
    "user-error": (["trigger_error('x', E_USER_ERROR);"], [2]),
    # 8.5
    "array-first-last": (["$last = end($items);"], [2]),
    "pipe-operator": (["$s = trim(strtolower(strip_tags($s)));"], [2]),
    "clone-with": (["$new = clone $this;", "$new->x = 1;"], [2]),
    "backtick-exec": (["$o = `ls`;"], [2]),
    "non-canonical-cast": (["$i = (integer) $x;"], [2]),
    "case-semicolon": (["switch ($x) {", "    case 1;", "        break;", "}"], [3]),
    "sleep-wakeup": (["class A { public function __sleep() { return []; } }"], [2]),
    "null-array-offset": (["$v = $a[null];"], [2]),
    # 8.6
    "partial-application": (["$r = array_map(fn($x) => str_pad($x, 5, '0'), $a);"], [2]),
    "clamp": (["$v = min(max($v, 0), 100);"], [2]),
    "readonly-default": (["class A { public readonly int $x; }"], [2]),
    "type-alias-funcs": (["if (is_double($x)) {}"], [2]),
    "spl-object-hash": (["$h = spl_object_hash($o);"], [2]),
    "strcoll": (["$c = strcoll($a, $b);"], [2]),
    "mb-ereg": (["mb_ereg('a', $s);"], [2]),
    "metaphone": (["$m = metaphone($s);"], [2]),
    "define-case-insensitive": (["define('FOO', 1, true);"], [2]),
    "return-in-finally": (["try { f(); } finally { return 1; }"], [2]),
    "debuginfo-nullable": (["class A { public function __debugInfo(): ?array { return null; } }"], [2]),
    "splfileobject-csv": (["$row = $file->fgetcsv();"], [2]),
    "mysqli-stmt-init": (["$stmt = $db->stmt_init();"], [2]),
    "const-namespace": (["class A { const NAMESPACE = 'x'; }"], [2]),
    # found by dedicated routines
    "constructor-promotion": (["class A {", "    private $repo;", "    public function __construct(Repo $repo)", "    {",
                               "        $this->repo = $repo;", "    }", "}"], [4]),
    "readonly-property": (["class A {", "    /** @readonly */", "    public $x;", "}"], [3]),
    "enum-candidate": (["class A {", "    const STATUS_NEW = 'new';", "    const STATUS_PAID = 'paid';",
                        "    const STATUS_SENT = 'sent';", "}"], [3]),
    "readonly-class": (["final class Point", "{", "    public function __construct(public readonly int $x, public readonly int $y) {}", "}"], [2]),
}


class EveryRuleTest(unittest.TestCase):
    def test_every_rule_has_an_example(self):
        self.assertEqual(sorted(EXAMPLES), sorted(r[0] for r in scan.RULES))

    def test_rule_fires_on_its_example(self):
        for rule, (lines, expected) in EXAMPLES.items():
            with self.subTest(rule=rule):
                self.assertEqual(hits(php(*lines), rule), expected)

    def test_rule_ids_are_unique(self):
        ids = [r[0] for r in scan.RULES]
        self.assertEqual(len(ids), len(set(ids)))

    def test_rules_are_well_formed(self):
        for rid, kind, version, regex, message, reference in scan.RULES:
            with self.subTest(rule=rid):
                self.assertIn(kind, ("feature", "deprecation"))
                self.assertRegex(version, r"^\d\.\d$")
                self.assertTrue(message)
                self.assertRegex(reference, r"^php-[\d.]+\.md$")
                if regex is not None:
                    re.compile(regex)

    def test_special_cased_ids_exist(self):
        ids = {r[0] for r in scan.RULES}
        for group in (scan.POLYFILLABLE, scan.REMOVED_IN, scan.NEEDS_STRINGS, scan.DOCBLOCK_ONLY, scan.CODE_AND_DOCBLOCK, scan.MULTILINE):
            self.assertLessEqual(set(group), ids)

    def test_polyfillable_rules_are_features(self):
        kinds = {r[0]: r[1] for r in scan.RULES}
        for rid in scan.POLYFILLABLE:
            self.assertEqual(kinds[rid], "feature", rid)


class LexerTest(unittest.TestCase):
    def view(self, text, *keep):
        return scan.Source(text).view(*keep)

    def test_views_keep_length_and_newlines(self):
        text = "<p>html</p>\n<?php\n// note\n$a = 'str';\n/* block\n */ $b = \"x {$a}\";\n?>\ntail\n"
        src = scan.Source(text)
        for keep in (("code",), ("code", "string"), ("comment",), ("code", "comment")):
            v = src.view(*keep)
            self.assertEqual(len(v), len(text))
            self.assertEqual([i for i, c in enumerate(v) if c == "\n"], [i for i, c in enumerate(text) if c == "\n"])

    def test_code_view_blanks_comments_strings_and_html(self):
        code = self.view("<b>out</b><?php $a = 'in'; // gone\n$b = \"x\"; /* gone */ ?> after", "code")
        self.assertNotIn("out", code)
        self.assertNotIn("in'", code)
        self.assertNotIn("gone", code)
        self.assertNotIn("after", code)
        self.assertIn("$a = '  ';", code)
        self.assertIn('$b = " ";', code)

    def test_string_view_keeps_string_bodies(self):
        self.assertIn("$a = 'in';", self.view("<?php $a = 'in'; // gone", "code", "string"))

    def test_comment_view_keeps_only_comments(self):
        v = self.view("<?php $a = 1; // one\n/** two */ # three\n", "comment")
        self.assertNotIn("$a", v)
        for word in ("one", "two", "three"):
            self.assertIn(word, v)

    def test_attribute_is_code_hash_is_comment(self):
        code = self.view("<?php\n#[Attr]\n# note\nfunction f() {}\n", "code")
        self.assertIn("#[Attr]", code)
        self.assertNotIn("note", code)

    def test_line_comment_ends_at_closing_tag(self):
        # PHP leaves PHP mode at ?> even inside a // comment
        src = scan.Source("<?php // note ?> html `x` <?php $a = `ls`;")
        self.assertEqual(len(src.backticks), 1)
        self.assertNotIn("html", src.code)

    def test_block_comment_keeps_closing_tag(self):
        self.assertEqual(len(scan.Source("<?php /* ?> `no` */ $a = `ls`;").backticks), 1)

    def test_comment_markers_inside_strings(self):
        self.assertEqual(hits(php('$u = "http://example.com/${path}"; $s = \'/* x\'; $t = "${f}";'), "string-interp-dollar-brace"), [2])
        self.assertIn("$t", scan.Source(php("$s = '# x'; $t = 1;")).code)

    def test_escaped_quotes_and_backslashes(self):
        code = scan.Source(php("$a = 'it\\'s'; $b = 'C:\\\\'; $c = \"q \\\" q\"; $d = 1;")).code
        for var in ("$a", "$b", "$c", "$d"):
            self.assertIn(var, code)
        self.assertNotIn("it", code)

    def test_heredoc_and_nowdoc(self):
        text = php("$a = <<<EOT", "  EOTX is text, so is ${x}", "  it's \"quoted\" // and # this", "  EOT;", "$b = <<<'RAW'",
                   "${y} `tick`", "RAW;", "$c = 1;")
        src = scan.Source(text)
        self.assertEqual([src.line(o) for o in src.dollar_brace], [3])
        self.assertEqual(src.backticks, [])
        self.assertNotIn("EOTX", src.code)
        self.assertIn("$c = 1;", src.code)

    def test_heredoc_as_call_argument(self):
        text = php("$a = [<<<EOT", "  x", '  EOT, "tail ${y}"];')
        self.assertEqual(hits(text, "string-interp-dollar-brace"), [4])

    def test_nested_quotes_in_interpolation(self):
        text = php('$a = "x {$u["name"]} ${v}";', '$b = "x {$o->m("}")} y";', "$c = array(1);")
        self.assertEqual(hits(text, "string-interp-dollar-brace"), [2])
        self.assertEqual(hits(text, "array-long"), [4])

    def test_short_tags(self):
        self.assertIn("$title", scan.Source("<p><?= $title ?></p>").code)
        self.assertIn("$a", scan.Source("<? $a = 1; ?>").code)
        self.assertNotIn("version", scan.Source('<?xml version="1.0"?>').code)

    def test_unterminated_constructs_do_not_crash(self):
        for text in ("", "plain text", "<?php", "<?php $a = 'open", '<?php $a = "open ${b', "<?php /* open", "<?php $a = <<<EOT\nopen ${b}\n",
                     "<?php `open", '<?php "{$a["', "<?php class A {", "<?php function f(", "<?php $a = <<<", "\ufeff<?php $a = 1;"):
            with self.subTest(text=text):
                src = scan.Source(text)
                self.assertEqual(len(src.code), len(text))
                scan.scan_file("t.php", text, ALL)

    def test_crlf_line_numbers(self):
        text = "<?php\r\n\r\n$a = array(1);\r\n$b = \"${c}\";\r\n"
        self.assertEqual(hits(text, "array-long"), [3])
        self.assertEqual(hits(text, "string-interp-dollar-brace"), [4])

    def test_snippet_is_the_source_line(self):
        out = scan.scan_file("t.php", php("    $a = array('k' => 1); // why"), ALL)
        self.assertIn(("array-long", 2, "$a = array('k' => 1); // why"), out)


class MaskingTest(unittest.TestCase):
    """Commented-out code, string contents and inline HTML used to produce hits."""

    def test_commented_out_code(self):
        text = php("// old: function legacy(Foo $x = null) and array(1, 2)", "/* $s = utf8_encode($x); */", "# $c = get_class();",
                   "/**", " * $a = array();", " */")
        self.assertEqual(scan.scan_file("t.php", text, ALL), [])

    def test_string_contents(self):
        text = php("$a = 'call array(1) or \"${x}\" later';", "$b = \"use utf8_encode() and strftime()\";", "$sql = 'SELECT (integer) FROM t';")
        self.assertEqual(scan.scan_file("t.php", text, ALL), [])

    def test_sql_backticks_are_not_shell_exec(self):
        self.assertEqual(hits(php("$this->addSql('DROP TABLE `users`;');", '$q = "SELECT `id` FROM `t`";'), "backtick-exec"), [])

    def test_javascript_in_templates(self):
        text = "<p><?= $title ?></p>\n<script>const s = `${b}`; const t = c ? 1 : d ? 2 : 3; x = array(1);</script>\n"
        self.assertEqual(scan.scan_file("page.phtml", text, ALL), [])

    def test_php_inside_templates_is_still_scanned(self):
        text = "<ul>\n<?php foreach (array(1, 2) as $i): ?>\n  <li class=\"x\"><?= $i ?></li>\n<?php endforeach; ?>\n</ul>\n"
        self.assertEqual(hits(text, "array-long"), [2])

    def test_docblock_rules_read_comments_only(self):
        text = php("$a = '@deprecated @inheritdoc @return never @readonly';", "/** @deprecated */", "function f() {}")
        self.assertEqual(hits(text, "deprecated-attr"), [3])
        for rule in ("override-attr", "never-return", "readonly-property"):
            self.assertEqual(hits(text, rule), [])

    def test_rules_that_need_string_contents_still_see_them(self):
        self.assertEqual(hits(php("$a = isset($x['a']) ? $x['b'] : 1;"), "null-coalescing"), [])
        self.assertEqual(hits(php("$a = isset($x['a']) ? $x['a'] : 1;"), "null-coalescing"), [2])
        self.assertEqual(hits(php("$f = [$this, 'run'];"), "first-class-callable"), [2])


class ImplicitNullableTest(unittest.TestCase):
    """Expected lines are what php -l reports on 8.4 and 8.6."""

    def test_deprecated_forms(self):
        for param in ("Foo $x = null", "Foo|Bar $x = null", "Foo&Bar $x = null", "(Foo&Bar)|Baz $x = null", "array &$x = null",
                      "int $x = NULL", "\\Foo\\Bar $x = null", "#[\\SensitiveParameter] string $x = null", "callable $x = null",
                      "Foo | Bar $x = null", "int $a = 1, Foo $x = null"):
            with self.subTest(param=param):
                self.assertEqual(hits(php("function f(%s) {}" % param), "implicit-nullable"), [2])

    def test_already_nullable_forms(self):
        for param in ("?Foo $x = null", "Foo|null $x = null", "null|Foo $x = null", "(Foo&Bar)|null $x = null", "mixed $x = null",
                      "$x = null", "Foo $x = self::NONE", "? Foo $x = null", "Foo $x", "int ...$rest", "array $x = [null]"):
            with self.subTest(param=param):
                self.assertEqual(hits(php("function f(%s) {}" % param), "implicit-nullable"), [])

    def test_closures_arrow_functions_and_methods(self):
        text = php("$a = fn(Foo $x = null) => $x;", "$b = function (Foo $x = null) use ($a) {};", "$c = static fn &(Foo $x = null) => $x;",
                   "interface I { function f(self $x = null); }", "abstract class K { abstract protected function g(K $x = null, int ...$rest); }",
                   "function &h(Foo $x = null) { return $x; }")
        self.assertEqual(hits(text, "implicit-nullable"), [2, 3, 4, 5, 6, 7])

    def test_each_parameter_is_reported_on_its_own_line(self):
        text = php("function f(", "    Foo $first,", "    Bar $second = null,", "    #[\\SensitiveParameter] Baz $third = null", ") {}",
                   "function g(int $x = null, string $y = null) {}")
        self.assertEqual(hits(text, "implicit-nullable"), [4, 5, 7, 7])

    def test_promoted_parameters(self):
        text = php("class P { function __construct(private ?Foo $a = null, public readonly Foo|Bar|null $b = null, Foo $c = null) {} }")
        self.assertEqual(hits(text, "implicit-nullable"), [2])

    def test_calls_are_not_declarations(self):
        text = php("$r = $q->fn(Foo::BAR, $x = null);", "$s = Q::function($y = null);", "$t = $fn(null);")
        self.assertEqual(hits(text, "implicit-nullable"), [])

    def test_default_with_nested_arrays_does_not_hide_later_parameters(self):
        text = php("function f(string $sep = ',', Foo $x = null, array $o = ['a' => null, 'b' => [1, 2]], Bar $y = null) {}")
        self.assertEqual(hits(text, "implicit-nullable"), [2, 2])


class DollarBraceTest(unittest.TestCase):
    """Expected lines are what php -l reports on 8.6."""

    def test_deprecated_forms(self):
        for code in ('"a ${v} b"', '"a ${$v} b"', '"a $${v} b"', '"a ${v[0]} b"', '"a \\\\${v}"', "`echo ${v}`", '"{$a}${b}"'):
            with self.subTest(code=code):
                self.assertEqual(hits(php("$s = %s;" % code), "string-interp-dollar-brace"), [2])

    def test_valid_forms(self):
        for code in ('"a {$v} b"', '"a {${$v}} b"', '"a \\${v} b"', "'a ${v} b'", '"{ $v } and {foo} and \\{$v}"', '"/^\\d{2}$/"', '"$a[0] $a->b"'):
            with self.subTest(code=code):
                self.assertEqual(hits(php("$s = %s;" % code), "string-interp-dollar-brace"), [])

    def test_heredoc(self):
        text = php("$a = <<<EOT", "  one ${v}", "  two {$v}", "  EOT;", '$b = <<<"EOT"', "three ${v}", "EOT;", "$c = <<<'EOT'", "four ${v}", "EOT;")
        self.assertEqual(hits(text, "string-interp-dollar-brace"), [3, 7])

    def test_multi_line_string_reports_the_line_of_the_interpolation(self):
        self.assertEqual(hits(php('$a = "first line', '    second ${v} line";'), "string-interp-dollar-brace"), [3])

    def test_one_hit_per_line(self):
        self.assertEqual(hits(php('$a = "${a} ${b}"; $b = "${c}";'), "string-interp-dollar-brace"), [2])


class BacktickTest(unittest.TestCase):
    def test_shell_exec_anywhere_in_an_expression(self):
        text = php("$a = `ls -la`;", "$b = trim(`whoami`);", "$c = `echo \\`nested\\``;", "$d = `multi", "line`;", "if (`test -f x`) {}")
        self.assertEqual(hits(text, "backtick-exec"), [2, 3, 4, 5, 7])

    def test_backticks_in_strings_comments_and_heredocs(self):
        text = php('$a = "`no`";', "$b = '`no`';", "// `no`", "/* `no` */ # `no`", "$c = <<<EOT", "`no`", "EOT;")
        self.assertEqual(hits(text, "backtick-exec"), [])


class DynamicPropertyTest(unittest.TestCase):
    """Expected hits are the writes PHP 8.4 reports as "Creation of dynamic property"."""

    def props(self, code):
        out = scan.scan_file("t.php", code, ALL)
        return [(line, snippet.split(" ")[0]) for rid, line, snippet in out if rid == "allow-dynamic-props"]

    def notes(self, code):
        return [snippet for rid, _, snippet in scan.scan_file("t.php", code, ALL) if rid == "allow-dynamic-props"]

    def test_write_forms(self):
        for write in ("$this->x = 1;", "$this->x ??= 1;", "$this->x[] = 1;", "$this->x['k'] = 1;", "$this->x['a']['b'] = 1;",
                      "$this->x[$a[0]] = 1;", "$this->x .= 'a';", "$this->x += 1;", "$this->x **= 2;", "$this->x <<= 1;", "$this->x |= 1;",
                      "$this->x++;", "++$this->x;", "--$this->x;", "$this -> x = 1;", "$this->y = $this->x = 0; $this->y = 1;"):
            with self.subTest(write=write):
                code = php("class A { private $y; function f() { %s } }" % write)
                self.assertEqual(self.props(code), [(2, "$this->x")])

    def test_reads_are_not_writes(self):
        for read in ("if ($this->x == 1) {}", "if ($this->x === 1) {}", "$a = [$this->x => 1];", "$a = $this->x <= 1;", "$a = $this->x != 2;",
                     "$a = $this->x >= 2;", "$this->x->y = 1;", "$this->x->run();", "isset($this->x);", "unset($this->x);", "$a = $this->x;",
                     "$a = $this->x[0] == 1;"):
            with self.subTest(read=read):
                self.assertEqual(self.props(php("class A { function f() { %s } }" % read)), [])

    def test_first_write_only(self):
        code = php("class A {", "    function f() { $this->x = 1; }", "    function g() { $this->x = 2; $this->y = 3; }", "}")
        self.assertEqual(self.props(code), [(3, "$this->x"), (4, "$this->y")])

    def test_declared_properties(self):
        code = php("class A {", "    private $a, $b;", "    public private(set) string $name = '';", "    private \\Countable&\\Traversable $both;",
                   "    protected static $s;", "    var $legacy;", "    public ?int $typed = null, $second = 2;",
                   "    private array $arr = ['k' => [1, 2], 'j' => 'x'], $afterArray;",
                   "    public string $hooked { get => 'x'; set { $this->backing = $value; } }",
                   "    function w() { $this->a = 1; $this->b = 2; $this->name = 'x'; $this->both = 1; $this->legacy = 1; $this->typed = 1; }",
                   "    function v() { $this->second = 3; $this->arr = []; $this->afterArray = []; $this->hooked = 'y'; }", "}")
        self.assertEqual(self.props(code), [(10, "$this->backing")])

    def test_static_property_is_not_an_instance_property(self):
        code = php("class A {", "    protected static $s;", "    public static $count = 0, $other;", "    private $mine;",
                   "    function f() { self::$count = 1; static::$count++; $this->mine = 1; }", "    function g() { $this->s = 1; $this->count++; }", "}")
        self.assertEqual(self.props(code), [(7, "$this->s"), (7, "$this->count")])

    def test_promoted_constructor_parameters(self):
        code = php("class A {", "    function __construct(private int $p = 0, protected readonly int $q = 0, int $plain = 0) {}",
                   "    function w() { $this->p = 1; $this->q = 2; $this->plain = 3; }", "}")
        self.assertEqual(self.props(code), [(4, "$this->plain")])

    def test_a_file_that_mentions_stdclass_is_still_checked(self):
        code = php("class A { function f() { $this->x = new \\stdClass(); } function g(): \\stdClass { return new \\stdClass(); } }")
        self.assertEqual(self.props(code), [(2, "$this->x")])

    def test_classes_that_allow_dynamic_properties(self):
        for cls in ("class A { function __set($n, $v) {} %s }", "class A extends \\stdClass { %s }", "#[\\AllowDynamicProperties] class A { %s }",
                    "#[\\AllowDynamicProperties]\nfinal class A { %s }", "#[AllowDynamicProperties] class B {} class A extends B { %s }",
                    "class B { function __set($n, $v) {} } class A extends B { %s }", "class B extends \\stdClass {} class A extends B { %s }",
                    "trait T { function __set($n, $v) {} } class A { use T; %s }"):
            with self.subTest(cls=cls):
                self.assertEqual(self.props(php(cls % "function f() { $this->x = 1; }")), [])

    def test_magic_get_alone_does_not_allow_them(self):
        self.assertEqual(self.props(php("class A { function __get($n) { return 1; } function f() { $this->x = 1; } }")), [(2, "$this->x")])

    def test_attribute_applies_to_its_own_class_only(self):
        code = php("#[\\AllowDynamicProperties] class A { function f() { $this->x = 1; } }", "class B { function f() { $this->y = 1; } }")
        self.assertEqual(self.props(code), [(3, "$this->y")])

    def test_parent_and_trait_in_the_same_file(self):
        code = php("trait T { protected $fromTrait; private $traitPrivate; }", "class Base { protected $inherited; private $own; }",
                   "class Child extends Base { use T; function f() { $this->inherited = 1; $this->fromTrait = 2; $this->traitPrivate = 3; } }",
                   "class GrandChild extends Child { function g() { $this->inherited = 1; $this->fromTrait = 2; $this->mine = 3; } }")
        self.assertEqual(self.props(code), [(5, "$this->mine")])
        self.assertEqual(self.notes(code), ["$this->mine assigned but not declared in this file"])

    def test_private_property_of_a_parent_is_out_of_reach(self):
        code = php("class Base { private $secret; function __construct(protected int $shared = 0, private int $hidden = 0) {} }",
                   "class Child extends Base { function f() { $this->secret = 1; $this->shared = 2; $this->hidden = 3; } }")
        self.assertEqual(self.props(code), [(3, "$this->secret"), (3, "$this->hidden")])

    def test_notes_for_parents_and_traits_defined_elsewhere(self):
        for cls, note in (("class A extends Base { %s }", " (class extends a parent: check parent declares it)"),
                          ("class A { use LoggerAwareTrait; %s }", " (class uses a trait: check the trait declares it)"),
                          ("class A extends Base { use T; %s }", " (class extends a parent and uses a trait: check they declare it)"),
                          ("class A { %s }", "")):
            with self.subTest(cls=cls):
                code = php(cls % "function f() { $this->x = 1; }")
                self.assertEqual(self.notes(code), ["$this->x assigned but not declared in this file" + note])

    def test_trait_writing_a_property_it_does_not_declare(self):
        code = php("trait T { protected $mine; function f() { $this->mine = 1; $this->theirs = 2; } }")
        self.assertEqual(self.notes(code), ["$this->theirs assigned but not declared in this file (trait: check the classes using it declare it)"])

    def test_anonymous_class_has_its_own_properties(self):
        code = php("class Outer {", "    private $declared;", "    function make() {", "        return new class(1, [2]) extends Base {",
                   "            private $inner;", "            function w() { $this->inner = 1; $this->anon = 2; $this->declared = 3; }",
                   "        };", "    }", "    function w() { $this->declared = 1; $this->inner = 2; }", "}")
        self.assertEqual(self.props(code), [(7, "$this->anon"), (7, "$this->declared"), (10, "$this->inner")])

    def test_closures_write_to_the_enclosing_class(self):
        code = php("class A {", "    function f() { $g = function () { $this->fromClosure = 1; }; $h = fn() => $this->fromArrow = 1; }", "}")
        self.assertEqual(self.props(code), [(3, "$this->fromClosure"), (3, "$this->fromArrow")])

    def test_interfaces_and_enums_are_skipped(self):
        self.assertEqual(self.props(php("enum E { case A; function f() { $this->x = 1; } }", "interface I { const X = 1; }")), [])

    def test_code_outside_classes_is_skipped(self):
        self.assertEqual(self.props(php("function f() { $this->x = 1; }", "$g = function () { $this->y = 1; };")), [])

    def test_class_keyword_lookalikes(self):
        code = php("class A {", "    private $name;", "    function f() { $c = Foo::class; $d = $this->class; $this->name = $c; }", "}")
        self.assertEqual(self.props(code), [])
        self.assertEqual(scan.scan_file("page.phtml", '<div class="x"><?php $this->title = 1; ?></div>', ALL), [])


class ReviewedRulesTest(unittest.TestCase):
    def test_array_find_with_nested_parentheses(self):
        text = php("foreach ($orders as $order) {", "    if (strpos($order->getId(), $ref) !== false) {", "        return $order;", "    }", "}")
        self.assertEqual(hits(text, "array-find"), [2])

    def test_array_find_shapes(self):
        self.assertEqual(hits(php("foreach ($a as $v) { if ($v > 1) return true; }"), "array-find"), [2])
        self.assertEqual(hits(php("foreach ($a as $k => $v) {", "    if (!$this->ok($v, $k)) {", "        return false;", "    }", "}"), "array-find"), [2])
        self.assertEqual(hits(php("foreach ($a as $v) { $sum += $v; if ($v) { return $v; } }"), "array-find"), [])

    def test_typed_class_const_without_visibility(self):
        text = php("interface HasLimits { const MAX = 10; }", "class A { const X = 1; public const Y = 2; final protected const Z = 3; }",
                   "trait T { const A = 1; }", "enum E { const B = 1; case C; }")
        self.assertEqual(hits(text, "typed-class-const"), [2, 3, 3, 3, 4, 5])

    def test_typed_class_const_leaves_typed_and_global_constants(self):
        text = php("const GLOBAL_LIMIT = 10;", "class A { const string X = 'a'; public const int Y = 2; function f() { $const = 1; } }")
        self.assertEqual(hits(text, "typed-class-const"), [])

    def test_pipe_operator_needs_three_nested_calls(self):
        self.assertEqual(hits(php("$s = trim(strtolower(strip_tags($s)));"), "pipe-operator"), [2])
        self.assertEqual(hits(php("$s = trim(strtolower($s));"), "pipe-operator"), [])

    def test_pipe_operator_skips_language_constructs(self):
        text = php("if (isset($a[trim(strtolower($s))])) {}", "return array(trim(strtolower($s)));", "$o = new Foo(trim(strtolower($s)));",
                   "while (count(array_filter(array_map($f, $a)))) {}")
        self.assertEqual(hits(text, "pipe-operator"), [5])

    def test_override_attr_any_spelling(self):
        for doc in ("/** @inheritdoc */", "/** @inheritDoc */", "/** {@inheritdoc} */", "/** {@inheritDoc} */"):
            with self.subTest(doc=doc):
                self.assertEqual(hits(php(doc, "function f() {}"), "override-attr"), [2])

    def test_str_contains_leaves_case_insensitive_search(self):
        self.assertEqual(hits(php("$a = stripos($h, 'x') !== false;"), "str-contains"), [])
        self.assertEqual(hits(php("$a = mb_strpos($h, 'x') === false;", "$b = false !== strpos($h, 'x');"), "str-contains"), [2, 3])

    def test_str_contains_and_starts_with_bind_to_their_own_call(self):
        text = php("if (strpos($a, $b) !== false && count($x) === 0) {}", "if (strpos($order->getId(), $ref) === 0) {}",
                   "if (count($x) === 0 && strpos($a, $b) === false) {}")
        self.assertEqual(hits(text, "str-contains"), [2, 4])
        self.assertEqual(hits(text, "str-starts-with"), [3])

    def test_str_ends_with_needs_a_comparison(self):
        self.assertEqual(hits(php("$last4 = substr($card, -4);"), "str-ends-with"), [])
        text = php("if (substr($f, -4) === '.php') {}", "if ('.php' == substr($f, -4)) {}", "if (substr($f, -strlen($s)) !== $s) {}",
                   "if (substr($f, -$len) === $s) {}")
        self.assertEqual(hits(text, "str-ends-with"), [2, 3, 4, 5])

    def test_null_array_offset_needs_an_offset(self):
        self.assertEqual(hits(php("$a = [null];", "return [null];", "f([null], [ null ]);"), "null-array-offset"), [])
        self.assertEqual(hits(php("$v = $a[null];", "$b[null] = 1;", "$c = $a['k'][null];", "array_key_exists(null, $a);"), "null-array-offset"), [2, 3, 4, 5])

    def test_nested_ternary_false_positives(self):
        for code in ("$b = ['a' => $x ? 1 : 2, 'b' => $y ? 3 : 4];", "$c = ($x ? 1 : $y) ? 2 : 3;", "$d = $x ? 1 : ($y ? 2 : 3);", "$e = $x ?: $y ?: $z;",
                     "$f = $x ? $y ? 1 : 2 : 3;", "$g = $x ?? $y ? 1 : 2;", "$h = $x ? Foo::A : Foo::B;", "$m = $x ? 1 : 2; $n = $y ? 3 : 4;",
                     "function f(?int $a, ?string $b): ?array { return $a ? [$a] : null; }", "$q = foo($x ? 1 : 2, $y ? 3 : 4);",
                     "$j = 's' . ($x ? 'a' : 'b') . ($y ? 'c' : 'd');", "$o = $x ? 'a ? b : c' : \"d ? e : f\";"):
            with self.subTest(code=code):
                self.assertEqual(hits(php(code), "nested-ternary"), [])
        self.assertEqual(hits("<p><?= $a ? 'x' : 'y' ?></p><p><?= $b ? 1 : 2 ?></p>", "nested-ternary"), [])

    def test_nested_ternary_real_ones(self):
        # the lines php 7.4 -l reports as deprecated
        text = php("$a = $x ? 1 : $y ? 2 : 3;", "$i = $x ? Foo::A : $y ? Foo::B : Foo::C;", "$k = $x ? foo(1, 2) : $y ? bar([1, 2]) : baz();",
                   "$p = $x", "    ? 'multi'", "    : $y", "        ? 'line'", "        : 'nested';", "$s = $x ?: $y ? 1 : 2;", "$t = $x ? 1 : $y ?: 2;")
        self.assertEqual(hits(text, "nested-ternary"), [2, 3, 4, 5, 10, 11])

    def test_curly_offset_forms(self):
        # the lines php 7.4 -l reports as deprecated
        text = php("$a = $s{0};", "$b = $s{$i};", '$c = "{$s}";', "$d = $arr{'key'};", '$f = "$s{0}";', "if ($x) { $y = 1; }", "$g = $obj->prop{0};", "$h = $s[0]{1};")
        self.assertEqual(hits(text, "curly-offset"), [2, 3, 5, 8, 9])

    def test_case_semicolon(self):
        # the lines php 8.6 -l reports as deprecated
        text = php("switch ($x) {", "    case 1;", "        break;", "    case 'a;b';", "        break;", "    case FOO: break;", "    case Foo::BAR;",
                   "        break;", "    case 2; break;", "    case 3: foo(); break;", "    default;", "}")
        self.assertEqual(hits(text, "case-semicolon"), [3, 5, 8, 10, 12])

    def test_enum_cases_are_not_switch_cases(self):
        text = php("enum Suit: string", "{", "    case Hearts = 'H';", "    case Spades = 'S';", "    public function f() {", "        switch ($this) {",
                   "            case self::Hearts;", "                return 1;", "            default:", "                return 2;", "        }", "    }", "}",
                   "enum Status { case Active; case Archived; }")
        self.assertEqual(hits(text, "case-semicolon"), [8])

    def test_non_canonical_casts(self):
        text = php("$a = (integer) $x;", "$b = (boolean) $x;", "$c = (double) $x;", "$d = (binary) $x;", "$e = (int) $x; $f = (bool) $x; $g = (float) $x;",
                   "$i = ( integer ) $x;", "$j = (INTEGER) $x;")
        self.assertEqual(hits(text, "non-canonical-cast"), [2, 3, 4, 5, 7, 8])

    def test_sensitive_parameter(self):
        self.assertEqual(hits(php("function auth(#[\\SensitiveParameter] string $password): void {}"), "sensitive-parameter"), [])
        self.assertEqual(hits(php("function auth(", "    string $user,", "    string $password,", "    string $token", ") {}"), "sensitive-parameter"), [4, 5])
        self.assertEqual(hits(php("$f = fn(string $secret) => hash('sha256', $secret);", "function g($passwordHash, $tokenId) {}"), "sensitive-parameter"), [2])

    def test_catch_block_with_only_a_comment(self):
        self.assertEqual(hits(php("try { f(); } catch (\\Exception $e) {", "    // ignore", "}"), "catch-no-var"), [2])
        self.assertEqual(hits(php("try { f(); } catch (\\Exception $e) { log($e); }"), "catch-no-var"), [])


class SelectRulesTest(unittest.TestCase):
    def ids(self, floor, ceiling, **kw):
        active, via = scan.select_rules(floor, ceiling, **kw)
        return {r[0] for r in active}, via

    def test_features_need_the_floor(self):
        ids, _ = self.ids((7, 4), (8, 6))
        self.assertIn("arrow-function", ids)
        self.assertNotIn("str-contains", ids)
        self.assertNotIn("match-expression", ids)
        ids, _ = self.ids((8, 0), (8, 6))
        self.assertIn("str-contains", ids)
        self.assertIn("match-expression", ids)

    def test_deprecations_need_the_ceiling(self):
        ids, _ = self.ids((8, 1), (8, 3))
        self.assertIn("utf8-encode", ids)
        self.assertNotIn("implicit-nullable", ids)
        ids, _ = self.ids((8, 1), (8, 4))
        self.assertIn("implicit-nullable", ids)

    def test_removed_constructs_only_below_the_release_that_removed_them(self):
        for floor, expected in (((7, 0), True), ((7, 4), True), ((8, 0), False), ((8, 4), False)):
            ids, _ = self.ids(floor, (8, 6))
            self.assertEqual("nested-ternary" in ids, expected, floor)
            self.assertEqual("curly-offset" in ids, expected, floor)

    def test_installed_polyfill_lifts_api_rules(self):
        ids, via = self.ids((7, 4), (8, 6), installed={"8.0"})
        self.assertIn("str-contains", ids)
        self.assertEqual(via["str-contains"], "via polyfill")
        self.assertNotIn("match-expression", ids)  # syntax is never polyfilled
        self.assertNotIn("array-find", ids)  # 8.4 polyfill not installed

    def test_suggest_polyfills(self):
        ids, via = self.ids((8, 2), (8, 6), installed={"8.3"}, suggest=True)
        self.assertEqual(via["json-validate"], "via polyfill")
        self.assertEqual(via["array-find"], "needs polyfill")
        self.assertNotIn("str-contains", via)  # at or below the floor: no polyfill involved
        self.assertNotIn("new-without-parens", ids)

    def test_only_and_rule_filter(self):
        ids, _ = self.ids((8, 2), (8, 6), only="deprecation")
        self.assertIn("utf8-encode", ids)
        self.assertNotIn("str-contains", ids)
        ids, _ = self.ids((8, 2), (8, 6), rule_filter={"str-contains", "implicit-nullable", "array-find"})
        self.assertEqual(ids, {"str-contains", "implicit-nullable"})


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.write("src/A.php", php("$a = array(1);", "$b = array(2);", "$c = array(3);", "$s = utf8_encode($x);", "if (strpos($h, $n) !== false) {}"))
        self.write("src/notes.txt", "$a = array(1);")
        self.write("templates/page.phtml", "<p><?= utf8_decode($t) ?></p>\n")
        self.write("vendor/lib/B.php", php("$a = array(1);"))
        self.write("src/cache/C.php", php("$a = array(1);"))
        self.write(".hidden/D.php", php("$a = array(1);"))

    def write(self, path, content):
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = scan.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def scan_json(self, *argv):
        code, out, _ = self.run_cli(*argv, "--json")
        self.assertEqual(code, 0)
        return json.loads(out)

    def test_text_report(self):
        code, out, err = self.run_cli(self.root, "--min", "8.2")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Scanned 2 PHP files. Floor 8.2 (features), ceiling 8.6 (deprecations).", out)
        self.assertIn("[deprecation 8.2] utf8-encode: 2 hit(s)  (php-8.2.md)", out)
        self.assertIn("[feature 5.4] array-long: 3 hit(s)  (php-7.md)", out)
        self.assertIn("%s:5  $s = utf8_encode($x);" % os.path.join(self.root, "src", "A.php"), out)
        self.assertLess(out.index("utf8-encode"), out.index("array-long"))  # deprecations first

    def test_skipped_dirs_are_reported(self):
        code, out, _ = self.run_cli(self.root, "--min", "8.2")
        self.assertEqual(code, 0)
        cache = os.path.join(self.root, "src", "cache")
        self.assertIn("Skipped dirs (pass one as PATH to scan it): %s." % cache, out)
        self.assertNotIn("vendor", out)
        self.assertNotIn(".hidden", out)
        data = self.scan_json(self.root, "--min", "8.2")
        self.assertEqual(data["skipped_dirs"], [cache])

    def test_a_skipped_dir_given_as_path_is_scanned(self):
        data = self.scan_json(os.path.join(self.root, "src", "cache"), "--min", "8.2")
        self.assertEqual(data["files_scanned"], 1)
        self.assertEqual([r["id"] for r in data["rules"]], ["array-long"])

    def test_single_file_path(self):
        data = self.scan_json(os.path.join(self.root, "templates", "page.phtml"), "--min", "8.2")
        self.assertEqual((data["files_scanned"], [r["id"] for r in data["rules"]]), (1, ["utf8-encode"]))

    def test_json_report(self):
        data = self.scan_json(self.root, "--min", "8.2", "--max", "8.4", "--limit", "2")
        self.assertEqual(sorted(data), ["ceiling", "files_scanned", "floor", "polyfills", "rules", "skipped_dirs"])
        self.assertEqual((data["floor"], data["ceiling"], data["files_scanned"], data["polyfills"]), ("8.2", "8.4", 2, []))
        rule = {r["id"]: r for r in data["rules"]}["array-long"]
        self.assertEqual((rule["kind"], rule["version"], rule["reference"], rule["count"]), ("feature", "5.4", "php-7.md", 3))
        self.assertEqual([h["line"] for h in rule["hits"]], [2, 3])  # --limit caps the list, not the count
        self.assertEqual(rule["hits"][0], {"file": os.path.join(self.root, "src", "A.php"), "line": 2, "code": "$a = array(1);"})

    def test_ceiling_and_only(self):
        ids = [r["id"] for r in self.scan_json(self.root, "--min", "8.2", "--max", "8.1")["rules"]]
        self.assertNotIn("utf8-encode", ids)
        ids = [r["id"] for r in self.scan_json(self.root, "--min", "8.2", "--only", "deprecation")["rules"]]
        self.assertEqual(ids, ["utf8-encode"])
        ids = [r["id"] for r in self.scan_json(self.root, "--min", "8.2", "--rules", "str-contains,array-long")["rules"]]
        self.assertEqual(ids, ["array-long", "str-contains"])

    def test_polyfill_tags(self):
        self.write("src/E.php", php("$ok = json_decode($s);", "return json_last_error() === JSON_ERROR_NONE;", "$l = end($items);"))
        data = self.scan_json(self.root, "--min", "8.2", "--polyfills", "8.3", "--suggest-polyfills")
        rules = {r["id"]: r for r in data["rules"]}
        self.assertEqual(data["polyfills"], ["8.3"])
        self.assertEqual(rules["json-validate"]["polyfill"], {"package": "symfony/polyfill-php83", "status": "via polyfill", "note": ""})
        self.assertEqual(rules["array-first-last"]["polyfill"]["status"], "needs polyfill")
        self.assertNotIn("polyfill", rules["str-contains"])
        code, out, _ = self.run_cli(self.root, "--min", "8.2", "--polyfills", "8.3", "--suggest-polyfills")
        self.assertEqual(code, 0)
        self.assertIn("Polyfills installed: 8.3; showing polyfillable rules that need one.", out)
        self.assertIn("[feature 8.3] [via polyfill: symfony/polyfill-php83] json-validate: 1 hit(s)", out)
        self.assertIn("[feature 8.5] [needs polyfill: symfony/polyfill-php85] array-first-last: 1 hit(s)", out)

    def test_no_candidates(self):
        self.write("clean/F.php", php("$a = [1];"))
        code, out, _ = self.run_cli(os.path.join(self.root, "clean"), "--min", "8.2")
        self.assertEqual(code, 0)
        self.assertIn("No candidates found.", out)

    def test_usage_errors(self):
        for argv, message in (([], "PATH and --min are required"), ([self.root], "PATH and --min are required"),
                              (["--min", "8.2"], "PATH and --min are required"), ([self.root, "--min"], "--min needs a value"),
                              ([self.root, "--min", "eight"], "not a PHP version: 'eight'"), ([self.root, "--min", "8.2", "--max", "9"], "not a PHP version: '9'"),
                              ([self.root, "--min", "8.2", "--limit", "many"], "--limit takes a number"), ([self.root, "--min", "8.2", "--limit", "-1"], "--limit takes a number"),
                              ([self.root, "--min", "8.2", "--fast"], "unknown option --fast"),
                              ([self.root, "--min", "8.2", "--only", "bugs"], "--only takes feature or deprecation"),
                              ([self.root, "--min", "8.2", "--rules", "str-contains,nope"], "unknown rule id: nope"),
                              ([self.root, "--min", "8.2", "--polyfills", "84"], "not a PHP version: '84'"),
                              ([os.path.join(self.root, "missing"), "--min", "8.2"], "no such path")):
            with self.subTest(argv=argv[1:] or argv):
                code, out, err = self.run_cli(*argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("error: ", err)
                self.assertIn(message, err)

    def test_help(self):
        code, out, err = self.run_cli("--help")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Usage:", out)

    def test_patch_version_arguments(self):
        data = self.scan_json(self.root, "--min", "8.2.12", "--max", "8.4.1")
        self.assertEqual((data["floor"], data["ceiling"]), ("8.2", "8.4"))


if __name__ == "__main__":
    unittest.main()
