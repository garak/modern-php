<?php

namespace Acme\Crm\Report;

final class Row
{
    public function __construct(
        public readonly string $label,
        public readonly int $value,
    ) {
    }
}
