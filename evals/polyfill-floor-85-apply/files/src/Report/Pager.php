<?php

declare(strict_types=1);

namespace Acme\Reporting\Report;

final class Pager
{
    private readonly int $maxPerPage;

    public function __construct(private readonly int $total)
    {
        $this->maxPerPage = 100;
    }

    public function page(mixed $requested): int
    {
        if (!is_integer($requested)) {
            $requested = 1;
        }

        return max(1, min($requested, $this->lastPage()));
    }

    public function perPage(int $requested): int
    {
        return min(max($requested, 10), $this->maxPerPage);
    }

    public function lastPage(): int
    {
        return max(1, intdiv($this->total + $this->maxPerPage - 1, $this->maxPerPage));
    }

    /**
     * @param list<string> $labels
     * @return list<string>
     */
    public function slugs(array $labels): array
    {
        return array_map(fn ($label) => str_replace(' ', '-', $label), $labels);
    }
}
