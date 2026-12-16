<?php

namespace Acme\Metrics;

final class Aggregator
{
    private readonly int $precision;

    private array $seen = [];

    public function __construct()
    {
        $this->precision = 2;
    }

    public function percent(float $value): float
    {
        return min(max($value, 0.0), 100.0);
    }

    public function onlyRecent(array $versions): array
    {
        return array_filter($versions, fn($v) => version_compare($v, '8.6', '>='));
    }

    public function stripSpaces(array $lines): array
    {
        return array_map(fn($l) => str_replace(' ', '', $l), $lines);
    }

    public function isCount($n): bool
    {
        return is_integer($n) && $n >= 0;
    }

    public function remember(object $o): void
    {
        $this->seen[spl_object_hash($o)] = true;
    }

    public function hasSeen(object $o): bool
    {
        return isset($this->seen[spl_object_hash($o)]);
    }

    public function round(float $v): float
    {
        return round($v, $this->precision);
    }

    public function timeoutSeconds(int $ms): int
    {
        return max(1, min(intdiv($ms, 1000), 30));
    }
}
