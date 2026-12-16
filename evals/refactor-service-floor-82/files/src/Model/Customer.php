<?php

namespace Acme\Shop\Model;

final class Customer
{
    public function __construct(
        public readonly string $email,
        public readonly string $name,
        public readonly ?string $vatNumber = null,
    ) {
    }
}
