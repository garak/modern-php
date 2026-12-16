<?php

namespace Acme\Crm\Customer;

final class CustomerRepository
{
    /** @var list<Customer> */
    private array $customers = [];

    public function add(Customer $customer): void
    {
        $this->customers[] = $customer;
    }

    /** @return list<Customer> */
    public function search(string $term, array $filters, int $limit): array
    {
        $found = array_filter(
            $this->customers,
            static fn (Customer $c): bool => str_contains($c->getName(), $term),
        );

        return array_slice(array_values($found), 0, $limit);
    }
}
