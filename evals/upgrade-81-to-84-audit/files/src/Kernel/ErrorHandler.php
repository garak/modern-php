<?php

namespace Acme\Crm\Kernel;

class ErrorHandler
{
    public function register(bool $debug): void
    {
        error_reporting($debug ? E_ALL : E_ALL & ~E_STRICT & ~E_DEPRECATED);
        set_error_handler([$this, 'handle']);
    }

    public function handle(int $level, string $message): bool
    {
        error_log(sprintf('[%s] %s', get_class(), $message));

        return true;
    }

    public function assertConfig(array $config): void
    {
        if (!isset($config['dsn'])) {
            trigger_error('Missing DSN in configuration', E_USER_ERROR);
        }
    }
}
