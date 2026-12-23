#!/usr/bin/env python3
"""Detect the PHP version range a project targets.

Usage: detect_php_version.py [PROJECT_ROOT] [--json]

Reads, in order of authority:
  1. composer.json  require.php         -> min/max the code must run on
  2. composer.json  config.platform.php -> runtime Composer resolves deps for
  3. composer.lock  platform / platform-overrides, highest dependency floor
  4. .php-version, .tool-versions, Dockerfile*/compose* images (ARG defaults,
     ${VAR:-default} and PHP* variables of .env resolved), CI configs (GitHub,
     GitLab, Bitbucket, CircleCI, Travis, Woodpecker, Drone, Azure),
     DDEV/Lando/Platform.sh/Upsun
  5. phpstan / rector / php-cs-fixer config hints
  6. `php -v` (runtime only, never a floor)

Prints the effective floor (newest syntax allowed) and ceiling (newest runtime
whose deprecations matter), plus every source found and the QA tools present.
Without require.php the floor is the lowest version the sources in 4 name. A
warning lists them when they disagree.
Also lists symfony/polyfill-phpXY packages (composer.json require or lock):
their versions widen the API level (functions/classes, never syntax) and
feed the scanner's --polyfills flag. Polyfills at or below the floor are
flagged as redundant.
"""
import json
import os
import re
import shutil
import subprocess
import sys

# PHP minors this skill knows about. Raise when new releases ship.
KNOWN = [(5, 3), (5, 4), (5, 5), (5, 6), (7, 0), (7, 1), (7, 2), (7, 3), (7, 4),
         (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 6)]
LATEST = KNOWN[-1]


def vt(s):
    """'8.1.3' -> (8, 1). Returns None if unparsable."""
    m = re.match(r"\s*v?(\d+)(?:\.(\d+|\*|x))?", str(s))
    if not m:
        return None
    major = int(m.group(1))
    minor = m.group(2)
    return (major, 0 if minor in (None, "*", "x") else int(minor))


def find_minor(s):
    """First X.Y in s as (X, Y). Unlike vt(), a bare major is not enough."""
    m = re.search(r"(?<![\d.])(\d+)\.(\d+)", str(s))
    return (int(m.group(1)), int(m.group(2))) if m else None


def fmt(v):
    return f"{v[0]}.{v[1]}" if v else None


def plausible(v):
    """A PHP release we know, or a near-future one (8.7, 9.0). Filters tool versions like 3.64."""
    return v in KNOWN or (v > LATEST and v[0] <= LATEST[0] + 1 and v[1] < 10)


# ---- Composer constraints -------------------------------------------------

OPS = r"\^|~|<>|!=|>=|<=|==|=|>|<"
PART = re.compile(r"^(%s)?v?(\d+|[xX*])((?:\.(?:\d+|[xX*]))*)" % OPS)
HYPHEN = re.compile(r"(?<![\w.^~<>=!])(v?\d[\w.*]*)\s+-\s+(v?\d[\w.*]*)")


def segments(major, rest):
    """('8', '.1.x') -> [8, 1, None]. None marks a wildcard."""
    return [int(s) if s.isdigit() else None for s in [major] + rest.split(".")[1:]]


def bounds(op, segs):
    """(lo, hi) minors one comparator allows. None = no bound on that side."""
    major = segs[0]
    if major is None:  # *
        return None, None
    minor = segs[1] if len(segs) > 1 else None
    lo = (major, minor or 0)
    whole_major = (major, 99)
    if op == "^":
        return lo, whole_major
    if op == "~":
        # ~8.1 -> >=8.1 <9.0 ; ~8.1.2 -> >=8.1.2 <8.2
        return lo, (lo if len(segs) > 2 and segs[2] is not None else whole_major)
    if op in (">=", ">"):
        return lo, None  # >8.1 still allows 8.1.x patches
    if op == "<":
        if any(segs[2:]):  # <8.4.5 still allows 8.4.4
            return None, lo
        if minor:  # <8.4 and <8.4.0 stop at 8.3
            return None, (major, minor - 1)
        return None, (major - 1, 99)  # <9 and <9.0 stop at 8.99
    if op == "<=":
        return None, lo
    if op in ("!=", "<>"):
        return None, None
    if minor is None and len(segs) > 1:  # 8.* / 8.x
        return lo, whole_major
    return lo, lo  # 8.2.*, 8.2, 8.2.1. A bare "8" is 8.0.0 to Composer


