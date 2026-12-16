<?php

namespace Acme\Crm\Mail;

final class Message
{
    public function __construct(
        public readonly string $to,
        public readonly string $subject,
        public readonly string $body,
    ) {
    }
}
