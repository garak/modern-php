#!/usr/bin/env python3
"""Detect the PHP version range a project targets.

Usage: detect_php_version.py [PROJECT_ROOT] [--json]

Reads, in order of authority:
  1. composer.json  require.php         -> min/max the code must run on
  2. composer.json  config.platform.php -> runtime Composer resolves deps for
  3. composer.lock  platform / platform-overrides
  4. .php-version, .tool-versions, Dockerfile*/docker-compose* (FROM php:X)
  5. phpstan / rector / php-cs-fixer config hints
  6. `php -v` (runtime only, never a floor)

Prints the effective floor (newest syntax allowed) and ceiling (newest runtime
whose deprecations matter), plus every source found and the QA tools present.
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

# Highest PHP minor we know about. Raise when new releases ship.
KNOWN = [(7, 0), (7, 1), (7, 2), (7, 3), (7, 4), (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 6)]
LATEST = KNOWN[-1]


def vt(s):
    """'8.1.3' -> (8, 1). Returns None if unparsable."""
    m = re.match(r"\s*v?(\d+)(?:\.(\d+|\*|x))?", s)
    if not m:
        return None
    major = int(m.group(1))
    minor = m.group(2)
    return (major, 0 if minor in (None, "*", "x") else int(minor))


def fmt(v):
    return f"{v[0]}.{v[1]}" if v else None


def next_major_floor(v):
    return (v[0] + 1, 0)


def parse_branch(branch):
    """Lower and upper bound (inclusive minor) for one AND-ed constraint branch."""
    lo, hi = None, None
    branch = branch.strip()
    if branch in ("", "*"):
        return None, None
    # Hyphen range: 8.1 - 8.3
    m = re.match(r"^(\S+)\s+-\s+(\S+)$", branch)
    if m:
        return vt(m.group(1)), vt(m.group(2))
    for part in re.split(r"[\s,]+", branch):
        if not part:
            continue
        m = re.match(r"^(\^|~|>=|<=|>|<|==|=|!=)?\s*(.+)$", part)
        op, ver = m.group(1) or "", m.group(2)
        v = vt(ver)
        if v is None:
            continue
        has_minor = re.match(r"^\d+\.\d+", ver) is not None
        wildcard = bool(re.match(r"^\d+(\.(\*|x))", ver)) or not has_minor
        cand_lo, cand_hi = None, None
        if op == "^":
            cand_lo, cand_hi = v, (v[0], 99)
        elif op == "~":
            # ~8.1 -> >=8.1 <9.0 ; ~8.1.2 -> >=8.1.2 <8.2
            patch = re.match(r"^\d+\.\d+\.\d+", ver)
            cand_lo, cand_hi = v, ((v[0], v[1]) if patch else (v[0], 99))
        elif op == ">=":
            cand_lo = v
        elif op == ">":
            cand_lo = v  # >8.1 still allows 8.1.x patches; minor floor stays 8.1
        elif op == "<":
            # <8.4 -> highest minor 8.3 ; <9 / <9.0 -> 8.99
            if v[1] == 0:
                cand_hi = (v[0] - 1, 99)
            else:
                cand_hi = (v[0], v[1] - 1)
        elif op == "<=":
            cand_hi = v
        elif op == "!=":
            continue
        else:  # exact or wildcard
            if wildcard and not has_minor:
                cand_lo, cand_hi = (v[0], 0), (v[0], 99)
            elif wildcard:
                cand_lo, cand_hi = (v[0], 0), (v[0], 99)
            else:
                cand_lo, cand_hi = v, v
        if cand_lo and (lo is None or cand_lo > lo):
            lo = cand_lo
        if cand_hi and (hi is None or cand_hi < hi):
            hi = cand_hi
    return lo, hi


def parse_constraint(c):
    """Composer constraint -> (min, max) across OR branches. max None = open."""
    branches = re.split(r"\s*\|\|?\s*", c.strip())
    los, his, open_top = [], [], False
    for b in branches:
        lo, hi = parse_branch(b)
        if lo:
            los.append(lo)
        else:
            los.append((5, 0))
        if hi is None:
            open_top = True
        else:
            his.append(hi)
    lo = min(los) if los else None
    hi = None if open_top or not his else max(his)
    if hi is not None:
        # Clamp x.99 to the newest known minor of that major
        known_in_major = [k for k in KNOWN if k[0] == hi[0] and k <= hi]
        hi = known_in_major[-1] if known_in_major else hi
    return lo, hi


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def find_files(root, names, max_depth=2):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        depth = dirpath[len(root):].count(os.sep)
        dirnames[:] = [d for d in dirnames if d not in ("vendor", "node_modules", ".git", "var")]
        if depth >= max_depth:
            dirnames[:] = []
        for fn in filenames:
            if any(re.fullmatch(n, fn) for n in names):
                out.append(os.path.join(dirpath, fn))
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    as_json = "--json" in sys.argv
    root = os.path.abspath(args[0] if args else ".")
    sources = []
    warnings = []

    composer = read_json(os.path.join(root, "composer.json")) or {}
    # Composer defaults "type" to library, but most apps never set it. Guess from shape.
    if composer.get("type"):
        pkg_type = composer["type"]
    elif any(os.path.exists(os.path.join(root, p)) for p in ("bin/console", "artisan", "public/index.php", "web/index.php")):
        pkg_type = "project (guessed: has app entry point)"
    else:
        pkg_type = "library (composer default; confirm)"
    req = (composer.get("require") or {}).get("php")
    floor = ceiling = None
    if req:
        floor, ceiling = parse_constraint(req)
        sources.append({"source": "composer.json require.php", "value": req, "min": fmt(floor), "max": fmt(ceiling)})

    platform = ((composer.get("config") or {}).get("platform") or {}).get("php")
    if platform:
        pv = vt(platform)
        sources.append({"source": "composer.json config.platform.php", "value": platform, "min": fmt(pv)})
        if floor is None:
            floor = pv
            ceiling = ceiling or pv
        elif pv and pv < floor:
            warnings.append(f"config.platform.php {platform} is below require.php floor {fmt(floor)}: deps resolve for a runtime the package does not allow.")
        elif pv and pv > floor and not pkg_type.startswith("library"):
            warnings.append(f"config.platform.php {platform} is above require.php floor {fmt(floor)}. For an application the real deploy target is probably {fmt(pv)}; ask before using syntax above {fmt(floor)}.")

    lock = read_json(os.path.join(root, "composer.lock")) or {}
    for key in ("platform", "platform-overrides"):
        v = (lock.get(key) or {}).get("php")
        if v:
            sources.append({"source": f"composer.lock {key}.php", "value": v})

    # Dependencies can force a higher floor than require.php says.
    dep_floor = None
    for p in (lock.get("packages") or []):
        c = (p.get("require") or {}).get("php")
        if c:
            lo, _ = parse_constraint(c)
            if lo and (dep_floor is None or lo > dep_floor[0]):
                dep_floor = (lo, p.get("name"), c)
    if dep_floor:
        sources.append({"source": "composer.lock highest dependency floor", "value": f"{dep_floor[1]} requires php {dep_floor[2]}", "min": fmt(dep_floor[0])})
        if floor and dep_floor[0] > floor:
            warnings.append(f"Locked dependency {dep_floor[1]} needs PHP >= {fmt(dep_floor[0])}, above require.php floor {fmt(floor)}. The app cannot actually run below {fmt(dep_floor[0])}; consider raising require.php (ask first).")

    # symfony/polyfill-phpXY backports functions/classes (never syntax) of PHP X.Y.
    polyfills = {}
    poly_re = re.compile(r"^symfony/polyfill-php(\d)(\d)$")
    for name in (composer.get("require") or {}):
        m = poly_re.match(name)
        if m:
            polyfills[name] = {"package": name, "version": f"{m.group(1)}.{m.group(2)}", "direct": True}
    for p in (lock.get("packages") or []):
        m = poly_re.match(p.get("name") or "")
        if m and p["name"] not in polyfills:
            polyfills[p["name"]] = {"package": p["name"], "version": f"{m.group(1)}.{m.group(2)}", "direct": False}
    polyfills = sorted(polyfills.values(), key=lambda x: vt(x["version"]))

    for fn in (".php-version",):
        p = os.path.join(root, fn)
        if os.path.exists(p):
            v = open(p).read().strip()
            sources.append({"source": fn, "value": v, "min": fmt(vt(v))})
    p = os.path.join(root, ".tool-versions")
    if os.path.exists(p):
        for line in open(p):
            if line.startswith("php "):
                v = line.split()[1]
                sources.append({"source": ".tool-versions", "value": v, "min": fmt(vt(v))})

    for f in find_files(root, [r"Dockerfile.*", r".*\.Dockerfile", r"docker-compose.*\.ya?ml", r"compose.*\.ya?ml"]):
        try:
            txt = open(f, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        for m in re.finditer(r"\bphp:(\d+\.\d+)", txt):
            sources.append({"source": os.path.relpath(f, root), "value": f"php:{m.group(1)}", "min": m.group(1)})
        for m in re.finditer(r"\bphp(\d)\.?(\d)-(?:fpm|cli)\b", txt):
            sources.append({"source": os.path.relpath(f, root), "value": m.group(0), "min": f"{m.group(1)}.{m.group(2)}"})

    # CI matrices
    for f in find_files(os.path.join(root, ".github"), [r".*\.ya?ml"], max_depth=3) if os.path.isdir(os.path.join(root, ".github")) else []:
        txt = open(f, encoding="utf-8", errors="ignore").read()
        vs = sorted({m for m in re.findall(r"['\"]?(\d\.\d)['\"]?", " ".join(re.findall(r"php(?:-version)?s?:\s*(.+)", txt)))})
        if vs:
            sources.append({"source": os.path.relpath(f, root), "value": "CI PHP versions " + ", ".join(vs)})

    # QA tooling
    tools = {}
    dev = {**(composer.get("require") or {}), **(composer.get("require-dev") or {})}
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
        if os.path.exists(p):
            txt = open(p, encoding="utf-8", errors="ignore").read()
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

    runtime = None
    if shutil.which("php"):
        try:
            out = subprocess.run(["php", "-r", "echo PHP_VERSION;"], capture_output=True, text=True, timeout=10).stdout
            runtime = out.strip() or None
        except (OSError, subprocess.SubprocessError):
            pass
    if runtime:
        sources.append({"source": "php binary on PATH (runtime, not a target)", "value": runtime})

    confidence = "high" if req else "low"
    if floor is None:
        fallback = next((vt(s["min"]) for s in sources if s.get("min")), None)
        if fallback:
            floor = fallback
            warnings.append(f"No require.php in composer.json. Floor guessed from {next(s['source'] for s in sources if s.get('min'))}. Confirm with the user before using version-specific syntax.")
        elif runtime:
            floor = vt(runtime)
            warnings.append("Only the local php binary was found. Its version is a guess at the target, not a requirement.")
        else:
            warnings.append("No PHP version source found. Ask the user which version the code must support.")
        confidence = "low"

    effective_ceiling = ceiling or LATEST
    for pf in polyfills:
        pf["redundant"] = bool(floor and vt(pf["version"]) <= floor)
    useful = [pf["version"] for pf in polyfills if not pf["redundant"]]
    result = {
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
    if as_json:
        print(json.dumps(result, indent=2))
        return
    print(f"Project: {root}  (type: {pkg_type})")
    print(f"require.php: {req or '-'}")
    print(f"Floor (newest syntax/features allowed): PHP {result['floor']}  [confidence: {confidence}]")
    print(f"Ceiling (deprecations to fix up to):    PHP {result['deprecations_up_to']}")
    print("Sources:")
    for s in sources:
        extra = f" -> min {s['min']}" if s.get("min") else ""
        print(f"  - {s['source']}: {s['value']}{extra}")
    print("Tools:", ", ".join(f"{k}{'' if v['installed'] else ' (declared, not installed)'}" for k, v in tools.items()) or "none")
    if polyfills:
        print("Polyfills (functions/classes only, never syntax):")
        for pf in polyfills:
            how = "required directly" if pf["direct"] else "transitive only (can vanish when the parent dependency drops it)"
            note = f"  REDUNDANT: floor is already {fmt(floor)}" if pf["redundant"] else ""
            print(f"  - {pf['package']} -> PHP {pf['version']} APIs, {how}{note}")
    else:
        print("Polyfills: none")
    if useful:
        print(f"Scanner flag: --polyfills {','.join(useful)}")
    for w in warnings:
        print("WARNING:", w)


if __name__ == "__main__":
    main()
