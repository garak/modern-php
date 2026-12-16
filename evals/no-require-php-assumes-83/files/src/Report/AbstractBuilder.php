<?php

namespace Acme\Reports\Report;

abstract class AbstractBuilder
{
    abstract public function build(): string;

    public function getFormat(): string
    {
        return 'text';
    }
}
