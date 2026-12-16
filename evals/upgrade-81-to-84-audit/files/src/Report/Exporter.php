<?php

namespace Acme\Crm\Report;

class Exporter
{
    private string $directory;

    public function __construct(string $directory)
    {
        $this->directory = $directory;
    }

    /** @param list<Row> $rows */
    public function export(array $rows, string $path = null, callable $formatter = null): string
    {
        usort($rows, 'self::compareRows');
        $path = $path ?? $this->directory . '/report.csv';
        $formatter = $formatter ?? static fn (Row $r): string => $r->label . ',' . $r->value;

        file_put_contents($path, implode("\n", array_map($formatter, $rows)));
        $this->lastPath = $path;

        return $path;
    }

    public static function compareRows(Row $a, Row $b): int
    {
        return $b->value <=> $a->value;
    }
}
