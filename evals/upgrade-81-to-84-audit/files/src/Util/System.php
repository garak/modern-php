<?php

namespace Acme\Crm\Util;

final class System
{
    public static function currentUser(): string
    {
        return trim(`whoami`);
    }

    public static function toInt(string $value): int
    {
        return (integer) $value;
    }
}
