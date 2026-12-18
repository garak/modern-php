<?php

declare(strict_types=1);

namespace Acme\Inventory;

final class Stock
{
    /** @param list<Item> $items */
    public function __construct(private array $items)
    {
    }

    public function findBySku(string $sku): ?Item
    {
        foreach ($this->items as $item) {
            if ($item->sku === $sku) {
                return $item;
            }
        }

        return null;
    }

    public function hasOutOfStock(): bool
    {
        foreach ($this->items as $item) {
            if ($item->quantity === 0) {
                return true;
            }
        }

        return false;
    }

    public function allPriced(): bool
    {
        foreach ($this->items as $item) {
            if ($item->price === null) {
                return false;
            }
        }

        return true;
    }

    public function reorderLevel(int $requested): int
    {
        return max(5, min($requested, 500));
    }
}
