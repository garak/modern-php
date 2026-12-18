<?php

declare(strict_types=1);

namespace Acme\Inventory;

final class Item
{
    public function __construct(
        public readonly string $sku,
        public readonly int $quantity,
        public readonly ?int $price = null,
    ) {
    }
}