def parse_branch(branch):
    """Lower and upper bound (inclusive minor) for one AND-ed constraint branch."""
    found = []

    def hyphen(m):
        # 8.1 - 8.3 -> >=8.1 <8.4 ; 8.1 - 8 -> >=8.1 <9
        a, b = PART.match(m.group(1)), PART.match(m.group(2))
        if a and b:
            to = segments(b.group(2), b.group(3))
            found.append((bounds(">=", segments(a.group(2), a.group(3)))[0],
                          bounds("", to if len(to) > 1 else to + [None])[1]))
        return " "

    branch = re.sub(r"\s+as\s+\S+", "", branch.strip())  # inline alias
    branch = re.sub(r"(%s)\s+" % OPS, r"\1", branch)  # ">= 8.1" is one comparator, not two
    branch = HYPHEN.sub(hyphen, branch)
    for part in re.split(r"[\s,]+", branch):
        m = PART.match(part.split("@", 1)[0])  # drop @dev stability flags
        if m:
            found.append(bounds(m.group(1) or "", segments(m.group(2), m.group(3))))
    lo = hi = None
    for cand_lo, cand_hi in found:
        if cand_lo and (lo is None or cand_lo > lo):
            lo = cand_lo
        if cand_hi and (hi is None or cand_hi < hi):
            hi = cand_hi
    return lo, hi


def parse_constraint(c):
    """Composer constraint -> (min, max) across OR branches. max None = open."""
    los, his, open_top = [], [], False
    for b in re.split(r"\s*\|\|?\s*", str(c).strip()):
        lo, hi = parse_branch(b)
        lo = lo or (5, 0)
        if hi is not None and hi < lo:
            continue  # branch nothing can satisfy, e.g. ">=8.4 <8.2"
        los.append(lo)
        if hi is None or lo > LATEST:
            open_top = True  # no upper bound, or only releases newer than we know
        else:
            # Clamp x.99, and anything newer than we know, to the newest known minor in range
            known = [k for k in KNOWN if lo <= k <= hi]
            his.append(known[-1] if known else hi)
    if not los:
        return (5, 0), None
    return min(los), (None if open_top else max(his))


# ---- Files ----------------------------------------------------------------

def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.read()
    except OSError:
        return ""


def read_json(path):
    """(data, error). Missing file: (None, None). Unparsable: (None, reason)."""
    if not os.path.isfile(path):
        return None, None
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f), None
    except (OSError, ValueError) as e:
        return None, str(e)


def as_dict(x):
    return x if isinstance(x, dict) else {}


def find_files(root, names, max_depth=2):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        depth = dirpath[len(root):].count(os.sep)
        dirnames[:] = sorted(d for d in dirnames if d not in ("vendor", "node_modules", ".git", "var"))
        if depth >= max_depth:
            dirnames[:] = []
        for fn in sorted(filenames):
            if any(re.fullmatch(n, fn) for n in names):
                out.append(os.path.join(dirpath, fn))
    return out


# ---- PHP versions named by Docker, CI and environment configs -----------------

DOCKER_NAMES = [r"Dockerfile.*", r".*\.Dockerfile", r"docker-compose.*\.ya?ml", r"compose.*\.ya?ml"]
ENV_CONFIGS = [".ddev/config.yaml", ".lando.yml", ".platform.app.yaml", ".upsun/config.yaml"]
CI_FILES = [".gitlab-ci.yml", ".gitlab-ci.yaml", "bitbucket-pipelines.yml", ".circleci/config.yml", ".travis.yml",
            ".woodpecker.yml", ".woodpecker.yaml", ".drone.yml", "azure-pipelines.yml"]

