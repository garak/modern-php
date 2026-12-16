<?php

namespace Acme\Reports\Report;

class ReportBuilder extends AbstractBuilder
{
    const FORMAT_CSV = 'csv';
    const FORMAT_JSON = 'json';

    /** @var array */
    private $rows = [];

    /** @var string */
    private $title;

    public function __construct(string $title)
    {
        $this->title = $title;
    }

    /** {@inheritdoc} */
    public function build(): string
    {
        return $this->title . "\n" . implode("\n", array_map(function ($r) { return implode(',', $r); }, $this->rows));
    }

    /** {@inheritdoc} */
    public function getFormat(): string
    {
        return self::FORMAT_CSV;
    }

    public function addRow(array $row): self
    {
        $this->rows[] = $row;
        return $this;
    }

    public function findRowByKey(string $key): ?array
    {
        foreach ($this->rows as $row) {
            if ($row['key'] === $key) {
                return $row;
            }
        }
        return null;
    }

    public function hasNegative(): bool
    {
        foreach ($this->rows as $row) {
            if ($row['value'] < 0) {
                return true;
            }
        }
        return false;
    }

    public function isValidPayload(string $json): bool
    {
        json_decode($json);
        return json_last_error() === JSON_ERROR_NONE;
    }

    public function getTitle(): string
    {
        return $this->title;
    }
}
