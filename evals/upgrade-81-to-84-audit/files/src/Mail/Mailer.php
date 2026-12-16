<?php

namespace Acme\Crm\Mail;

class Mailer
{
    public function __construct(private Transport $default)
    {
    }

    public function send(Message $message, Transport $transport = null): bool
    {
        $subject = utf8_encode($message->subject);
        $raw = "To: {$message->to}\r\nSubject: ${subject}\r\n\r\n{$message->body}";

        return ($transport ?? $this->default)->deliver($raw);
    }
}
