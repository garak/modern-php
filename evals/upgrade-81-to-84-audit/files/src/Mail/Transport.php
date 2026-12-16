<?php

namespace Acme\Crm\Mail;

interface Transport
{
    public function deliver(string $raw): bool;
}