VAR_REF = re.compile(r"\$\{(\w+)(?::?-([^}]*))?\}|\$(\w+)")
ARG_LINE = re.compile(r"^[ \t]*(?:ARG|ENV)[ \t]+(\w+)(?:=|[ \t]+)[\"']?([^\s\"']+)", re.I | re.M)
IMAGE_VARIANTS = r"fpm|cli|apache|apache2|nginx|zts|dev|alpine|unit|runtime|base|swoole|roadrunner|litespeed|caddy|composer|node|xdebug|prod|ci"
TOKENS = [
    # php:8.3-fpm, serversideup/php:8.3-fpm-nginx, webdevops/php-nginx:8.2
    re.compile(r"\bphp(?:-(?:%s))*:v?(\d+)\.(\d+)" % IMAGE_VARIANTS, re.I),
    # dunglas/frankenphp:1-php8.4, wordpress:6-php8.3-apache, apt package php8.3-fpm
    re.compile(r"(?<![\w.])php-?(\d+)\.(\d+)", re.I),
    # apk package php83-fpm, laravelsail/php83-composer, bref/php-83-fpm
    re.compile(r"(?<![\w.])php-?([578])(\d)(?![\w.])", re.I),
    # /etc/php/8.3/fpm/php.ini
    re.compile(r"/php/(\d+)\.(\d+)/"),
    # Laravel Sail: context vendor/laravel/sail/runtimes/8.3, image sail-8.3/app
    re.compile(r"\bsail(?:/runtimes/|-)(\d+)\.(\d+)\b"),
]
VERSION_KEY = r"(?:\w*php[-_]?ver(?:sion)?s?|php)"
# php-version: '8.3' / php: [8.2, 8.3] / - php: 8.1 / ARG PHP_VERSION=8.3 / php_version: "8.3"
KEY_LINE = re.compile(r"^([ \t]*)(?:-[ \t]+|(?:ARG|ENV|export)[ \t]+)?[\"']?(%s)[\"']?[ \t]*[:=][ \t]*(.*)$" % VERSION_KEY, re.I | re.M)
# - { php: '8.1', deps: lowest }
KEY_FLOW = re.compile(r"[{,][ \t]*[\"']?(%s)[\"']?[ \t]*:[ \t]*[\"']?(\d+)\.(\d+)" % VERSION_KEY, re.I)
VERSION_VALUE = re.compile(r"(?<![\w./:-])(\d{1,2})\.(\d{1,2})(?:\.\d+)*(?![\w.])")
LIST_ITEM = re.compile(r"^([ \t]*)-[ \t]+(.*)$")


def expand_vars(text, env):
    """Resolve ${VAR}, $VAR and ${VAR:-default}. Unknown variables without a default stay as written."""
    def sub(m):
        name = m.group(1) or m.group(3)
        if name in env:
            return env[name]
        return m.group(2) if m.group(2) is not None else m.group(0)
    return VAR_REF.sub(sub, text)


def dockerfile_vars(text):
    """ARG/ENV defaults of a Dockerfile. `ARG X` without a default is left to the caller."""
    env = {}
    for m in ARG_LINE.finditer(text):
        env.setdefault(m.group(1), expand_vars(m.group(2), env))
    return env


def dotenv_vars(path):
    """PHP-related variables of a .env file (what compose substitutes). Other values are never read out."""
    env = {}
    for line in read_text(path).splitlines():
        m = re.match(r"\s*(?:export\s+)?(\w*php\w*)\s*=\s*[\"']?([\w.:/-]*)", line, re.I)
        if m:
            env[m.group(1)] = m.group(2)
    return env


def token_around(text, start, end):
    """The whole image reference or package name around a match, for display."""
    while start > 0 and re.match(r"[\w./:@-]", text[start - 1]):
        start -= 1
    while end < len(text) and re.match(r"[\w./:@-]", text[end]):
        end += 1
    return text[start:end][:80]


def versions_in(text, env=None):
    """[(label, (major, minor))] for each PHP version a Docker/CI/YAML text names, first mention first."""
    text = re.sub(r"(?m)(^|\s)#.*$", r"\1", expand_vars(text, env or {}))
    found = []  # (is_key, position, label, version): image tags win the label over version keys
    for rx in TOKENS:
        for m in rx.finditer(text):
            found.append((0, m.start(), token_around(text, m.start(), m.end()), (int(m.group(1)), int(m.group(2)))))
    for m in KEY_FLOW.finditer(text):
        found.append((1, m.start(), "%s %s.%s" % m.groups(), (int(m.group(2)), int(m.group(3)))))
    for m in KEY_LINE.finditer(text):
        indent, key, value = len(m.group(1)), m.group(2), m.group(3).strip()
        values = [value]
        if not value:
            # YAML block list under the key: "- '8.2'" lines at the same or a deeper indentation
            values = []
            for line in text[m.end():m.end() + 4000].split("\n")[1:]:
                item = LIST_ITEM.match(line)
                if not line.strip():
                    continue
                if not item or len(item.group(1)) < indent:
                    break
                values.append(item.group(2))
        for value in values:
            for vm in VERSION_VALUE.finditer(value):
                found.append((1, m.start(), "%s %s.%s" % (key, vm.group(1), vm.group(2)), (int(vm.group(1)), int(vm.group(2)))))
    out, seen = [], set()
    for _, _, label, v in sorted(found):
        if plausible(v) and v not in seen:
            seen.add(v)
            out.append((label, v))
    return out


