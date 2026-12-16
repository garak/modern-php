<?php

namespace Acme\Shop\Util;

class Text
{
    public static function slug(string $s): string
    {
        return strtolower(trim(preg_replace('/[^a-z0-9]+/i', '-', utf8_decode($s)), '-'));
    }

    public static function isValidJson(string $s): bool
    {
        json_decode($s);
        return json_last_error() === JSON_ERROR_NONE;
    }

    public static function firstWord(string $s): string
    {
        $parts = explode(' ', $s);
        return reset($parts);
    }

    public static function label(int $code): string
    {
        $label = isset(self::$labels[$code]) ? self::$labels[$code] : 'unknown';
        return (string) $label;
    }

    private static $labels = [1 => 'one', 2 => 'two'];
}
