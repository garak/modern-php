<?php

namespace Acme\Shop\Service;

use Acme\Shop\Model\Order;
use Psr\Log\LoggerInterface;

class OrderService
{
    private $repository;
    private $logger;

    public function __construct(OrderRepository $repository, LoggerInterface $logger = null)
    {
        $this->repository = $repository;
        $this->logger = $logger;
    }

    public function findByReference(string $ref, array $orders = null): ?Order
    {
        $orders = $orders ?? $this->repository->all();
        foreach ($orders as $order) {
            if (strpos($order->getId(), $ref) !== false) {
                return $order;
            }
        }
        return null;
    }

    public function isPriority(Order $order): bool
    {
        return substr($order->getId(), 0, 3) === 'VIP';
    }

    public function log(string $message): void
    {
        $this->logger !== null ? $this->logger->info("Order ${message}") : null;
        if (get_class($this->repository) === 'Acme\Shop\Service\OrderRepository') {
            return;
        }
    }

    public function sortCallback()
    {
        return [$this, 'compare'];
    }

    public function compare(Order $a, Order $b): int
    {
        return strcmp($a->getId(), $b->getId());
    }

    public function decode(string $payload)
    {
        $data = json_decode($payload, true);
        if (json_last_error() !== JSON_ERROR_NONE) {
            throw new \InvalidArgumentException('Bad JSON');
        }
        return $data;
    }

    public function legacyRandomCode(): string
    {
        return (string) mt_rand(1000, 9999);
    }
}
