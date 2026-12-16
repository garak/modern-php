<?php

namespace Acme\Crm\Customer;

use Psr\Log\LoggerInterface;

class CustomerService
{
    private CustomerRepository $repo;
    private ?LoggerInterface $logger;

    public function __construct(CustomerRepository $repo, LoggerInterface $logger = null)
    {
        $this->repo = $repo;
        $this->logger = $logger;
    }

    public function search(string $term, array $filters = null, int $limit = null): array
    {
        $term = filter_var($term, FILTER_SANITIZE_STRING);
        $this->logger?->info('search', ['term' => $term]);

        return $this->repo->search($term, $filters ?? [], $limit ?? 50);
    }

    public function greet(Customer $customer): string
    {
        $name = $customer->getName();

        return "Hello ${name}, welcome back";
    }
}