def php_runtime():
    """Version of the php binary on PATH, or None."""
    if not shutil.which("php"):
        return None
    try:
        out = subprocess.run(["php", "-r", "echo PHP_VERSION;"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return out.strip() or None


# ---- Detection ------------------------------------------------------------

def detect(root):
    sources = []
    warnings = []
    env_sources = []  # (source, version): files naming the runtime the code is deployed, developed or tested on

    def rel(path):
        return os.path.relpath(path, root)

    def add_env(source, value, v, hi=None):
        s = {"source": source, "value": value}
        if v:
            s["min"] = fmt(v)
            env_sources.append((source, v))
        if hi and hi != v:
            s["max"] = fmt(hi)
        sources.append(s)

    composer, err = read_json(os.path.join(root, "composer.json"))
    if err:
        warnings.append(f"composer.json is not valid JSON ({err}). Nothing was read from it: fix it, or ask which PHP version to target.")
    elif composer is None:
        nested = [rel(f) for f in find_files(root, [r"composer\.json"], max_depth=3)]
        if nested:
            warnings.append(f"No composer.json in the root. Found {', '.join(nested[:5])}{' and more' if len(nested) > 5 else ''}: run the detection on the package you are working in.")
    composer = as_dict(composer)
    require = as_dict(composer.get("require"))
    # Composer defaults "type" to library, but most apps never set it. Guess from shape.
    if composer.get("type"):
        pkg_type = str(composer["type"])
    elif any(os.path.exists(os.path.join(root, p)) for p in ("bin/console", "artisan", "public/index.php", "web/index.php")):
        pkg_type = "project (guessed: has app entry point)"
    else:
        pkg_type = "library (composer default; confirm)"
    is_app = pkg_type.startswith("project")
    req = require.get("php")
    req = str(req) if req else None
    floor = ceiling = None
    floor_origin = None
    if req:
        floor, ceiling = parse_constraint(req)
        floor_origin = "require.php floor"
        sources.append({"source": "composer.json require.php", "value": req, "min": fmt(floor), "max": fmt(ceiling)})

    platform = as_dict(as_dict(composer.get("config")).get("platform")).get("php")
    pv = None
    if platform:
        pv = vt(platform)
        sources.append({"source": "composer.json config.platform.php", "value": platform, "min": fmt(pv)})
        if floor is None:
            floor = pv
            ceiling = ceiling or pv
            floor_origin = "config.platform.php"
        elif pv and pv < floor:
            warnings.append(f"config.platform.php {platform} is below require.php floor {fmt(floor)}: deps resolve for a runtime the package does not allow.")
        elif pv and pv > floor and not pkg_type.startswith("library"):
            warnings.append(f"config.platform.php {platform} is above require.php floor {fmt(floor)}. For an application the real deploy target is probably {fmt(pv)}; ask before using syntax above {fmt(floor)}.")

    lock, err = read_json(os.path.join(root, "composer.lock"))
    if err:
        warnings.append(f"composer.lock is not valid JSON ({err}). Dependency floors and transitive polyfills were not checked.")
    lock = as_dict(lock)
    locked = [p for p in (lock.get("packages") or []) if isinstance(p, dict)]
    for key in ("platform", "platform-overrides"):
        v = as_dict(lock.get(key)).get("php")
        if v:
            sources.append({"source": f"composer.lock {key}.php", "value": v})

    # Dependencies can force a higher floor than require.php says.
    dep_floor = None
    for p in locked:
        c = as_dict(p.get("require")).get("php")
        if c:
            lo, _ = parse_constraint(c)
            if lo and (dep_floor is None or lo > dep_floor[0]):
                dep_floor = (lo, p.get("name"), c, p.get("version"))
    if dep_floor:
        sources.append({"source": "composer.lock highest dependency floor", "value": f"{dep_floor[1]} requires php {dep_floor[2]}", "min": fmt(dep_floor[0])})

    # symfony/polyfill-phpXY backports functions/classes (never syntax) of PHP X.Y.
    polyfills = {}
    poly_re = re.compile(r"^symfony/polyfill-php(\d)(\d)$")
    for name in require:
        m = poly_re.match(name)
        if m:
            polyfills[name] = {"package": name, "version": f"{m.group(1)}.{m.group(2)}", "direct": True}
    for p in locked:
        name = p.get("name") or ""
        m = poly_re.match(name)
        if m and name not in polyfills:
            polyfills[name] = {"package": name, "version": f"{m.group(1)}.{m.group(2)}", "direct": False}
    polyfills = sorted(polyfills.values(), key=lambda x: vt(x["version"]))

    p = os.path.join(root, ".php-version")
    if os.path.isfile(p):
        v = read_text(p).strip()
        add_env(".php-version", v, find_minor(v))
    for line in read_text(os.path.join(root, ".tool-versions")).splitlines():
        parts = line.split("#", 1)[0].split()
        if len(parts) >= 2 and parts[0] == "php":
            add_env(".tool-versions", parts[1], find_minor(parts[1]))

    compose_env = dotenv_vars(os.path.join(root, ".env"))
    for f in find_files(root, DOCKER_NAMES) + [os.path.join(root, f) for f in ENV_CONFIGS]:
        txt = read_text(f)
        is_yaml = f.endswith((".yml", ".yaml"))
        for label, v in versions_in(txt, compose_env if is_yaml else dockerfile_vars(txt)):
            add_env(rel(f), label, v)

    ci = [os.path.join(root, f) for f in CI_FILES]
    for d in (".github", ".gitlab", ".woodpecker"):
        if os.path.isdir(os.path.join(root, d)):
            ci += find_files(os.path.join(root, d), [r".*\.ya?ml"], max_depth=3)
    for f in ci:
        vs = sorted(v for _, v in versions_in(read_text(f)))
        if vs:
            add_env(rel(f), "CI PHP versions " + ", ".join(fmt(v) for v in vs), vs[0], vs[-1])

    # QA tooling
    tools = {}
    dev = {**require, **as_dict(composer.get("require-dev"))}
    for name, pkgs in {
        "rector": ["rector/rector"],
        "phpstan": ["phpstan/phpstan"],
        "psalm": ["vimeo/psalm"],
        "php-cs-fixer": ["friendsofphp/php-cs-fixer", "php-cs-fixer/shim"],
        "phpcs": ["squizlabs/php_codesniffer"],
        "phpunit": ["phpunit/phpunit"],
        "pest": ["pestphp/pest"],
    }.items():
        declared = next((p for p in pkgs if p in dev), None)
        binpath = os.path.join(root, "vendor", "bin", name)
        if declared or os.path.exists(binpath):
            tools[name] = {"declared": declared, "installed": os.path.exists(binpath)}
    for cfg in ("rector.php", "phpstan.neon", "phpstan.neon.dist", "phpstan.dist.neon", "psalm.xml", ".php-cs-fixer.php", ".php-cs-fixer.dist.php", "phpunit.xml", "phpunit.xml.dist"):
        p = os.path.join(root, cfg)
        if os.path.isfile(p):
            txt = read_text(p)
            hint = None
            m = re.search(r"phpVersion:\s*(\d+)", txt)
            if m:
                n = int(m.group(1))
                hint = f"phpVersion {n // 10000}.{(n // 100) % 100}"
            m = re.search(r"(?:withPhpSets\(\s*php(\d)(\d)\s*:|SetList::PHP_(\d)(\d)|LevelSetList::UP_TO_PHP_(\d)(\d)|PhpVersion::PHP_(\d)(\d))", txt)
            if m:
                g = [x for x in m.groups() if x]
                hint = f"rector targets PHP {g[0]}.{g[1]}"
            m = re.search(r"@PHP(\d)(\d)Migration", txt)
            if m:
                hint = f"cs-fixer @PHP{m.group(1)}{m.group(2)}Migration"
            sources.append({"source": cfg, "value": hint or "present"})

    runtime = php_runtime()
    if runtime:
        sources.append({"source": "php binary on PATH (runtime, not a target)", "value": runtime})

    confidence = "high" if req else "low"
    named = []
    for source, _ in env_sources:
        if source not in named:
            named.append(source)
    if floor is None:
        if env_sources:
            floor = min(v for _, v in env_sources)
            floor_origin = "the assumed floor"
            warnings.append(f"No require.php in composer.json. Floor guessed from {', '.join(named)}. Confirm with the user before using version-specific syntax.")
        elif dep_floor:
            floor = dep_floor[0]
            warnings.append(f"No require.php in composer.json. Floor guessed from composer.lock: {dep_floor[1]} needs PHP >= {fmt(floor)}, so nothing lower can run. The real target may be newer: confirm with the user.")
        elif runtime:
            floor = vt(runtime)
            warnings.append("Only the local php binary was found. Its version is a guess at the target, not a requirement.")
        else:
            warnings.append("No PHP version source found. Ask the user which version the code must support.")
    elif not req:
        warnings.append("No require.php in composer.json. Floor taken from config.platform.php.")
    if not req:
        # Without require.php, sources naming different versions mean nobody declared the target.
        seen = ([("config.platform.php", pv)] if pv else []) + env_sources
        if len({v for _, v in seen}) > 1:
            taken = fmt(floor) if pv else f"the lowest, {fmt(floor)},"
            warnings.append(f"Sources disagree on the PHP version: {', '.join(f'{s} {fmt(v)}' for s, v in seen)}. Took {taken} as the floor. Ask which version to target before suggesting anything version-specific.")

    if dep_floor and floor and floor_origin and dep_floor[0] > floor:
        name, constraint, version = dep_floor[1], dep_floor[2], dep_floor[3]
        if is_app:
            warnings.append(f"Locked dependency {name} needs PHP >= {fmt(dep_floor[0])}, above {floor_origin} {fmt(floor)}. The app cannot actually run below {fmt(dep_floor[0])}; consider raising require.php (ask first).")
        else:
            direct = require.get(name)
            resolved = f"{name} {version}" if version else name
            asked = f"composer.json asks for {name} {direct}" if direct else f"{name} is a transitive dependency"
            warnings.append(f"composer.lock resolved {resolved} (php {constraint}), above {floor_origin} {fmt(floor)}. For a library that is no conflict by itself: users resolve their own versions. {asked}: check that an allowed release still runs on PHP {fmt(floor)}, e.g. composer update --prefer-lowest on {fmt(floor)}.")

    effective_ceiling = ceiling or LATEST
    for pf in polyfills:
        pf["redundant"] = bool(floor and vt(pf["version"]) <= floor)
    useful = [pf["version"] for pf in polyfills if not pf["redundant"]]
    return {
        "root": root,
        "package_type": pkg_type,
        "require_php": req,
        "floor": fmt(floor),
        "ceiling": fmt(ceiling) if ceiling else f"open (treat as {fmt(LATEST)})",
        "features_up_to": fmt(floor),
        "deprecations_up_to": fmt(effective_ceiling),
        "confidence": confidence,
        "sources": sources,
        "tools": tools,
        "polyfills": polyfills,
        "api_polyfilled_versions": useful,
        "warnings": warnings,
    }


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    args = [a for a in argv if not a.startswith("--")]
    root = os.path.abspath(args[0] if args else ".")
    if not os.path.isdir(root):
        print(f"Not a directory: {root}", file=sys.stderr)
        return 2
    result = detect(root)
    if "--json" in argv:
        print(json.dumps(result, indent=2))
        return 0
    print(f"Project: {root}  (type: {result['package_type']})")
    print(f"require.php: {result['require_php'] or '-'}")
    print(f"Floor (newest syntax/features allowed): PHP {result['floor'] or 'unknown'}  [confidence: {result['confidence']}]")
    print(f"Ceiling (deprecations to fix up to):    PHP {result['deprecations_up_to']}")
    print("Sources:")
    for s in result["sources"]:
        extra = f" -> min {s['min']}" if s.get("min") else ""
        print(f"  - {s['source']}: {s['value']}{extra}")
    print("Tools:", ", ".join(f"{k}{'' if v['installed'] else ' (declared, not installed)'}" for k, v in result["tools"].items()) or "none")
    if result["polyfills"]:
        print("Polyfills (functions/classes only, never syntax):")
        for pf in result["polyfills"]:
            how = "required directly" if pf["direct"] else "transitive only (can vanish when the parent dependency drops it)"
            note = f"  REDUNDANT: floor is already {result['floor']}" if pf["redundant"] else ""
            print(f"  - {pf['package']} -> PHP {pf['version']} APIs, {how}{note}")
    else:
        print("Polyfills: none")
    if result["api_polyfilled_versions"]:
        print(f"Scanner flag: --polyfills {','.join(result['api_polyfilled_versions'])}")
    for w in result["warnings"]:
        print("WARNING:", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
