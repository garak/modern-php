<?php

namespace Acme\Shop\Model;

class Order
{
    const STATUS_NEW = 'new';
    const STATUS_PAID = 'paid';
    const STATUS_SHIPPED = 'shipped';
    const STATUS_CANCELLED = 'cancelled';

    /** @var string */
    private $id;

    /** @var Customer */
    private $customer;

    /** @var array */
    private $lines;

    /** @var string */
    private $status;

    public function __construct(string $id, Customer $customer, array $lines = array(), string $status = self::STATUS_NEW)
    {
        $this->id = $id;
        $this->customer = $customer;
        $this->lines = $lines;
        $this->status = $status;
        $this->createdAt = new \DateTimeImmutable();
    }

    public function getId(): string
    {
        return $this->id;
    }

    public function getStatus(): string
    {
        return $this->status;
    }

    public function getStatusLabel(): string
    {
        switch ($this->status) {
            case self::STATUS_NEW:
                return 'New order';
            case self::STATUS_PAID:
                return 'Paid';
            case self::STATUS_SHIPPED:
                return 'Shipped';
            default:
                return 'Cancelled';
        }
    }

    public function total(): float
    {
        return array_sum(array_map(function ($line) { return $line['price'] * $line['qty']; }, $this->lines));
    }

    public function firstLine()
    {
        return $this->lines[array_key_first($this->lines)];
    }
}
