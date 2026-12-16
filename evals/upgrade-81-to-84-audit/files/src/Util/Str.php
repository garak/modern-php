<?php

namespace Acme\Crm\Util;

final class Str
{
    public static function slug(string $value): string
    {
        $value = strtolower(trim($value));

        return trim((string) preg_replace('/[^a-z0-9]+/', '-', $value), '-');
    }

    public static function startsWithAny(string $value, string ...$prefixes): bool
    {
        foreach ($prefixes as $prefix) {
            if (str_starts_with($value, $prefix)) {
                return true;
            }
        }

        return false;
    }
}
