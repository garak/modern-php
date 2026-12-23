"""Scanner hits checked against what PHP itself reports.

Every expected line number below comes from real PHP, not from the scanner:
  LINT_86  php -l on 8.6 with error_reporting=-1 (compile-time deprecations)
  LINT_74  php -l on 7.4 (constructs that no longer compile on 8.0)
  RUN_84   a run on 8.4 that calls every method ("Creation of dynamic property")
A rule that a group checks and a case does not list must stay silent there.
To re-check a case, lint or run its snippet with that PHP version.

PHP also reports dynamic properties created by [$this->a, $this->b] = ...,
foreach (... as $this->x), &$this->x, $this->$name and writes through another
variable. The scanner does not see those.

Run from the repo root: python3 -m unittest
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "modern-php", "scripts"))
import scan_candidates as scan  # noqa: E402

# PHP reports every occurrence. The scanner reports these once per line, and a dynamic property at its first write.
ONE_PER_LINE = ['allow-dynamic-props', 'string-interp-dollar-brace']

LINT_86_RULES = ["string-interp-dollar-brace", "implicit-nullable", "backtick-exec", "case-semicolon", "non-canonical-cast"]
LINT_86 = [
    ("str_url_and_comment_markers", {"string-interp-dollar-brace": [2, 5, 6, 7, 8]}, r'''<?php
$u = "http://example.com/${path}";
$v = 'http://example.com/${path}';
$w = "ok"; // "${not}" in a comment
$s = '/* not a comment'; $t = "${f}";
$s = "// not a comment ${g}";
$s = '# not a comment'; $t = "${h}";
$s = "/* ${i} */";
'''),
    ("str_escapes", {"string-interp-dollar-brace": [2, 3, 7, 8, 9, 10]}, r'''<?php
$a = "a \" ${x} \" b";
$b = "a \\${x}";
$c = "a \${x}";
$d = "a \\\${x}";
$f = 'a \' ${x} \' b';
$g = 'C:\\'; $h = "${x}";
$i = "C:\\"; $j = "${x}";
$k = "\\\\"; $l = '\\\\'; $m = "${x}";
$n = "{$x}\\"; $o = "${x}";
'''),
    ("comments_with_quotes", {"string-interp-dollar-brace": [2, 4, 6, 8, 11, 12]}, r'''<?php
/* "${a}" */ $x = "${b}";
// it's a comment with ' quote
$y = "${c}";
# another ' quote and " double and ` tick
$z = "${d}";
/** doc ' " ` */
$w = "${e}";
/* multi
   line ' comment " with ` quotes ${x}
*/ $v = "${f}";
$q = 1; /* unterminated-looking // inside */ $r = "${g}"; // tail ${no}
'''),
    ("heredoc_basic", {"string-interp-dollar-brace": [3, 9, 12, 15]}, r'''<?php
$a = <<<EOT
plain ${x}
EOT;
$b = <<<'EOT'
nowdoc ${x} `tick` "quote
EOT;
$c = <<<"EOT"
quoted id ${x}
EOT;
$d = <<<EOT
  indented ${x}
  it's got ' and " quotes and // slashes and # hash and /* stars
  EOT;
$e = "after ${x}";
'''),
    ("heredoc_closers", {"string-interp-dollar-brace": [3, 5, 7, 11, 15, 17]}, r'''<?php
$a = [<<<EOT
  EOTX not the end ${x}
  EOT_ not the end either
  EOT, "tail ${y}"];
$b = foo(<<<A
  ${z}
  A, <<<'B'
  ${no}
  B);
$c = "${w}";
$d = <<<EOT
EOT;
$e = <<<  EOT
  spaces before id ${v}
  EOT;
$f = "${u}";
'''),
    ("interp_nested", {"string-interp-dollar-brace": [2, 3, 5, 6, 7, 8, 10, 11, 12, 14]}, r'''<?php
$a = "x {$u["name"]} ${v}";
$b = "x {$o->m("}")} ${v}";
$c = "x {$a['k']['j']} y";
$d = "x ${a['k']} y";
$e = "{$a}${b}";
$f = "${a}{$b}";
$g = "$a[0] $a->b $$a ${a}";
$h = "{$fn(function () { return "}"; })}";
$i = "${a}";
$j = "{$o->m('"')} ${v}";
$k = "{$o->m("\"")} ${v}";
$l = "$ {a} {$a} { $a} \{$a} $a{";
$m = "${a}";
'''),
    ("backticks", {"string-interp-dollar-brace": [6], "backtick-exec": [2, 6, 7, 11, 12, 14]}, r'''<?php
$a = `ls -la`;
$b = "`not exec`";
$c = '`not exec`';
// `not exec`
$d = `echo ${x}`;
$e = `echo "it's"`;
$f = <<<EOT
`not exec`
EOT;
$g = `echo \`nested\``;
$h = trim(`whoami`);
/* `no` */ # `no`
$i = `multi
line`;
'''),
    ("templates", {"string-interp-dollar-brace": [6]}, r'''<p><?= $title ?></p>
<script>const s = `${b}`; const t = c ? 1 : d ? 2 : 3; // "${x}"</script>
<?php if ($x): ?>
  <b>"${not php}"</b> `not exec` (integer)
<?php endif; ?>
<?php $y = "${z}"; // comment ?> text "${html}" <?php $q = "${r}";
?>
trailing html "${nope}" `nope`
'''),
    ("hash_and_attributes", {"string-interp-dollar-brace": [9], "implicit-nullable": [8, 10]}, r'''<?php
#[\Attr('x')]
function f() {}
# comment "${x}" `t`
#[
  \Attr("y")
]
function g(#[\SensitiveParameter] string $password = null) {}
$x = "${h}"; # trailing "${no}"
#[\Attr] #[\Other] function h(int $n = null) {}
'''),
    ("implicit_nullable_shapes", {"implicit-nullable": [3, 9, 10, 12, 13, 14, 15, 16, 16, 17, 18, 19, 22, 23, 25, 25, 26, 27, 28, 28, 28, 28, 29, 30, 30, 31, 32, 33, 33, 34, 34, 36, 37, 37]}, r'''<?php
interface A {} interface B {} interface C {}
function f1(A|B $x = null) {}
function f2(A|null $x = null) {}
function f3(null|A $x = null) {}
function f4(?A $x = null) {}
function f5(mixed $x = null) {}
function f6($x = null) {}
function f7(A&B $x = null) {}
function f8((A&B)|C $x = null) {}
function f9((A&B)|null $x = null) {}
$f10 = fn(A $x = null) => $x;
$f11 = function (A $x = null) use ($f10) {};
$f12 = static fn &(A $x = null) => $x;
function f13(array &$x = null) {}
function f14(int $x = null, string $y = NULL) {}
function f15(\Foo\Bar $x = null) {}
interface I { function f(self $x = null); }
abstract class K { abstract protected function g(K $x = null, int ...$rest); }
function f16(
    A $first,
    B $second = null,
    #[\SensitiveParameter] C $third = null
) {}
function f17(A $x = null /* why */, B $y = /* c */ null) {}
function f18(int $x = 1, A $y = null) {}
class P { function __construct(private ?A $a = null, public readonly A|B|null $b = null, A $c = null) {} }
function f20(callable $cb = null, iterable $it = null, object $o = null, int|array $s = null) {}
function f21(A $x = null,) {}
function f22(A $x = Null, A | B $y = null, ? A $z = null) {}
function &f23(A $x = null) { return $x; }
$f24 = function &(A $x = null) {};
function f25(A $x = null): ?A { return fn(B $y = null): ?B => $y; }
class Q { public function fn(A $x = null) {} public function function(A $y = null) {} }
$r = $q->fn(null); $s = Q::function(null); $t = array_map(fn($v) => $v, []);
function f26(A $x = null, $untyped = null, ...$rest) {}
function f27(string $sep = ',', A $x = null, array $opts = ['a' => null, 'b' => [1, 2]], B $y = null) {}
'''),
    ("case_semicolon", {"case-semicolon": [3, 5, 8, 10, 12, 20]}, r'''<?php
switch ($x) {
    case 1;
        break;
    case 'a;b';
        break;
    case FOO: break;
    case Foo::BAR;
        break;
    case 2; break;
    case 3: foo(); break;
    default;
}
enum E { case A; case B; }
enum F: string {
    case A = 'a';
    case B = 'b';
    public function f() {
        switch ($this) {
            case self::A;
                return 1;
            default:
                return 2;
        }
    }
}
'''),
    ("casts", {"non-canonical-cast": [2, 3, 4, 5, 7, 8]}, r'''<?php
$a = (integer) $x;
$b = (boolean) $x;
$c = (double) $x;
$d = (binary) $x;
$e = (int) $x; $f = (bool) $x; $g = (float) $x; $h = (string) $x;
$i = ( integer ) $x;
$j = (INTEGER) $x;
// (integer) in a comment
$k = '(integer) in a string';
/** @param (boolean) $x */
'''),
    ("required_after_optional", {"implicit-nullable": [6]}, r'''<?php
function a($x = 1, $y) {}
function b(int $x = 1, int $y) {}
function c($x, $y = 1) {}
function d(?Foo $x = null, $y) {}
function e(Foo $x = null, $y) {}
'''),
    ("function_keyword_edges", {"implicit-nullable": [3, 4, 7, 8, 8]}, r'''<?php
interface A {}
$a = array_map(callback:fn(A $x = null) => $x, array: []);
$b = ['k'=>fn(A $x = null) => $x];
$c = $o->fn(A::class, $y = null);
$d = $o?->fn($z = null);
class R { function f() { return static fn(A $x = null) => $x; } }
$e = $cond ?fn(A $x = null) => 1:fn(A $y = null) => 2;
use function Foo\bar;
'''),
]

LINT_74_RULES = ["nested-ternary", "curly-offset"]
LINT_74 = [
    ("nested_ternary", {"nested-ternary": [2, 10, 12, 17, 24]}, r'''<?php
$a = $x ? 1 : $y ? 2 : 3;
$b = ['a' => $x ? 1 : 2, 'b' => $y ? 3 : 4];
$c = ($x ? 1 : $y) ? 2 : 3;
$d = $x ? 1 : ($y ? 2 : 3);
$e = $x ?: $y ?: $z;
$f = $x ? $y ? 1 : 2 : 3;
$g = $x ?? $y ? 1 : 2;
$h = $x ? Foo::A : Foo::B;
$i = $x ? Foo::A : $y ? Foo::B : Foo::C;
$j = "s" . ($x ? 'a' : 'b') . ($y ? "c" : 'd');
$k = $x ? foo(1, 2) : $y ? bar([1, 2]) : baz();
$l = $x ? 'a:b' : 'c?d';
$m = $x ? 1 : 2; $n = $y ? 3 : 4;
function f(?int $a, ?string $b): ?array { return $a ? [$a] : null; }
$o = $x ? 'a ? b : c' : "d ? e : f";
$p = $x
    ? 'multi'
    : $y
        ? 'line'
        : 'nested';
$q = foo($x ? 1 : 2, $y ? 3 : 4);
$r = [$x ? 1 : 2, $y ? 3 : 4];
$s = $x ? 1 : 2 ? 3 : 4;
'''),
    ("nested_ternary_short_mix", {"nested-ternary": [2, 3]}, r'''<?php
$p = $x ?: $y ? 1 : 2;
$q = $x ? 1 : $y ?: 2;
'''),
    ("curly_offset", {"curly-offset": [2, 3, 5, 6, 9, 10]}, r'''<?php
$a = $s{0};
$b = $s{$i};
$c = "{$s}";
$d = $arr{'key'};
$e = $s{ 1 };
$f = "$s{0}";
if ($x) { $y = 1; }
$g = $obj->prop{0};
$h = $s[0]{1};
'''),
]

RUN_84_RULES = ["allow-dynamic-props"]
RUN_84 = [
    ("dyn_write_forms", {"allow-dynamic-props": [3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 17, 18, 19, 20]}, r'''<?php
class Plain {
    function a() { $this->a1 = 1; }
    function b() { $this->b1 ??= 1; }
    function c() { $this->c1[] = 1; }
    function d() { $this->d1['k'] = 1; }
    function e() { $this->e1 .= 'a'; }
    function f() { $this->f1++; }
    function g() { $this->g1 += 1; }
    function h() { $this->h1['a']['b'] = 1; }
    function i() { --$this->i1; }
    function j() { $this->j1 = $this->j2 = 0; }
    function k() { if (@$this->k1 == 1) {} if (@$this->k2 === 1) {} $x = [@$this->k3 => 1]; $y = @$this->k4 <= 1; $z = @$this->k5 != 2; }
    function l() { $this->l1 **= 2; $this->l2 <<= 1; $this->l3 |= 1; }
    function m() { $this->m1
        = 1; }
    function n() { $this -> n1 = 1; }
    function o() { ++$this->o1; }
    function p() { $this->p1[1][2][] = 'x'; }
    function q() { $this->q1 ??= $this->q2 ?? 3; }
}
'''),
    ("dyn_exemptions", {"allow-dynamic-props": [2, 9, 10, 15]}, r'''<?php
class WithGet { function __get($n) { return null; } function w() { $this->g = 1; } }
class WithSet { function __set($n, $v) {} function w() { $this->s = 1; } }
class Std extends \stdClass { function w() { $this->x = 1; } }
#[\AllowDynamicProperties] class Allowed { function w() { $this->al = 1; } }
class AllowedChild extends Allowed { function w2() { $this->ac = 1; } }
#[\AllowDynamicProperties]
final class Allowed2 { function w() { $this->al2 = 1; } }
class MentionsStd { function w() { $this->ms = new \stdClass(); } function x(): \stdClass { return new \stdClass(); } }
class SetInString { function w() { $this->sis = "__set AllowDynamicProperties"; } }
class StdChild extends Std { function w3() { $this->sc = 1; } }
class SetChild extends WithSet { function w4() { $this->sch = 1; } }
trait Magic { function __set($n, $v) {} }
class UsesMagic { use Magic; function w5() { $this->um = 1; } }
class AfterAllowed { function w6() { $this->aa = 1; } }
'''),
    ("dyn_declared", {"allow-dynamic-props": [11, 13]}, r'''<?php
class Declared {
    private $a, $b;
    public private(set) string $name = '';
    private \Countable&\Traversable $both;
    protected static $s;
    var $legacy;
    public ?int $typed = null, $second = 2;
    private array $arr = ['k' => [1, 2], 'j' => 'x'], $afterArray;
    final public const X = 1;
    public string $hooked { get => 'x'; set { $this->backing = $value; } }
    function w() { $this->a = 1; $this->b = 2; $this->name = 'x'; $this->both = new \ArrayObject(); $this->legacy = 1; }
    function w2() { $this->typed = 1; $this->second = 3; $this->arr = []; $this->afterArray = []; $this->hooked = 'y'; $this->undeclared = 1; }
}
'''),
    ("dyn_inheritance", {"allow-dynamic-props": [2, 4, 6, 7, 9, 11]}, r'''<?php
trait HasProp { protected $fromTrait; private $traitPrivate; function tw() { $this->traitUndeclared = 1; } }
class UsesTrait { use HasProp; function w() { $this->fromTrait = 1; $this->traitPrivate = 2; } }
class Promoted { function __construct(private int $p = 0, protected readonly int $q = 0, int $plain = 0) {} function w() { $this->p = 1; $this->plain = 2; } }
class ParentDecl { protected $inherited; private $parentPrivate; }
class Child extends ParentDecl { function w() { $this->inherited = 1; $this->parentPrivate = 2; } }
class GrandChild extends Child { function w3() { $this->inherited = 2; $this->gc = 1; } }
abstract class Base { protected $base; }
final class Impl extends Base { use HasProp; function w4() { $this->base = 1; $this->fromTrait = 2; $this->impl = 3; } }
class PromotedParent { function __construct(protected int $pp = 0, private int $ppPrivate = 0) {} }
class PromotedChild extends PromotedParent { function w5() { $this->pp = 1; $this->ppPrivate = 2; } }
'''),
    ("dyn_anonymous_and_closures", {"allow-dynamic-props": [8, 11, 12, 13, 16]}, r'''<?php
class OuterBase { protected $baseProtected; private $basePrivate; function __construct($a = null, $b = null) {} }
class Outer {
    private $declared;
    function make() {
        return new class {
            private $inner;
            function w() { $this->inner = 1; $this->anonUndeclared = 2; $this->declared = 3; }
        };
    }
    function w() { $this->declared = 1; $this->inner = 2; }
    function cb() { $f = function () { $this->fromClosure = 1; }; $f(); }
    function arrow() { $f = fn() => $this->fromArrow = 1; $f(); }
    function makeWithArgs() {
        return new class(1, [2]) extends OuterBase {
            function w() { $this->onChild = 1; $this->baseProtected = 2; $this->basePrivate = 3; }
        };
    }
}
'''),
    ("dyn_misc", {"allow-dynamic-props": [8]}, r'''<?php
class Misc {
    public static $count = 0;
    private $items = [];
    function a() { self::$count = 1; static::$count++; $this->items[] = 1; $this->items['k'] = 2; }
    function d() { $this->method()->prop = 1; }
    function method() { return new \stdClass(); }
    function e(): void { $this->e1 = fn() => 1; $this->e2 = [1, 2]; }
    function f() { @$this?->f1; isset($this->f2); empty($this->f3); unset($this->f4); }
    function g() { $s = "$this->g1 = 1"; $t = '$this->g2 = 1'; /* $this->g3 = 1; */ }
}
'''),
    ("dyn_static", {"allow-dynamic-props": [7, 8]}, r'''<?php
class St {
    protected static $s;
    public static $count = 0, $other;
    private $mine;
    function f() { self::$count = 1; static::$count++; $this->mine = 1; }
    function g() { $this->s = 1; }
    function h() { $this->count++; }
}
'''),
]


class PhpParityTest(unittest.TestCase):
    def check(self, cases, rules):
        for name, expected, code in cases:
            found = scan.scan_file(name + ".php", code, list(scan.RULES))
            for rule in rules:
                with self.subTest(case=name, rule=rule):
                    lines = sorted(line for rid, line, _ in found if rid == rule)
                    if rule in ONE_PER_LINE:
                        lines = sorted(set(lines))
                    self.assertEqual(lines, expected.get(rule, []))

    def test_compile_time_deprecations_of_php_86(self):
        self.check(LINT_86, LINT_86_RULES)

    def test_constructs_removed_in_php_80(self):
        self.check(LINT_74, LINT_74_RULES)

    def test_dynamic_properties_on_php_84(self):
        self.check(RUN_84, RUN_84_RULES)


if __name__ == "__main__":
    unittest.main()
